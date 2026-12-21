"""Local GitHub App webhook route; performs no outbound provider calls."""

import json
import re
from typing import Annotated, NoReturn, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from cloudpilot.config import Settings
from cloudpilot.database import get_session
from cloudpilot.github_installations import (
    record_delivery,
    revoke_installation,
    valid_webhook_signature,
)
from cloudpilot.models import Installation

MAX_BODY_BYTES = 1_048_576
MAX_CONTENT_LENGTH_DIGITS = 32
MAX_JSON_DEPTH = 64
MAX_BIGINT = 9_223_372_036_854_775_807
UUID_PATTERN = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
EVENT_PATTERN = re.compile(r"^[a-z0-9_.-]{1,64}$")

router = APIRouter(prefix="/api/github", tags=["GitHub"])


class WebhookResult(BaseModel):
    accepted: bool


class InstallationRef(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: StrictInt = Field(ge=1, le=MAX_BIGINT)


class InstallationPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    action: StrictStr
    installation: InstallationRef


def webhook_secret(request: Request) -> bytes:
    config = cast(Settings, request.app.state.settings)
    raw = config.github_webhook_secret.get_secret_value()
    if not raw.strip():
        raise HTTPException(503, "GitHub webhook is not configured.")
    return raw.encode("utf-8")


async def bounded_body(request: Request) -> bytes:
    content_lengths = request.headers.getlist("content-length")
    if len(content_lengths) > 1:
        raise HTTPException(400, "Invalid content length.")
    if content_lengths:
        raw_length = content_lengths[0]
        if not raw_length or not raw_length.isascii() or not raw_length.isdigit():
            raise HTTPException(400, "Invalid content length.")
        normalized = raw_length.lstrip("0") or "0"
        if len(normalized) > len(str(MAX_BODY_BYTES)):
            raise HTTPException(413, "Webhook payload too large.")
        if len(raw_length) > MAX_CONTENT_LENGTH_DIGITS:
            raise HTTPException(400, "Invalid content length.")
        if int(normalized) > MAX_BODY_BYTES:
            raise HTTPException(413, "Webhook payload too large.")
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > MAX_BODY_BYTES:
            raise HTTPException(413, "Webhook payload too large.")
        buf.extend(chunk)
    return bytes(buf)


def _single_header(request: Request, name: str, status_code: int, detail: str) -> str | None:
    values = request.headers.getlist(name)
    if len(values) > 1:
        raise HTTPException(status_code, detail)
    return values[0] if values else None


def _parse_delivery_id(raw: str | None) -> UUID:
    if not raw or not UUID_PATTERN.fullmatch(raw):
        raise HTTPException(400, "Invalid delivery header.")
    return UUID(raw)


def _parse_event(raw: str | None) -> str:
    if not raw or not EVENT_PATTERN.fullmatch(raw):
        raise HTTPException(400, "Invalid event header.")
    return raw


def _reject_constant(value: str) -> NoReturn:
    raise ValueError(f"Unsupported JSON constant: {value}")


def _check_json_depth(body: bytes) -> None:
    depth = 0
    in_string = False
    escaped = False
    for byte in body:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:  # backslash
                escaped = True
            elif byte == 0x22:  # quote
                in_string = False
            continue
        if byte == 0x22:
            in_string = True
        elif byte in (0x7B, 0x5B):  # { [
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise HTTPException(400, "Invalid webhook payload.")
        elif byte in (0x7D, 0x5D) and depth > 0:  # } ]
            depth -= 1


def _parse_object(body: bytes) -> dict[str, object]:
    _check_json_depth(body)
    try:
        parsed: object = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise HTTPException(400, "Invalid webhook payload.") from None
    if not isinstance(parsed, dict):
        raise HTTPException(400, "Invalid webhook payload.")
    return parsed


@router.post("/webhook", response_model=WebhookResult)
def receive_webhook(
    request: Request,
    secret: Annotated[bytes, Depends(webhook_secret)],
    body: Annotated[bytes, Depends(bounded_body)],
    db: Annotated[Session, Depends(get_session)],
) -> WebhookResult:
    signature = _single_header(request, "x-hub-signature-256", 403, "Invalid webhook signature.")
    if not valid_webhook_signature(secret, body, signature):
        raise HTTPException(403, "Invalid webhook signature.")
    delivery_id = _parse_delivery_id(
        _single_header(request, "x-github-delivery", 400, "Invalid delivery header.")
    )
    event = _parse_event(_single_header(request, "x-github-event", 400, "Invalid event header."))
    data = _parse_object(body)
    if event != "installation":
        return WebhookResult(accepted=False)
    try:
        payload = InstallationPayload.model_validate(data)
    except ValidationError:
        raise HTTPException(400, "Invalid webhook payload.") from None
    if payload.action != "deleted":
        return WebhookResult(accepted=False)
    try:
        conn = db.connection()
        if db.get_bind().dialect.name == "sqlite":
            # Ensure pysqlite legacy mode opens a real BEGIN before record_delivery's
            # SAVEPOINT; otherwise RELEASE SAVEPOINT commits prior to db.commit().
            raw_conn = conn.connection.driver_connection
            if raw_conn is not None and not getattr(raw_conn, "in_transaction", True):
                conn.exec_driver_sql("BEGIN")
        stmt = select(Installation).where(Installation.external_id == payload.installation.id)
        if db.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        installation = db.scalar(stmt)
        if installation is None:
            db.rollback()
            return WebhookResult(accepted=False)
        if not record_delivery(db, installation.id, delivery_id, event):
            db.rollback()
            return WebhookResult(accepted=False)
        revoke_installation(db, installation.organization_id, payload.installation.id)
        db.commit()
        return WebhookResult(accepted=True)
    except Exception:
        db.rollback()
        raise HTTPException(500, "Webhook processing failed.") from None
