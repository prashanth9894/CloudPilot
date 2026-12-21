"""Phase 8 isolated build policy, digest validation, and promotion gate.

No Docker socket or shell execution exists in the API or queue worker.
"""

import re
from typing import Literal, Protocol
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from cloudpilot.auth.access import require_permission
from cloudpilot.auth.routes import Actor, Service
from cloudpilot.models import Project

DIGEST_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
SECRET_ENV_PATTERN = re.compile(
    r"(?i)(AWS_SECRET_ACCESS_KEY|GITHUB_PRIVATE_KEY|POSTGRES_PASSWORD|VARIABLE_KEY|"
    r"GOOGLE_CLIENT_SECRET|GITHUB_WEBHOOK_SECRET)"
)
REMOTE_PIPE_PATTERN = re.compile(r"(?i)\b(curl|wget)\b[^\n|]*\|\s*(sh|bash|ash)\b")
DOCKER_SOCK_PATTERN = re.compile(r"(?i)docker\.sock|--privileged")

router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}/projects/{project_id}/builds",
    tags=["Builds"],
)


class ScanSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    critical: int = Field(ge=0)
    high: int = Field(ge=0)
    medium: int = Field(ge=0)
    low: int = Field(ge=0)
    scanner: str = Field(min_length=1, max_length=64)


class BuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_id: UUID
    project_id: UUID
    deployment_id: UUID
    commit_sha: str = Field(pattern=r"^[0-9a-f]{7,64}$")
    branch: str = Field(min_length=1, max_length=255)
    dockerfile: str = Field(min_length=1, max_length=32_000)


class BuildResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["succeeded", "failed", "blocked"]
    image_digest: str | None = Field(default=None, pattern=DIGEST_PATTERN.pattern)
    scan: ScanSummary | None = None
    issues: list[str] = Field(default_factory=list)


class BuildRunner(Protocol):
    """Contract for a future isolated, ephemeral BuildKit sandbox."""

    def execute(self, request: BuildRequest) -> BuildResult: ...


class LocalBuildResult(BaseModel):
    """Validate local preview evidence before recording a successful deployment."""

    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["successful", "failed"]
    image_digest: str | None = Field(default=None, pattern=DIGEST_PATTERN.pattern)
    preview_url: str | None = None
    logs: str = Field(default="", max_length=8000)

    @model_validator(mode="after")
    def require_preview(self) -> "LocalBuildResult":
        if self.status == "failed":
            if self.preview_url is not None:
                raise ValueError("Failed builds cannot publish previews")
            return self
        port = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", self.preview_url or "")
        if not self.image_digest or not port or int(port[1]) > 65535:
            raise ValueError("Missing image ID or invalid local preview address")
        return self


class DockerfileCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dockerfile: str = Field(min_length=1, max_length=32_000)


class PolicyReport(BaseModel):
    passed: bool
    issues: list[str]
    warnings: list[str]


def validate_dockerfile_policy(dockerfile: str) -> PolicyReport:
    """Static security checks before dispatching to an isolated builder."""
    issues: list[str] = []
    warnings: list[str] = []
    if not re.search(r"(?im)^\s*FROM\s+\S+", dockerfile):
        issues.append("Dockerfile must include a FROM instruction.")
    if DOCKER_SOCK_PATTERN.search(dockerfile):
        issues.append("Dockerfile must not reference docker.sock or --privileged.")
    if REMOTE_PIPE_PATTERN.search(dockerfile):
        issues.append("Avoid piping remote curl/wget downloads directly into a shell.")
    if re.search(r"(?im)^\s*ADD\s+https?://", dockerfile):
        issues.append("Avoid ADD with remote HTTP URLs; copy verified artifacts instead.")
    if SECRET_ENV_PATTERN.search(dockerfile):
        issues.append("Do not embed control-plane or cloud secrets inside a Dockerfile.")
    if re.search(r"(?im)^\s*FROM\s+\S+:latest\b", dockerfile):
        warnings.append("Pin base image tags or digests instead of :latest.")
    users = re.findall(r"(?im)^\s*USER\s+(\S+)", dockerfile)
    if not users or users[-1].split(":")[0].lower() in ("0", "root"):
        warnings.append("Run the final container stage as a non-root USER.")
    if not re.search(r"(?im)^\s*EXPOSE\s+\d{1,5}\b", dockerfile):
        warnings.append("Declare the application port with EXPOSE.")
    return PolicyReport(passed=len(issues) == 0, issues=issues, warnings=warnings)


def evaluate_promotion_gate(
    scan: ScanSummary | None, image_digest: str | None
) -> tuple[bool, list[str]]:
    """Block production promotion without an immutable digest and passing scan."""
    reasons: list[str] = []
    if not image_digest or not DIGEST_PATTERN.fullmatch(image_digest):
        reasons.append("Promotion requires an immutable sha256 image digest.")
    if scan is None:
        reasons.append("Promotion requires a completed vulnerability scan.")
    elif scan.critical > 0:
        reasons.append(f"Promotion blocked by {scan.critical} critical vulnerability findings.")
    return len(reasons) == 0, reasons


@router.post("/validate", response_model=PolicyReport)
def validate_build_dockerfile(
    organization_id: UUID,
    project_id: UUID,
    body: DockerfileCheckRequest,
    actor: Actor,
    service: Service,
) -> PolicyReport:
    require_permission(service.db, actor, organization_id, "preview.deploy")
    project = service.db.scalar(
        select(Project).where(Project.id == project_id, Project.organization_id == organization_id)
    )
    if project is None:
        raise HTTPException(404, "Project not found.")
    if project.archived_at is not None:
        raise HTTPException(409, "Project is archived.")
    report = validate_dockerfile_policy(body.dockerfile)
    service.db.commit()
    return report
