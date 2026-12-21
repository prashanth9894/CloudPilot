"""Encrypted environment secrets; plaintext is never returned, logged, or audited."""

import hashlib
import os
import re
from datetime import datetime
from typing import Annotated, cast
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from cloudpilot.auth.access import require_permission
from cloudpilot.auth.routes import SESSION, Actor, Service
from cloudpilot.config import Settings
from cloudpilot.models import Environment, Project, Variable

VAR_NAME_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{0,127}$")
NONCE_BYTES = 12
MASKED_VALUE = "••••••••"

router = APIRouter(
    prefix=(
        "/api/v1/organizations/{organization_id}/projects/{project_id}"
        "/environments/{environment_id}/variables"
    ),
    tags=["Variables"],
)


class VariableInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str = Field(min_length=1, max_length=4096)


class VariableView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    masked: str = MASKED_VALUE
    created_at: datetime


def variable_key(request: Request) -> bytes:
    config = cast(Settings, request.app.state.settings)
    raw = config.variable_key.get_secret_value()
    if not raw.strip():
        raise HTTPException(503, "Variable encryption key is not configured.")
    return hashlib.sha256(raw.encode("utf-8")).digest()


Key = Annotated[bytes, Depends(variable_key)]


def _aad(organization_id: UUID, environment_id: UUID, name: str) -> bytes:
    return f"{organization_id}:{environment_id}:{name}".encode()


def encrypt_value(
    key: bytes, organization_id: UUID, environment_id: UUID, name: str, value: str
) -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(
        nonce, value.encode("utf-8"), _aad(organization_id, environment_id, name)
    )
    return nonce + ciphertext


def decrypt_value(
    key: bytes, organization_id: UUID, environment_id: UUID, name: str, blob: bytes
) -> str:
    nonce, ciphertext = blob[:NONCE_BYTES], blob[NONCE_BYTES:]
    plaintext = AESGCM(key).decrypt(nonce, ciphertext, _aad(organization_id, environment_id, name))
    return plaintext.decode("utf-8")


def _get_owned_env(
    service: Service, organization_id: UUID, project_id: UUID, environment_id: UUID
) -> tuple[Project, Environment]:
    project = service.db.scalar(
        select(Project).where(Project.id == project_id, Project.organization_id == organization_id)
    )
    if project is None:
        raise HTTPException(404, "Project not found.")
    env = service.db.scalar(
        select(Environment).where(
            Environment.id == environment_id, Environment.project_id == project.id
        )
    )
    if env is None:
        raise HTTPException(404, "Environment not found.")
    return project, env


@router.get("", response_model=list[VariableView])
def list_variables(
    organization_id: UUID,
    project_id: UUID,
    environment_id: UUID,
    request: Request,
    service: Service,
) -> list[VariableView]:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "project.manage")
    _, env = _get_owned_env(service, organization_id, project_id, environment_id)
    rows = service.db.scalars(
        select(Variable).where(Variable.environment_id == env.id).order_by(Variable.name)
    ).all()
    service.db.commit()
    return [VariableView(name=row.name, created_at=row.created_at) for row in rows]


@router.put("/{name}", response_model=VariableView)
def put_variable(
    organization_id: UUID,
    project_id: UUID,
    environment_id: UUID,
    name: Annotated[str, Path(pattern=VAR_NAME_PATTERN.pattern)],
    body: VariableInput,
    actor: Actor,
    service: Service,
    key: Key,
) -> VariableView:
    require_permission(service.db, actor, organization_id, "project.manage")
    project, env = _get_owned_env(service, organization_id, project_id, environment_id)
    if project.archived_at is not None:
        raise HTTPException(409, "Project is archived.")
    blob = encrypt_value(key, organization_id, env.id, name, body.value)
    existing = service.db.scalar(
        select(Variable).where(Variable.environment_id == env.id, Variable.name == name)
    )
    if existing is None:
        existing = Variable(environment_id=env.id, name=name, ciphertext=blob)
        service.db.add(existing)
        service.db.flush()
    else:
        existing.ciphertext = blob
    service.audit("variable.rotated", actor.user.id, existing.id)
    service.db.commit()
    return VariableView(name=existing.name, created_at=existing.created_at)


@router.delete("/{name}", status_code=204)
def delete_variable(
    organization_id: UUID,
    project_id: UUID,
    environment_id: UUID,
    name: Annotated[str, Path(pattern=VAR_NAME_PATTERN.pattern)],
    actor: Actor,
    service: Service,
) -> None:
    require_permission(service.db, actor, organization_id, "project.manage")
    project, env = _get_owned_env(service, organization_id, project_id, environment_id)
    if project.archived_at is not None:
        raise HTTPException(409, "Project is archived.")
    existing = service.db.scalar(
        select(Variable).where(Variable.environment_id == env.id, Variable.name == name)
    )
    if existing is None:
        raise HTTPException(404, "Variable not found.")
    var_id = existing.id
    service.db.delete(existing)
    service.audit("variable.deleted", actor.user.id, var_id)
    service.db.commit()
