"""Try a running copy from outside: python tests/smoke.py http://localhost:8000"""
import io
import sys
import time
import uuid

import httpx
from PIL import Image

with httpx.Client(base_url=sys.argv[1], timeout=10) as api:
    for _ in range(60):
        try:
            if api.get("/health").status_code == 200:
                break
        except httpx.TransportError:
            pass
        time.sleep(1)
    else:
        sys.exit("the API never became healthy")

    login = {"email": f"{uuid.uuid4().hex}@example.com", "password": uuid.uuid4().hex}
    api.post("/users", json=login).raise_for_status()
    token = api.post("/sessions", json=login).raise_for_status().json()["token"]
    api.headers["Authorization"] = f"Bearer {token}"

    picture = io.BytesIO()
    Image.new("RGB", (800, 400), "teal").save(picture, "PNG")
    item = api.post("/files", files={"file": ("pic.png", picture.getvalue())}
                    ).raise_for_status().json()
    for _ in range(30):
        status = api.get(f"/items/{item['id']}").json()["thumbnails"]
        if status != "pending":
            break
        time.sleep(1)
    assert status == "ready", status
    small = api.get(f"/files/{item['id']}/content", params={"size": 100}).raise_for_status()
    assert Image.open(io.BytesIO(small.content)).size == (100, 50)
    api.delete(f"/items/{item['id']}").raise_for_status()
print("smoke test passed")
