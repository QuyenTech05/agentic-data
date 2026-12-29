from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from guardrails.policy import Actor
from tools.database import Account, LoginSession, audit

router = APIRouter()
COOKIE_NAME = "agentic_session"
hasher = PasswordHasher()
dummy_hash = hasher.hash(token_urlsafe())


def db_session(request: Request):
    with request.app.state.database() as db:
        yield db


Database = Annotated[Session, Depends(db_session)]
SessionCookie = Annotated[str | None, Cookie(alias=COOKIE_NAME, max_length=128)]


def digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def authenticated(request: Request, db: Database, token: SessionCookie = None) -> Actor:
    if token:
        account = db.scalar(
            select(Account)
            .join(LoginSession, Account.id == LoginSession.account_id)
            .where(
                LoginSession.token_digest == digest(token),
                LoginSession.expires_at > datetime.now(UTC),
            )
        )
        if account:
            actor = Actor(account.id, account.role)
            request.state.actor = actor
            return actor
    raise HTTPException(401, "unauthenticated")


CurrentActor = Annotated[Actor, Depends(authenticated)]


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=256)


def identity(actor: Actor) -> dict:
    return {"user_id": actor.user_id, "role": actor.role, "department": actor.role}


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db: Database):
    account = db.scalar(select(Account).where(Account.email == body.email.strip().lower()))
    try:
        hasher.verify(
            account.password_hash if account else dummy_hash, body.password.get_secret_value()
        )
    except VerifyMismatchError:
        account = None
    if account is None:
        audit(db, request.state.request_id, None, "login", "deny", reason="invalid_credentials")
        db.commit()
        raise HTTPException(401, "invalid_credentials")
    settings = request.app.state.settings
    token = token_urlsafe(32)
    duration = timedelta(hours=settings.session_hours)
    old_token = request.cookies.get(COOKIE_NAME)
    if old_token and len(old_token) <= 128:
        old_session = db.get(LoginSession, digest(old_token))
        if old_session:
            db.delete(old_session)
    actor = Actor(account.id, account.role)
    db.add(
        LoginSession(
            token_digest=digest(token),
            account_id=account.id,
            expires_at=datetime.now(UTC) + duration,
        )
    )
    audit(db, request.state.request_id, actor, "login", "allow")
    db.commit()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(duration.total_seconds()),
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        path="/",
    )
    return identity(actor)


@router.get("/me")
def me(actor: CurrentActor):
    return identity(actor)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    db: Database,
    actor: CurrentActor,
    token: SessionCookie = None,
):
    session = db.get(LoginSession, digest(token)) if token else None
    if session:
        db.delete(session)
    audit(db, request.state.request_id, actor, "logout", "allow")
    db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")
