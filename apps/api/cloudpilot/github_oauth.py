"""GitHub OAuth user connection, repo browser, file reader, auto-analyzer, and local deploy bridge.

Keeps Google sign-in intact. Stores GitHub user access tokens encrypted with AES-GCM.
Never exposes tokens to the browser and never mounts Docker or runs repo code in the API.
"""

import base64
import hashlib
import os
import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import quote, urlencode
from uuid import UUID, uuid4

import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from cloudpilot.analyzer import Inspection, Plan, analyze
from cloudpilot.auth.access import require_permission
from cloudpilot.auth.routes import SESSION, Actor, Config, Service, set_cookie
from cloudpilot.auth.store import CHALLENGE_TTL, consume_challenge, issue_challenge
from cloudpilot.builds import LocalBuildResult, PolicyReport, validate_dockerfile_policy
from cloudpilot.config import Settings
from cloudpilot.github_app import GitHubAppClient, GitHubAppError, is_github_app_configured
from cloudpilot.models import Deployment, Environment, GitHubConnection, Project, ReleaseEvent

GH_COOKIE = "__Host-cloudpilot-gh"
GITHUB_API = "https://api.github.com"
GITHUB_AUTHORIZE = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
TIMEOUT_SECONDS = 10
MAX_FILE_BYTES = 65_536
MAX_ZIP_BYTES = 26_214_400  # 25 MiB
NONCE_BYTES = 12

OWNER_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
REF_PATTERN = re.compile(r"^[A-Za-z0-9._/-]{1,255}$")
PATH_PATTERN = re.compile(r"^[A-Za-z0-9._/-]{1,255}$")

router = APIRouter(prefix="/api/auth/github", tags=["GitHub OAuth"])


class OAuthStatus(BaseModel):
    installation_url: str | None = None
    configured: bool
    connected: bool
    github_login: str | None = None
    builder_enabled: bool = False


class RepoSummary(BaseModel):
    id: int
    name: str
    full_name: str
    owner: str
    private: bool
    archived: bool
    default_branch: str
    language: str | None = None
    updated_at: str | None = None


class BranchItem(BaseModel):
    name: str
    protected: bool


class TreeEntry(BaseModel):
    name: str
    path: str
    type: Literal["file", "dir", "submodule", "symlink"]
    size: int = 0


class FilePreview(BaseModel):
    path: str
    ref: str
    size: int
    content: str


class AutoAnalyzeResponse(BaseModel):
    commit_sha: str
    detected_file: str | None
    file_tree: list[TreeEntry]
    plan: Plan | None
    policy: PolicyReport | None


class LocalDeployRequest(BaseModel):
    rehearsal: bool = False
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reviewed_sha: str | None = Field(default=None, pattern=r"^[a-f0-9]{40}$")

    project_slug: str = Field(
        min_length=1, max_length=63, pattern=r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"
    )
    ref: str = Field(min_length=1, max_length=255)
    dockerfile: str = Field(min_length=1, max_length=32_000)


class LocalDeployResponse(BaseModel):
    project_id: UUID
    environment_id: UUID
    deployment_id: UUID
    status: str
    image_digest: str | None
    preview_url: str | None
    logs: str


def _encryption_key(config: Settings) -> bytes:
    raw = config.variable_key.get_secret_value()
    if not raw.strip():
        raise HTTPException(503, "VARIABLE_KEY must be configured to encrypt GitHub tokens.")
    return hashlib.sha256(raw.encode("utf-8")).digest()


def _aad(organization_id: UUID, user_id: UUID) -> bytes:
    return f"{organization_id}:{user_id}:github_oauth".encode()


def _encrypt_token(key: bytes, organization_id: UUID, user_id: UUID, token: str) -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, token.encode("utf-8"), _aad(organization_id, user_id))


def _decrypt_token(key: bytes, organization_id: UUID, user_id: UUID, blob: bytes) -> str:
    nonce, ct = blob[:NONCE_BYTES], blob[NONCE_BYTES:]
    return AESGCM(key).decrypt(nonce, ct, _aad(organization_id, user_id)).decode("utf-8")


