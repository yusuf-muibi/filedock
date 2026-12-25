# filedock

A file storage API. People sign up, log in, and keep files in folders. Each file is private until its owner makes it public, and images get small previews made in the background.

Built with Python, FastAPI, PostgreSQL, Redis and RQ.

## Try it

With Docker:

```
docker compose up --build
```

Then open http://localhost:8000/docs, where every endpoint can be tried from the browser.

## Endpoints

| Method and path | What it does | Login |
|---|---|---|
| `POST /users` | Create an account | |
| `POST /sessions` | Log in and get a token | |
| `DELETE /sessions` | Log out | Yes |
| `GET /users/me` | Show who is logged in | Yes |
| `POST /folders` | Create a folder | Yes |
| `POST /files` | Upload a file | Yes |
| `GET /items` | List a folder, page by page | Yes |
| `GET /items/{id}` | Show one file or folder | Yes |
| `PATCH /items/{id}` | Rename, move, or make a file public or private | Yes |
| `DELETE /items/{id}` | Delete a file or an empty folder | Yes |
| `GET /files/{id}/content` | Download. Add `?size=100`, `250` or `500` for a preview | Private files only |
| `GET /health` | Check the database and Redis | |

Send the token as `Authorization: Bearer <token>`.

## How it works

```
        upload             save bytes
person ────────▶ API ──────────────────▶ disk ◀──┐
                  │                              │ previews
                  ├── rows ──▶ PostgreSQL ◀──────┤
                  └── tokens, jobs ──▶ Redis ──▶ worker
```

* **File types come from the bytes.** A script renamed to `cat.png` is stored as text and always downloads, never opens as a page.
* **Names never reach the disk.** Files are saved under their id, so a name such as `../../etc/passwd` can't point anywhere.
* **Private looks the same as missing.** Both answer 404, so nobody can find out which ids exist.
* **One person's changes take turns.** Uploads that arrive together can't go over the storage limit.
* **Tokens are stored as hashes** and expire. Five failed logins in a row block that email for up to 15 minutes.

[docs/walkthrough.md](docs/walkthrough.md) explains the code in the order a request meets it.

## Settings

All settings are environment variables, listed in [.env.example](.env.example).

## Run it without Docker

You need Python 3.12, PostgreSQL 15 or newer, and Redis. Set the variables from `.env.example` in your shell, then:

```
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app
python -m app.worker      # in a second terminal
```

## Tests

The tests use a real PostgreSQL and Redis and wipe them, so point them at throwaway ones:

```
export TEST_DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/filedock_test
export TEST_REDIS_URL=redis://localhost:6379/1
pytest
```

GitHub also builds the Docker image, starts everything and uploads a picture to it on every pull request.

## Limits

* Files live on one disk, so the API and the worker must share it. Cloud storage would go behind `app/storage.py`.
* Office files are recognised only as zip files, and there is no virus scan.
* If a worker is killed in the middle of a job, that file's previews stay `pending`.
* Someone who knows an email can block its logins for a while by failing on purpose.
* There is no email confirmation or password reset.

## About

Directed by Yusuf Muibi and built with AI assistance (Claude). The feature idea comes from the ALX Files Manager project brief. The design and code here are new.
