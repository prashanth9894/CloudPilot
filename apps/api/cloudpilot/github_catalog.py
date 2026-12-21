"""Fail-closed GitHub catalog gate; no catalog provider or live calls exist yet."""

from collections.abc import Callable
from typing import Annotated, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from cloudpilot.analyzer import Inspection, Plan, analyze
from cloudpilot.auth.access import require_permission
from cloudpilot.auth.routes import SESSION, Actor, Config, Service
from cloudpilot.config import Settings
from cloudpilot.github_app import (
    GitHubAppClient,
    GitHubAppError,
    ManifestSnapshot,
    is_github_app_configured,
)
from cloudpilot.github_catalog_contract import CatalogBranchesPage, CatalogPage
from cloudpilot.github_oauth import _get_token, installation_grants
from cloudpilot.models import Installation

router = APIRouter(prefix="/api/auth", tags=["GitHub"])

CatalogProvider = Callable[[int, str | None], CatalogPage]
BranchesProvider = Callable[[int, int, str | None], CatalogBranchesPage]
ManifestProvider = Callable[
    [int, int, str, Literal["package.json", "requirements.txt", "Dockerfile"]],
    ManifestSnapshot,
]
InstallVerifier = Callable[[int], None]


class CatalogProviderError(Exception):
    """No provider response details are safe to return."""


def _configured_client(request: Request) -> GitHubAppClient | None:
    settings = cast(Settings | None, getattr(request.app.state, "settings", None))
    if settings is None or not is_github_app_configured(settings):
        return None
    return GitHubAppClient(settings.github_app_id, settings.github_private_key.get_secret_value())


def catalog_provider(request: Request) -> CatalogProvider | None:
    client = _configured_client(request)
    return None if client is None else client.list_repositories


def branches_provider(request: Request) -> BranchesProvider | None:
    client = _configured_client(request)
    return None if client is None else client.list_branches


def manifest_provider(request: Request) -> ManifestProvider | None:
    client = _configured_client(request)
    return None if client is None else client.fetch_manifest


def install_verifier(
    request: Request, organization_id: UUID, config: Config, actor: Actor, service: Service
) -> InstallVerifier | None:
    client = _configured_client(request)
    if client is None:
        return None

    def verify(installation_id: int) -> None:
        token = _get_token(service, config, organization_id, actor.user.id)
        if installation_id not in installation_grants(token, config.github_app_id):
            raise HTTPException(403, "Authorize this GitHub installation first.")
        client.verify_installation(installation_id)

    return verify


Provider = Annotated[CatalogProvider | None, Depends(catalog_provider)]
BranchProvider = Annotated[BranchesProvider | None, Depends(branches_provider)]
RepoManifestProvider = Annotated[ManifestProvider | None, Depends(manifest_provider)]
Verifier = Annotated[InstallVerifier | None, Depends(install_verifier)]


class InstallationBindRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    installation_id: int = Field(gt=0, le=9_223_372_036_854_775_807)


class InstallationBindResponse(BaseModel):
    organization_id: UUID
    connected: bool


class RepoAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    repository_id: int = Field(gt=0, le=9_223_372_036_854_775_807)
    ref: str = Field(min_length=1, max_length=255)
    filename: Literal["package.json", "requirements.txt", "Dockerfile"]
    hours: int = Field(default=40, ge=1, le=744)
    hourly_inr: float = Field(default=0, ge=0, le=100000, allow_inf_nan=False)
    budget_inr: float = Field(default=1000, ge=0, le=1000000, allow_inf_nan=False)


@router.get("/catalog/{organization_id}", response_model=CatalogPage)
def catalog(
    organization_id: UUID,
    request: Request,
    service: Service,
    provider: Provider,
    cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
) -> CatalogPage:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    installation_id = service.db.scalar(
        select(Installation.external_id).where(
            Installation.organization_id == organization_id,
            Installation.revoked_at.is_(None),
        )
    )
    if installation_id is None:
        raise HTTPException(409, "GitHub installation is not active.")
    if provider is None:
        raise HTTPException(503, "GitHub repository catalog is not configured.")
    try:
        raw_page: object = provider(installation_id, cursor)
        candidate: object = raw_page.model_dump() if isinstance(raw_page, BaseModel) else raw_page
        page = CatalogPage.model_validate(candidate)
    except (CatalogProviderError, ValidationError, Exception):
        raise HTTPException(503, "GitHub repository catalog is unavailable.") from None
    repo_ids = [repo.id for repo in page.repositories]
    if len(repo_ids) != len(set(repo_ids)):
        raise HTTPException(503, "GitHub repository catalog is unavailable.")
    service.db.commit()
    return page


