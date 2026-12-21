from datetime import UTC, datetime
from time import time
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from cloudpilot import workspaces
from cloudpilot.auth import google
from cloudpilot.auth.schemas import BrowserState, ProfileEdit
from cloudpilot.auth.service import Accounts, Principal
from cloudpilot.auth.store import CHALLENGE_TTL, LIFETIME, consume_challenge, issue_challenge
from cloudpilot.config import Settings
from cloudpilot.database import get_session

SESSION = "__Host-cloudpilot"
CHALLENGE = "__Host-cloudpilot-login"
router = APIRouter(prefix="/api/auth", tags=["Account"])


def settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def accounts(request: Request, db: Annotated[Session, Depends(get_session)]) -> Accounts:
    return Accounts(db, request.state.request_id)


Config = Annotated[Settings, Depends(settings)]
Service = Annotated[Accounts, Depends(accounts)]


def limit(request: Request, key: str, max_count: int) -> None:
    cache: Redis = request.app.state.redis
    bucket = f"auth:{key}:{int(time()) // 60}"
    try:
        with cache.pipeline() as pipe:
            pipe.incr(bucket)
            pipe.expire(bucket, 65)
            count, _ = pipe.execute()
    except RedisError:
        raise HTTPException(503, "Account service unavailable.") from None
    if count > max_count:
        raise HTTPException(
            429, "Too many requests. Try again in a minute.", headers={"Retry-After": "60"}
        )


def origin(request: Request, config: Config) -> None:
    if request.headers.get("origin") != config.web_origin:
        raise HTTPException(403, "Use the configured CloudPilot address.")


def principal(request: Request, service: Service, _: Annotated[None, Depends(origin)]) -> Principal:
    actor = service.require(
        request.cookies.get(SESSION, ""), request.headers.get("x-csrf-token", "")
    )
    limit(request, f"account:{actor.user.id}", 30)
    return actor


Actor = Annotated[Principal, Depends(principal)]


def set_cookie(response: Response, key: str, value: str, seconds: int) -> None:
    response.set_cookie(
        key, value, max_age=seconds, secure=True, httponly=True, samesite="lax", path="/"
    )


@router.get("/session")
def session(request: Request, config: Config, service: Service) -> BrowserState:
    handle = request.cookies.get(SESSION, "")
    actor = service.resolve(handle)
    account = service.describe(actor, handle) if actor else None
    service.db.commit()
    return BrowserState(google_enabled=config.google_enabled, account=account)


def begin(
    request: Request, response: Response, config: Settings, service: Accounts, link_id: UUID | None
) -> dict[str, str]:
    if not config.google_enabled:
        raise HTTPException(503, "Google sign-in is not configured.")
    limit(request, "start", 60)
    state, verifier, nonce = issue_challenge(service.db, link_id, datetime.now(UTC))
    service.db.commit()
    set_cookie(response, CHALLENGE, verifier, int(CHALLENGE_TTL.total_seconds()))
    return {"url": google.authorization_url(config, state, verifier, nonce)}


@router.post("/start", dependencies=[Depends(origin)])
def start(request: Request, response: Response, config: Config, service: Service) -> dict[str, str]:
    return begin(request, response, config, service, None)


@router.post("/link")
def link(
    request: Request, response: Response, config: Config, service: Service, actor: Actor
) -> dict[str, str]:
    actor.require_fresh()
    return begin(request, response, config, service, actor.session.id)


@router.get("/callback", response_class=RedirectResponse, status_code=303)
def callback(request: Request, config: Config, service: Service) -> RedirectResponse:
    limit(request, "callback", 120)
    verifier = request.cookies.get(CHALLENGE, "")
    state = request.query_params.get("state", "")
    code = request.query_params.get("code", "")
    location = config.web_origin + "/account"
    token = None
    try:
        if not config.google_enabled or not verifier or not state or len(state) > 128:
            raise google.ProviderError
        pending = consume_challenge(service.db, state, verifier, datetime.now(UTC))
        # Burn state before exchanging the code, even when Google refuses the request.
        service.db.commit()
        if not pending or not code or len(code) > 4096 or "error" in request.query_params:
            raise google.ProviderError
        nonce, link_id = pending
        profile = google.exchange(config, code, verifier, nonce)
        token = service.complete(profile, request.cookies.get(SESSION, ""), link_id)
        service.db.commit()
    except (google.ProviderError, IntegrityError):
        service.db.rollback()
        token = None
        service.audit("authentication.failed")
        service.db.commit()
        location += "?error=signin"
    response = RedirectResponse(
        location, status_code=303, headers={"Referrer-Policy": "no-referrer"}
    )
    set_cookie(response, CHALLENGE, "", 0)
    if token:
        set_cookie(response, SESSION, token, int(LIFETIME.total_seconds()))
    return response


@router.patch("/profile", status_code=204)
def profile(body: ProfileEdit, actor: Actor, service: Service) -> None:
    actor.user.display_name = body.display_name
    service.audit("profile.updated", actor.user.id, actor.user.id)
    service.db.commit()


@router.post("/logout", status_code=204)
def logout(response: Response, actor: Actor, service: Service) -> None:
    service.revoke(actor, actor.session.id)
    service.db.commit()
    set_cookie(response, SESSION, "", 0)
    set_cookie(response, CHALLENGE, "", 0)


@router.delete("/sessions/{session_id}", status_code=204)
def revoke(session_id: UUID, actor: Actor, service: Service) -> None:
    if session_id == actor.session.id:
        raise HTTPException(409, "Use sign out for this session.")
    service.revoke(actor, session_id)
    service.db.commit()


@router.delete("/identities/{identity_id}", status_code=204)
def disconnect(identity_id: UUID, actor: Actor, service: Service) -> None:
    service.disconnect(actor, identity_id)
    try:
        service.db.commit()
    except IntegrityError:
        raise HTTPException(409, "The primary email could not be changed.") from None


@router.get("/workspaces")
def directory(request: Request, service: Service) -> workspaces.Directory:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if not actor:
        raise HTTPException(401, "Sign in to continue.")
    result = workspaces.directory(service.db, actor.user)
    service.db.commit()
    return result


@router.post("/workspaces", status_code=204)
def workspace(body: workspaces.Command, actor: Actor, service: Service) -> None:
    if body.action == "transfer":
        actor.require_fresh()
    target = workspaces.apply(service.db, actor.user, body)
    service.audit("workspace." + body.action, actor.user.id, target)
    service.db.commit()