def _safe_segment(owner: str, repo: str, ref: str | None = None, path: str | None = None) -> None:
    if not OWNER_PATTERN.fullmatch(owner) or not REPO_PATTERN.fullmatch(repo) or ".." in repo:
        raise HTTPException(400, "Invalid repository identifier.")
    if ref is not None and (
        not REF_PATTERN.fullmatch(ref) or ".." in ref or ref.startswith("/") or ref.endswith("/")
    ):
        raise HTTPException(400, "Invalid git ref.")
    if path is not None and (
        not PATH_PATTERN.fullmatch(path) or ".." in path or path.startswith("/")
    ):
        raise HTTPException(400, "Invalid file path.")


def _gh_headers(token: str) -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _get_token(service: Service, config: Settings, organization_id: UUID, user_id: UUID) -> str:
    row = service.db.scalar(
        select(GitHubConnection).where(
            GitHubConnection.organization_id == organization_id,
            GitHubConnection.user_id == user_id,
        )
    )
    if row is None:
        raise HTTPException(409, "Connect your GitHub account first.")
    key = _encryption_key(config)
    try:
        return _decrypt_token(key, organization_id, user_id, row.access_token_ciphertext)
    except Exception:
        raise HTTPException(503, "Stored GitHub token could not be decrypted.") from None