@router.get(
    "/catalog/{organization_id}/repositories/{repository_id}/branches",
    response_model=CatalogBranchesPage,
)
def repository_branches(
    organization_id: UUID,
    repository_id: Annotated[int, Path(gt=0, le=9_223_372_036_854_775_807)],
    request: Request,
    service: Service,
    provider: BranchProvider,
    cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
) -> CatalogBranchesPage:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    installation_id = service.db.scalar(
        select(Installation.external_id).where(
            Installation.organization_id == organization_id,
            Installation.revoked_at.is_(None),
        )
    )
    if installation_id is None:
        raise HTTPException(409, "GitHub installation is not active.")
    if provider is None:
        raise HTTPException(503, "GitHub repository catalog is not configured.")
    try:
        raw_page: object = provider(installation_id, repository_id, cursor)
        candidate: object = raw_page.model_dump() if isinstance(raw_page, BaseModel) else raw_page
        page = CatalogBranchesPage.model_validate(candidate)
    except (CatalogProviderError, ValidationError, Exception):
        raise HTTPException(503, "GitHub repository catalog is unavailable.") from None
    names = [branch.name for branch in page.branches]
    if len(names) != len(set(names)):
        raise HTTPException(503, "GitHub repository catalog is unavailable.")
    service.db.commit()
    return page


@router.post("/catalog/{organization_id}/analyze", response_model=Plan)
def analyze_repository_manifest(
    organization_id: UUID,
    body: RepoAnalyzeRequest,
    request: Request,
    service: Service,
    provider: RepoManifestProvider,
) -> Plan:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    installation_id = service.db.scalar(
        select(Installation.external_id).where(
            Installation.organization_id == organization_id,
            Installation.revoked_at.is_(None),
        )
    )
    if installation_id is None:
        raise HTTPException(409, "GitHub installation is not active.")
    if provider is None:
        raise HTTPException(503, "GitHub repository catalog is not configured.")
    try:
        snapshot = provider(installation_id, body.repository_id, body.ref, body.filename)
    except (GitHubAppError, CatalogProviderError, Exception):
        raise HTTPException(503, "Could not inspect repository manifest.") from None
    plan = analyze(
        Inspection(
            filename=snapshot.filename,
            content=snapshot.content,
            hours=body.hours,
            hourly_inr=body.hourly_inr,
            budget_inr=body.budget_inr,
        )
    )
    service.db.commit()
    return plan


@router.post("/catalog/{organization_id}/install", response_model=InstallationBindResponse)
def bind_installation(
    organization_id: UUID,
    body: InstallationBindRequest,
    actor: Actor,
    service: Service,
    verifier: Verifier,
) -> InstallationBindResponse:
    require_permission(service.db, actor, organization_id, "project.manage")
    if verifier is None:
        raise HTTPException(503, "GitHub App is not configured.")
    try:
        verifier(body.installation_id)
    except HTTPException:
        raise
    except (GitHubAppError, Exception):
        raise HTTPException(503, "GitHub installation could not be verified.") from None
    by_external = service.db.scalar(
        select(Installation).where(Installation.external_id == body.installation_id)
    )
    if by_external is not None and by_external.organization_id != organization_id:
        raise HTTPException(409, "Installation is already connected to another workspace.")
    existing = service.db.scalar(
        select(Installation).where(Installation.organization_id == organization_id)
    )
    if existing is None:
        service.db.add(
            Installation(organization_id=organization_id, external_id=body.installation_id)
        )
    elif existing.external_id != body.installation_id:
        raise HTTPException(409, "Workspace already has a different installation connected.")
    else:
        existing.revoked_at = None
    service.audit("github.installation_bound", actor.user.id, organization_id)
    service.db.commit()
    return InstallationBindResponse(organization_id=organization_id, connected=True)
