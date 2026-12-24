"""Personal accounts. The plaintext recovery code is shown only on issue."""

from contextvars import ContextVar
import hashlib
import secrets
import time
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ForeignKey, String, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base, uid
from .config import settings

router = APIRouter(prefix="/api/v1/auth")
COOKIE = "researchpilot_session"
TTL = 43200
identity: ContextVar[str | None] = ContextVar("identity", default=None)
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe(32))


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    username: Mapped[str] = mapped_column(String(48), unique=True)
    password_hash: Mapped[str]
    recovery_hash: Mapped[str]
    created: Mapped[float] = mapped_column(default=time.time)


class Ownership(Base):
    __tablename__ = "project_owners"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)


class LoginSession(Base):
    __tablename__ = "account_sessions"
    digest: Mapped[str] = mapped_column(String, primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    expires: Mapped[float]


class Window(Base):
    __tablename__ = "request_windows"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    count: Mapped[int]
    expires: Mapped[int]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def throttle(scope, key, limit, seconds=300):
    from .main import Session
    from sqlalchemy.dialects.postgresql import insert as pg
    from sqlalchemy.dialects.sqlite import insert as lite

    now = int(time.time())
    bucket = now // seconds
    with Session.begin() as db:
        insert = pg if db.get_bind().dialect.name == "postgresql" else lite
        db.execute(delete(Window).where(Window.expires < now))
        stmt = insert(Window).values(key=digest(f"{scope}:{key}:{bucket}"), count=1, expires=(bucket + 1) * seconds)
        count = db.scalar(
            stmt.on_conflict_do_update(index_elements=[Window.key], set_={"count": Window.count + 1}).returning(
                Window.count
            )
        )
    if count > limit:
        raise HTTPException(
            429, "Request limit reached. Try again later.", headers={"Retry-After": str((bucket + 1) * seconds - now)}
        )


def session_user(request):
    from .main import Session

    token = request.cookies.get(COOKIE)
    if not token:
        return None
    with Session() as db:
        return db.scalar(
            select(Account)
            .join(LoginSession)
            .where(LoginSession.digest == digest(token), LoginSession.expires > time.time())
        )


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    username: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{2,47}$")
    password: str = Field(min_length=1, max_length=256)


class Reset(Credentials):
    recovery: str = Field(min_length=1, max_length=128)


class Change(BaseModel):
    current: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=15, max_length=256)


def validate(password):
    if len(password.strip()) < 15:
        raise HTTPException(422, "Choose a passphrase of at least 15 characters.")


def check(account, password):
    try:
        hasher.verify(account.password_hash if account else dummy, password)
    except VerificationError:
        raise HTTPException(401, "Username or password is incorrect.") from None
    if not account:
        raise HTTPException(401, "Username or password is incorrect.")


def revoke(db, request):
    db.execute(
        delete(LoginSession).where(
            (LoginSession.expires <= time.time()) | (LoginSession.digest == digest(request.cookies.get(COOKIE, "")))
        )
    )


def issue(db, user, request, recovery=None):
    revoke(db, request)
    token = secrets.token_urlsafe(40)
    db.add(LoginSession(digest=digest(token), account_id=user.id, expires=time.time() + TTL))
    response = JSONResponse(
        {"authenticated": True, "username": user.username, **({"recovery": recovery} if recovery else {})}
    )
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, secure=settings.cookie_secure, samesite="strict")
    return response


def limit_auth(request, name):
    address = request.client.host if request.client else "unknown"
    throttle("access", address, 40)
    throttle("credentials", name, 10)


@router.post("/register")
def register(body: Credentials, request: Request):
    from .main import Session

    name = body.username.lower()
    limit_auth(request, name)
    validate(body.password)
    recovery = secrets.token_urlsafe(24)
    user = Account(username=name, password_hash=hasher.hash(body.password), recovery_hash=digest(recovery))
    try:
        with Session.begin() as db:
            db.add(user)
            db.flush()
            return issue(db, user, request, recovery)
    except IntegrityError:
        raise HTTPException(409, "That username is unavailable.") from None


@router.post("/login")
def login(body: Credentials, request: Request):
    from .main import Session

    name = body.username.lower()
    limit_auth(request, name)
    with Session.begin() as db:
        user = db.scalar(select(Account).where(Account.username == name).with_for_update())
        check(user, body.password)
        return issue(db, user, request)


def rotate(db, user, request, password):
    validate(password)
    code = secrets.token_urlsafe(24)
    changed = db.execute(
        update(Account)
        .where(Account.id == user.id, Account.recovery_hash == user.recovery_hash)
        .values(password_hash=hasher.hash(password), recovery_hash=digest(code))
    )
    if changed.rowcount != 1:
        raise HTTPException(409, "Credentials changed. Sign in again.")
    db.execute(delete(LoginSession).where(LoginSession.account_id == user.id))
    return issue(db, user, request, code)


@router.post("/reset")
def reset(body: Reset, request: Request):
    from .main import Session

    name = body.username.lower()
    limit_auth(request, name)
    with Session.begin() as db:
        user = db.scalar(select(Account).where(Account.username == name).with_for_update())
        if not user or not secrets.compare_digest(user.recovery_hash, digest(body.recovery.strip())):
            raise HTTPException(401, "Username or recovery code is incorrect.")
        return rotate(db, user, request, body.password)


@router.post("/password")
def change(body: Change, request: Request):
    from .main import Session

    throttle("password", identity.get(), 8)
    with Session.begin() as db:
        user = db.scalar(select(Account).where(Account.id == identity.get()).with_for_update())
        check(user, body.current)
        return rotate(db, user, request, body.password)


@router.post("/logout")
def logout(request: Request, everywhere: bool = False):
    from .main import Session

    with Session.begin() as db:
        revoke(db, request)
        if everywhere and identity.get():
            db.execute(delete(LoginSession).where(LoginSession.account_id == identity.get()))
    response = JSONResponse({"authenticated": False})
    response.delete_cookie(COOKIE, secure=settings.cookie_secure, httponly=True, samesite="strict")
    return response