def _gh_get_json(token: str, path: str, params: dict[str, str | int] | None = None) -> object:
    try:
        resp = requests.get(
            f"{GITHUB_API}{path}",
            headers=_gh_headers(token),
            params=params,
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException:
        raise HTTPException(502, "Could not reach GitHub.") from None
    if resp.status_code == 401:
        raise HTTPException(409, "GitHub authorization expired. Reconnect GitHub.")
    if resp.status_code == 404:
        raise HTTPException(404, "Repository or file not found on GitHub.")
    if resp.status_code != 200:
        raise HTTPException(502, "GitHub request failed.")
    try:
        return resp.json()
    except ValueError:
        raise HTTPException(502, "Invalid response from GitHub.") from None


def _resolve_commit(token: str, owner: str, repo: str, ref: str) -> str:
    commit = _gh_get_json(token, f"/repos/{owner}/{repo}/commits/{quote(ref, safe='')}")
    sha = commit.get("sha") if isinstance(commit, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise HTTPException(502, "GitHub returned an invalid commit identifier.")
    return sha


def _download_zip(token: str, owner: str, repo: str, ref: str) -> bytes:
    try:
        resp = requests.get(
            f"{GITHUB_API}/repos/{owner}/{repo}/zipball/{ref}",
            headers=_gh_headers(token),
            stream=True,
            timeout=20,
        )
    except requests.RequestException:
        raise HTTPException(502, "Could not reach GitHub.") from None
    if resp.status_code == 404:
        raise HTTPException(404, "Repository or branch not found.")
    if resp.status_code != 200:
        raise HTTPException(502, "Could not download repository archive.")
    buf = bytearray()
    for chunk in resp.iter_content(chunk_size=65_536):
        if len(buf) + len(chunk) > MAX_ZIP_BYTES:
            resp.close()
            raise HTTPException(413, "Repository archive exceeds 25 MiB local limit.")
        buf.extend(chunk)
    return bytes(buf)


def _registration(config: Settings) -> tuple[str, str | None]:
    if not is_github_app_configured(config):
        return config.github_client_id, None
    try:
        client_id, slug = GitHubAppClient(
            config.github_app_id, config.github_private_key.get_secret_value()
        ).registration()
    except GitHubAppError:
        raise HTTPException(503, "GitHub is temporarily unavailable. Try again.") from None
    return client_id, f"https://github.com/apps/{slug}/installations/new"


def _exchange_code(config: Settings, code: str, state: str) -> str:
    client_id, _ = _registration(config)
    try:
        resp = requests.post(
            GITHUB_TOKEN_URL,
            headers={"Accept": "application/json"},
            data={
                "client_id": client_id,
                "client_secret": config.github_client_secret.get_secret_value(),
                "code": code,
                "redirect_uri": config.github_callback_url,
                "state": state,
            },
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException:
        raise HTTPException(502, "Could not reach GitHub OAuth.") from None
    if resp.status_code != 200:
        raise HTTPException(502, "GitHub token exchange failed.")
    try:
        data = resp.json()
    except ValueError:
        raise HTTPException(502, "Invalid GitHub OAuth response.") from None
    token = data.get("access_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise HTTPException(502, "GitHub did not return an access token.")
    return token


def _fetch_login(token: str) -> str:
    data = _gh_get_json(token, "/user")
    login = data.get("login") if isinstance(data, dict) else None
    if not isinstance(login, str) or not login:
        raise HTTPException(502, "Could not read GitHub profile.")
    return login[:100]


@router.get("/status/{organization_id}", response_model=OAuthStatus)
def github_status(
    organization_id: UUID, request: Request, config: Config, service: Service
) -> OAuthStatus:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    row = service.db.scalar(
        select(GitHubConnection).where(
            GitHubConnection.organization_id == organization_id,
            GitHubConnection.user_id == actor.user.id,
        )
    )
    service.db.commit()
    return OAuthStatus(
        installation_url=_registration(config)[1],
        configured=config.github_oauth_enabled,
        connected=row is not None,
        github_login=row.github_login if row else None,
        builder_enabled=config.builder_enabled,
    )


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_id: UUID


@router.post("/start")
def start_github_oauth(
    body: StartRequest, response: Response, config: Config, actor: Actor, service: Service
) -> dict[str, str]:
    require_permission(service.db, actor, body.organization_id, "organization.read")
    if not config.github_oauth_enabled:
        raise HTTPException(
            503,
            "GitHub sign-in is unavailable. Contact your workspace administrator.",
        )
    state, verifier, _ = issue_challenge(
        service.db, actor.session.id, datetime.now(UTC), binding=f"github:{body.organization_id}:"
    )
    service.db.commit()
    set_cookie(
        response,
        GH_COOKIE,
        f"{verifier}:{body.organization_id}",
        int(CHALLENGE_TTL.total_seconds()),
    )
    client_id, app_url = _registration(config)
    params = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": config.github_callback_url,
            **({} if app_url else {"scope": "repo read:user"}),
            "state": state,
        }
    )
    return {"url": f"{GITHUB_AUTHORIZE}?{params}"}


@router.get("/callback", response_class=RedirectResponse, status_code=303)
def github_callback(request: Request, config: Config, service: Service) -> RedirectResponse:
    raw_cookie = request.cookies.get(GH_COOKIE, "")
    state = request.query_params.get("state", "")
    code = request.query_params.get("code", "")
    location = config.web_origin + "/projects"
    try:
        if (
            not config.github_oauth_enabled
            or ":" not in raw_cookie
            or not state
            or not code
            or "error" in request.query_params
        ):
            raise HTTPException(400, "Invalid callback.")
        verifier, raw_org = raw_cookie.split(":", 1)
        organization_id = UUID(raw_org)
        actor = service.resolve(request.cookies.get(SESSION, ""))
        if actor is None:
            raise HTTPException(401, "Sign in required.")
        pending = consume_challenge(
            service.db, state, verifier, datetime.now(UTC), binding=f"github:{organization_id}:"
        )
        service.db.commit()
        if not pending or pending[1] != actor.session.id:
            raise HTTPException(400, "Invalid OAuth state.")
        require_permission(service.db, actor, organization_id, "organization.read")
        token = _exchange_code(config, code, state)
        login = _fetch_login(token)
        blob = _encrypt_token(_encryption_key(config), organization_id, actor.user.id, token)
        existing = service.db.scalar(
            select(GitHubConnection).where(
                GitHubConnection.organization_id == organization_id,
                GitHubConnection.user_id == actor.user.id,
            )
        )
        if existing is None:
            service.db.add(
                GitHubConnection(
                    organization_id=organization_id,
                    user_id=actor.user.id,
                    github_login=login,
                    access_token_ciphertext=blob,
                )
            )
        else:
            existing.github_login = login
            existing.access_token_ciphertext = blob
        service.audit("github.oauth_connected", actor.user.id, organization_id)
        service.db.commit()
        location += "?github=connected"
    except (HTTPException, ValueError):
        service.db.rollback()
        location += "?github=error"
    resp = RedirectResponse(location, status_code=303, headers={"Referrer-Policy": "no-referrer"})
    set_cookie(resp, GH_COOKIE, "", 0)
    return resp


@router.delete("/connection/{organization_id}", status_code=204)
def disconnect_github(organization_id: UUID, actor: Actor, service: Service) -> None:
    require_permission(service.db, actor, organization_id, "organization.read")
    row = service.db.scalar(
        select(GitHubConnection).where(
            GitHubConnection.organization_id == organization_id,
            GitHubConnection.user_id == actor.user.id,
        )
    )
    if row is not None:
        service.db.delete(row)
        service.audit("github.oauth_disconnected", actor.user.id, organization_id)
        service.db.commit()


def installation_grants(token: str, app_id: str) -> list[int]:
    payload = _gh_get_json(token, "/user/installations", {"per_page": 100})
    if not isinstance(payload, dict) or not isinstance(payload.get("installations"), list):
        raise HTTPException(502, "GitHub returned invalid repository access information.")
    return [
        row["id"]
        for row in payload["installations"]
        if isinstance(row, dict)
        and str(row.get("app_id")) == app_id
        and type(row.get("id")) is int
        and row["id"] > 0
        and not row.get("suspended_at")
    ]


def _installed_repositories(token: str, app_id: str, page: int) -> list[object]:
    """Page across accounts using only the signed-in user's GitHub App grants."""
    skip = (page - 1) * 50
    result: list[object] = []
    for installation in installation_grants(token, app_id):
        path = f"/user/installations/{installation}/repositories"
        part = 1
        while True:
            payload = _gh_get_json(token, path, {"per_page": 100, "page": part})
            if not isinstance(payload, dict) or not isinstance(payload.get("repositories"), list):
                raise HTTPException(502, "Invalid GitHub repository list.")
            rows = payload["repositories"]
            result.extend(rows[skip : skip + 50 - len(result)])
            skip = max(0, skip - len(rows))
            if len(result) == 50:
                return result
            if len(rows) < 100:
                break
            part += 1
    return result


@router.get("/repos/{organization_id}", response_model=list[RepoSummary])
def list_user_repos(
    organization_id: UUID,
    request: Request,
    config: Config,
    service: Service,
    page: Annotated[int, Query(ge=1, le=20)] = 1,
) -> list[RepoSummary]:
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    token = _get_token(service, config, organization_id, actor.user.id)
    data = (
        _installed_repositories(token, config.github_app_id, page)
        if is_github_app_configured(config)
        else _gh_get_json(
            token,
            "/user/repos",
            params={
                "affiliation": "owner,collaborator,organization_member",
                "sort": "updated",
                "per_page": 50,
                "page": page,
            },
        )
    )
    if not isinstance(data, list):
        raise HTTPException(502, "Invalid repositories response from GitHub.")
    repos: list[RepoSummary] = []
    for item in data:
        if not isinstance(item, dict) or not isinstance(item.get("owner"), dict):
            continue
        repos.append(
            RepoSummary(
                id=int(item["id"]),
                name=str(item["name"]),
                full_name=str(item["full_name"]),
                owner=str(item["owner"]["login"]),
                private=bool(item.get("private", False)),
                archived=bool(item.get("archived", False)),
                default_branch=str(item.get("default_branch") or "main"),
                language=item.get("language") if isinstance(item.get("language"), str) else None,
                updated_at=item.get("updated_at")
                if isinstance(item.get("updated_at"), str)
                else None,
            )
        )
    service.db.commit()
    return repos


@router.get("/repos/{organization_id}/{owner}/{repo}/branches", response_model=list[BranchItem])
def list_repo_branches(
    organization_id: UUID,
    owner: str,
    repo: str,
    request: Request,
    config: Config,
    service: Service,
) -> list[BranchItem]:
    _safe_segment(owner, repo)
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    token = _get_token(service, config, organization_id, actor.user.id)
    data = _gh_get_json(token, f"/repos/{owner}/{repo}/branches", params={"per_page": 100})
    if not isinstance(data, list):
        raise HTTPException(502, "Invalid branches response.")
    service.db.commit()
    return [
        BranchItem(name=str(b["name"]), protected=bool(b.get("protected", False)))
        for b in data
        if isinstance(b, dict) and isinstance(b.get("name"), str)
    ]


def _fetch_tree(token: str, owner: str, repo: str, ref: str) -> list[TreeEntry]:
    data = _gh_get_json(token, f"/repos/{owner}/{repo}/contents", params={"ref": ref})
    if not isinstance(data, list):
        return []
    entries: list[TreeEntry] = []
    for item in data[:200]:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind not in ("file", "dir", "submodule", "symlink"):
            continue
        entries.append(
            TreeEntry(
                name=str(item.get("name", "")),
                path=str(item.get("path", "")),
                type=kind,
                size=int(item.get("size") or 0),
            )
        )
    return entries


def _fetch_file(token: str, owner: str, repo: str, ref: str, path: str) -> FilePreview:
    data = _gh_get_json(token, f"/repos/{owner}/{repo}/contents/{path}", params={"ref": ref})
    if not isinstance(data, dict) or data.get("type") != "file":
        raise HTTPException(404, "File not found.")
    size = int(data.get("size") or 0)
    raw = data.get("content")
    if size > MAX_FILE_BYTES or data.get("encoding") != "base64" or not isinstance(raw, str):
        raise HTTPException(413, "File exceeds 64 KiB preview limit or is binary.")
    try:
        content = base64.b64decode(raw, validate=False).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(415, "Binary files cannot be previewed as text.") from None
    return FilePreview(path=path, ref=ref, size=size, content=content)


@router.get("/repos/{organization_id}/{owner}/{repo}/tree", response_model=list[TreeEntry])
def repo_tree(
    organization_id: UUID,
    owner: str,
    repo: str,
    request: Request,
    config: Config,
    service: Service,
    ref: Annotated[str, Query(min_length=1, max_length=255)] = "main",
) -> list[TreeEntry]:
    _safe_segment(owner, repo, ref=ref)
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    token = _get_token(service, config, organization_id, actor.user.id)
    entries = _fetch_tree(token, owner, repo, ref)
    service.db.commit()
    return entries


@router.get("/repos/{organization_id}/{owner}/{repo}/file", response_model=FilePreview)
def repo_file(
    organization_id: UUID,
    owner: str,
    repo: str,
    path: Annotated[str, Query(min_length=1, max_length=255)],
    request: Request,
    config: Config,
    service: Service,
    ref: Annotated[str, Query(min_length=1, max_length=255)] = "main",
) -> FilePreview:
    _safe_segment(owner, repo, ref=ref, path=path)
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    token = _get_token(service, config, organization_id, actor.user.id)
    preview = _fetch_file(token, owner, repo, ref, path)
    service.db.commit()
    return preview


@router.post(
    "/repos/{organization_id}/{owner}/{repo}/auto-analyze",
    response_model=AutoAnalyzeResponse,
)
def auto_analyze_repo(
    organization_id: UUID,
    owner: str,
    repo: str,
    request: Request,
    config: Config,
    service: Service,
    ref: Annotated[str, Query(min_length=1, max_length=255)] = "main",
) -> AutoAnalyzeResponse:
    _safe_segment(owner, repo, ref=ref)
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    token = _get_token(service, config, organization_id, actor.user.id)
    sha = _resolve_commit(token, owner, repo, ref)
    tree = _fetch_tree(token, owner, repo, sha)
    root_files = {entry.name for entry in tree if entry.type == "file"}
    detected: Literal["Dockerfile", "package.json", "requirements.txt"] | None = None
    for candidate in ("Dockerfile", "package.json", "requirements.txt"):
        if candidate in root_files:
            detected = candidate
            break
    plan: Plan | None = None
    policy: PolicyReport | None = None
    if detected is not None:
        file_data = _fetch_file(token, owner, repo, sha, detected)
        if len(file_data.content) <= 32_000:
            plan = analyze(Inspection(filename=detected, content=file_data.content))
            dockerfile_text = plan.dockerfile or (
                file_data.content if detected == "Dockerfile" else ""
            )
            if dockerfile_text:
                if detected == "Dockerfile":
                    plan.dockerfile = dockerfile_text
                policy = validate_dockerfile_policy(dockerfile_text)
    if detected is None and "index.html" in root_files:
        dockerfile = (
            "FROM nginxinc/nginx-unprivileged:stable-alpine\n"
            "COPY index.html /usr/share/nginx/html/index.html\n"
            "USER 101\nEXPOSE 8080\n"
        )
        plan = Plan(
            framework="Static HTML",
            runtime="NGINX",
            manager="None",
            port=8080,
            build="None",
            start="Image default",
            dependencies=0,
            dockerfile=dockerfile,
            notes=["Only index.html is published. Add explicit COPY instructions for assets."],
            cpu=0.25,
            memory_mib=512,
            reason="Static site baseline.",
            cost_inr=None,
            over_budget=False,
        )
        policy = validate_dockerfile_policy(dockerfile)
    service.db.commit()
    return AutoAnalyzeResponse(
        commit_sha=sha,
        detected_file=detected or ("index.html" if plan else None),
        file_tree=tree,
        plan=plan,
        policy=policy,
    )


@router.get("/repos/{organization_id}/{owner}/{repo}/download")
def download_repo_zip(
    organization_id: UUID,
    owner: str,
    repo: str,
    request: Request,
    config: Config,
    service: Service,
    ref: Annotated[str, Query(min_length=1, max_length=255)] = "main",
) -> Response:
    _safe_segment(owner, repo, ref=ref)
    actor = service.resolve(request.cookies.get(SESSION, ""))
    if actor is None:
        raise HTTPException(401, "Sign in to continue.")
    require_permission(service.db, actor, organization_id, "organization.read")
    token = _get_token(service, config, organization_id, actor.user.id)
    archive = _download_zip(token, owner, repo, ref)
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "-", f"{repo}-{ref}")[:80]
    service.db.commit()
    return Response(
        content=archive,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}.zip"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/repos/{organization_id}/{owner}/{repo}/deploy-local",
    response_model=LocalDeployResponse,
)
def deploy_repo_local(
    organization_id: UUID,
    owner: str,
    repo: str,
    body: LocalDeployRequest,
    config: Config,
    actor: Actor,
    service: Service,
) -> LocalDeployResponse:
    _safe_segment(owner, repo, ref=body.ref)
    require_permission(service.db, actor, organization_id, "preview.deploy")
    policy = validate_dockerfile_policy(body.dockerfile)
    if not policy.passed:
        raise HTTPException(422, "Dockerfile failed policy: " + "; ".join(policy.issues))
    if not config.builder_enabled and not body.rehearsal:
        raise HTTPException(
            503,
            "Local builds require a configured isolated builder.",
        )
    token = _get_token(service, config, organization_id, actor.user.id)

    # Create or reuse project & preview environment
    project = service.db.scalar(
        select(Project).where(
            Project.organization_id == organization_id, Project.slug == body.project_slug
        )
    )
    if project is None:
        require_permission(service.db, actor, organization_id, "project.manage")
        project = Project(
            organization_id=organization_id,
            slug=body.project_slug,
            config={
                "github_repository_full_name": f"{owner}/{repo}",
                "github_default_branch": body.ref,
            },
        )
        service.db.add(project)
        try:
            service.db.flush()
        except IntegrityError:
            service.db.rollback()
            raise HTTPException(409, "Project name is already in use.") from None
        service.audit("project.created", actor.user.id, project.id)
    elif project.archived_at is not None:
        raise HTTPException(409, "Project is archived.")
    elif str(project.config.get("github_repository_full_name", "")).casefold() != (
        f"{owner}/{repo}".casefold()
    ):
        raise HTTPException(409, "Select a project bound to this repository.")

    env = service.db.scalar(
        select(Environment).where(Environment.project_id == project.id, Environment.name == "local")
    )
    if env is None:
        require_permission(service.db, actor, organization_id, "project.manage")
        env = Environment(project_id=project.id, name="local", kind="preview")
        service.db.add(env)
        service.db.flush()
    elif env.kind != "preview" or (
        env.expires_at and env.expires_at.replace(tzinfo=UTC) <= datetime.now(UTC)
    ):
        raise HTTPException(409, "Local builds require an active preview environment.")

    sha = _resolve_commit(token, owner, repo, body.ref)
    if body.reviewed_sha and body.reviewed_sha != sha:
        raise HTTPException(409, "Branch changed. Select the repository again to review it.")
    if body.rehearsal:
        if not body.reviewed_sha:
            raise HTTPException(422, "Review a commit before importing.")
        release = Deployment(
            environment_id=env.id,
            request_key=uuid4(),
            operation="preview",
            commit_sha=sha,
            branch=body.ref,
            status="queued",
            rehearsal=True,
        )
        service.db.add(release)
        service.db.flush()
        service.db.add(
            ReleaseEvent(
                deployment_id=release.id,
                message=f"Queued local rehearsal preview for {body.ref}."[:255],
            )
        )
        service.audit("deployment.queued", actor.user.id, release.id)
        service.db.commit()
        return LocalDeployResponse(
            project_id=project.id,
            environment_id=env.id,
            deployment_id=release.id,
            status="queued",
            image_digest=None,
            preview_url=None,
            logs="Local rehearsal queued.",
        )
    archive = _download_zip(token, owner, repo, sha)
    deployment = Deployment(
        environment_id=env.id,
        request_key=uuid4(),
        operation="preview",
        commit_sha=sha,
        branch=body.ref,
        status="building",
        rehearsal=False,
    )
    service.db.add(deployment)
    service.db.flush()

    try:
        build_resp = requests.post(
            config.builder_url.rstrip("/") + "/build",
            headers={
                "Authorization": f"Bearer {config.builder_token.get_secret_value()}",
                "Content-Type": "application/json",
            },
            json={
                "deployment_id": str(deployment.id),
                "project_slug": body.project_slug,
                "dockerfile": body.dockerfile,
                "archive_b64": base64.b64encode(archive).decode("ascii"),
            },
            timeout=180,
            allow_redirects=False,
        )
    except requests.RequestException:
        deployment.status = "failed"
        deployment.finished_at = datetime.now(UTC)
        service.db.add(
            ReleaseEvent(deployment_id=deployment.id, message="Builder service unreachable.")
        )
        service.db.commit()
        raise HTTPException(502, "Could not reach isolated builder service.") from None

    try:
        result = (
            LocalBuildResult.model_validate(build_resp.json())
            if build_resp.status_code == 200
            else None
        )
    except ValueError:
        result = None
    if result is None:
        deployment.status = "failed"
        deployment.finished_at = datetime.now(UTC)
        service.db.add(ReleaseEvent(deployment_id=deployment.id, message="Local build failed."))
        service.db.commit()
        raise HTTPException(502, "Local build failed.")

    status = result.status
    digest = result.image_digest
    preview_url = result.preview_url
    # Repository-controlled output may contain secrets. Return a bounded stage summary.
    logs = "Local preview started." if status == "successful" else "Local build failed."
    deployment.status = status
    deployment.image_digest = digest
    deployment.finished_at = datetime.now(UTC)
    service.db.add(
        ReleaseEvent(
            deployment_id=deployment.id,
            message=(
                f"Built & started at {preview_url}"
                if preview_url
                else f"Local build finished with status {status}."
            )[:255],
        )
    )
    service.audit("deployment.local_built", actor.user.id, deployment.id)
    service.db.commit()
    return LocalDeployResponse(
        project_id=project.id,
        environment_id=env.id,
        deployment_id=deployment.id,
        status=status,
        image_digest=digest,
        preview_url=preview_url,
        logs=logs,
    )
