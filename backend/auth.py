import hashlib
import hmac
import re
import secrets
import time

import jwt
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from database import connect, execute
import os

router = APIRouter(prefix="/api/auth")


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128)


def session(request):
    try:
        return jwt.decode(request.cookies.get("campus_auth", ""), request.app.state.jwt_key,
                          algorithms=["HS256"], options={"require": ["exp", "sub", "email"]})
    except jwt.InvalidTokenError:
        return None


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def sign_in(request, response, account):
    claims = {"sub": account["id"], "email": account["email"], "exp": int(time.time()) + 7 * 86400}
    response.set_cookie("campus_auth", jwt.encode(claims, request.app.state.jwt_key, algorithm="HS256"),
                        httponly=True, samesite="lax", secure=os.getenv("CAMPUS_SECURE_COOKIE") == "1",
                        max_age=7 * 86400)
    legacy = request.cookies.get("campus_session", "")
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", legacy):
        with connect() as db:
            execute(db, "UPDATE reports SET owner=? WHERE owner=?",
                    (account["id"], hashlib.sha256(legacy.encode()).hexdigest()))
        response.delete_cookie("campus_session")
    return {"email": account["email"]}


@router.post("/register", status_code=201)
def register(data: Credentials, request: Request, response: Response):
    email = data.email.strip().casefold()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(400, "Enter a valid email address.")
    salt = secrets.token_hex(16)
    account = {"id": secrets.token_hex(16), "email": email}
    with connect() as db:
        added = execute(db, "INSERT INTO accounts VALUES (?, ?, ?) ON CONFLICT(email) DO NOTHING",
                        (account["id"], email, salt + "." + digest(data.password, salt)))
        if not added.rowcount:
            raise HTTPException(409, "An account already uses this email.")
    return sign_in(request, response, account)


@router.post("/login")
def login(data: Credentials, request: Request, response: Response):
    with connect() as db:
        account = execute(db, "SELECT * FROM accounts WHERE email=?", (data.email.strip().casefold(),)).fetchone()
    salt, expected = account["password_hash"].split(".") if account else ("00"*16, "")
    if not hmac.compare_digest(digest(data.password, salt), expected):
        raise HTTPException(401, "Email or password is incorrect.")
    return sign_in(request, response, account)


@router.get("/me")
def me(request: Request):
    claims = session(request)
    return {"email": claims["email"] if claims else None}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie("campus_auth")
    return {"ok": True}
