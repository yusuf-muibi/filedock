import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import security
from app.db import Cache, Db
from app.models import User

router = APIRouter(tags=["accounts"])
Email = Annotated[EmailStr, AfterValidator(str.lower)]


class NewUser(BaseModel):
    email: Email
    password: str = Field(min_length=10, max_length=128)


class Login(BaseModel):
    email: Email
    password: str = Field(max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str


class TokenOut(BaseModel):
    token: str


@router.post("/users", status_code=201, response_model=UserOut)
def sign_up(body: NewUser, db: Db):
    user = User(email=body.email, password_hash=security.hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "That email already has an account.")
    return user


@router.get("/users/me", response_model=UserOut)
def me(user: security.CurrentUser):
    return user


@router.post("/sessions", status_code=201, response_model=TokenOut)
def log_in(body: Login, db: Db, cache: Cache):
    security.count_attempt(cache, body.email)
    user = db.scalar(select(User).where(User.email == body.email))
    if not security.password_matches(user, body.password):
        raise HTTPException(401, "Wrong email or password.")
    security.clear_attempts(cache, body.email)
    return TokenOut(token=security.create_token(cache, user.id))


@router.delete("/sessions", status_code=204)
def log_out(user: security.CurrentUser, credentials: security.Credentials, cache: Cache):
    security.delete_token(cache, credentials.credentials)
    return Response(status_code=204)
