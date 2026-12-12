from datetime import datetime, timedelta, timezone
from hashlib import pbkdf2_hmac
from hmac import compare_digest
from secrets import token_hex
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from .db import connect, is_unique_violation


router = APIRouter(prefix="/api/auth", tags=["Authentication"])
bearer = HTTPBearer(auto_error=False)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class Registration(Login):
    password: str = Field(min_length=8, max_length=128)


class OrganizerRegistration(Registration):
    organization_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


ACCOUNT_ROLE = "CASE WHEN organizers.account_id IS NOT NULL THEN 'organizer' ELSE users.role END AS role"


def password_hash(password, salt):
    return pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()


def salted_password_hash(password):
    salt = token_hex(16)
    return f"{salt}:{password_hash(password, salt)}"


def create_user(path, email, password, role="user", *, organization_name=None):
    stored_password = salted_password_hash(password)
    try:
        with connect(path, write=True) as db:
            row = db.execute(
                "INSERT INTO users (email, password_hash, role) VALUES (?, ?, ?) "
                "RETURNING id, email, role",
                (email.lower(), stored_password, role),
            ).fetchone()
            if organization_name is not None:
                db.execute("INSERT INTO organizers (account_id, organization_name) VALUES (?, ?)",
                           (row["id"], organization_name))
    except Exception as error:
        if not is_unique_violation(error):
            raise
        raise HTTPException(409, "That email is already registered.") from error
    return {**dict(row), "role": "organizer" if organization_name is not None else role}


@router.post("/register", status_code=201)
def register(data: Registration, request: Request):
    return create_user(request.app.state.database_path, data.email, data.password)


@router.post("/register-organizer", status_code=201)
def register_organizer(data: OrganizerRegistration, request: Request):
    return create_user(request.app.state.database_path, data.email, data.password,
                       organization_name=data.organization_name)


@router.post("/login")
def login(data: Login, request: Request):
    with connect(request.app.state.database_path) as db:
        user = db.execute(
            f"SELECT users.id, users.password_hash, {ACCOUNT_ROLE} FROM users "
            "LEFT JOIN organizers ON organizers.account_id = users.id WHERE users.email = ?",
            (data.email.lower(),),
        ).fetchone()
    salt, expected = user["password_hash"].split(":") if user else ("00" * 16, "00" * 32)
    if not compare_digest(password_hash(data.password, salt), expected) or user is None:
        raise HTTPException(401, "Email or password is incorrect.")

    token = jwt.encode(
        {"sub": str(user["id"]), "exp": datetime.now(timezone.utc) + timedelta(hours=2)},
        request.app.state.secret,
        algorithm="HS256",
    )
    return {"access_token": token, "token_type": "bearer", "role": user["role"]}


def current_user(request: Request, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    unauthorized = HTTPException(
        401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        payload = jwt.decode(
            credentials.credentials, request.app.state.secret,
            algorithms=["HS256"], options={"require": ["exp", "sub"]},
        )
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, ValueError) as error:
        raise unauthorized from error
    with connect(request.app.state.database_path) as db:
        user = db.execute(
            f"SELECT users.id, {ACCOUNT_ROLE} FROM users "
            "LEFT JOIN organizers ON organizers.account_id = users.id WHERE users.id = ?",
            (user_id,),
        ).fetchone()
    if user is None:
        raise unauthorized
    return user


def event_manager(user=Depends(current_user)):
    if user["role"] not in {"admin", "organizer"}:
        raise HTTPException(403, "Only event managers can do that.")
    return user
