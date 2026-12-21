"""Credential-ready GitHub App client; makes no calls unless configured."""

import base64
import re
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol
from urllib.parse import parse_qs, urlsplit

import jwt
import requests
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from cloudpilot.config import Settings
from cloudpilot.github_catalog_contract import (
    CatalogBranch,
    CatalogBranchesPage,
    CatalogPage,
    CatalogRepository,
)

GITHUB_API = "https://api.github.com"
ALLOWED_MANIFESTS = frozenset({"package.json", "requirements.txt", "Dockerfile"})
MAX_MANIFEST_BYTES = 32_000
MAX_RESPONSE_BYTES = 524_288
PAGE_SIZE = 50
TIMEOUT_SECONDS = 8
REF_PATTERN = re.compile(r"^[A-Za-z0-9._/-]{1,255}$")
CURSOR_PATTERN = re.compile(r"^[0-9]{1,6}$")


class GitHubAppError(Exception):
    """Sanitized GitHub App failure; never expose tokens or raw responses."""


class ManifestSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    filename: Literal["package.json", "requirements.txt", "Dockerfile"]
    content: str = Field(min_length=1, max_length=MAX_MANIFEST_BYTES)
    repository_id: int = Field(gt=0, le=9_223_372_036_854_775_807)
    ref: str = Field(min_length=1, max_length=255)


class GitHubClientProtocol(Protocol):
    def list_repositories(
        self, external_installation_id: int, cursor: str | None = None
    ) -> CatalogPage: ...

    def list_branches(
        self, external_installation_id: int, repository_id: int, cursor: str | None = None
    ) -> CatalogBranchesPage: ...

    def fetch_manifest(
        self,
        external_installation_id: int,
        repository_id: int,
        ref: str,
        filename: Literal["package.json", "requirements.txt", "Dockerfile"],
    ) -> ManifestSnapshot: ...


def is_github_app_configured(settings: Settings) -> bool:
    return bool(
        settings.github_app_id.strip() and settings.github_private_key.get_secret_value().strip()
    )


def create_app_jwt(app_id: str, private_key_pem: str, *, now: datetime | None = None) -> str:
    """Create a short-lived RS256 GitHub App JWT (max 10 minutes per GitHub docs)."""
    current = now or datetime.now(UTC)
    normalized_pem = private_key_pem.strip().replace("\\n", "\n")
    payload = {
        "iat": int((current - timedelta(seconds=60)).timestamp()),
        "exp": int((current + timedelta(minutes=9)).timestamp()),
        "iss": app_id.strip(),
    }
    try:
        return str(jwt.encode(payload, normalized_pem, algorithm="RS256"))
    except Exception:
        raise GitHubAppError("GitHub App signing key is invalid.") from None


def _parse_page(cursor: str | None) -> int:
    if cursor is None:
        return 1
    if not CURSOR_PATTERN.fullmatch(cursor):
        raise GitHubAppError("Invalid pagination cursor.")
    page = int(cursor)
    if page < 1:
        raise GitHubAppError("Invalid pagination cursor.")
    return page


def _next_page_from_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        if 'rel="next"' not in part:
            continue
        start = part.find("<")
        end = part.find(">")
        if start == -1 or end <= start:
            continue
        url = part[start + 1 : end]
        pages = parse_qs(urlsplit(url).query).get("page", [])
        if pages and CURSOR_PATTERN.fullmatch(pages[0]):
            return pages[0]
    return None


def _safe_ref(ref: str) -> str:
    if not REF_PATTERN.fullmatch(ref) or ".." in ref or ref.startswith("/") or ref.endswith("/"):
        raise GitHubAppError("Invalid git ref.")
    return ref


class GitHubAppClient:
    """Bounded, read-only GitHub App REST client using short-lived installation tokens."""

    def __init__(
        self,
        app_id: str,
        private_key_pem: str,
        *,
        session: requests.Session | None = None,
        api_base: str = GITHUB_API,
    ) -> None:
        self._app_id = app_id.strip()
        self._private_key_pem = private_key_pem
        self._session = session or requests.Session()
        self._api_base = api_base.rstrip("/")

    def _app_headers(self) -> dict[str, str]:
        token = create_app_jwt(self._app_id, self._private_key_pem)
        return {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def registration(self) -> tuple[str, str]:
        """Discover public registration details without exposing app credentials."""
        try:
            response = self._session.get(
                f"{self._api_base}/app",
                headers=self._app_headers(),
                timeout=TIMEOUT_SECONDS,
                allow_redirects=False,
            )
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError):
            raise GitHubAppError("App registration unavailable.") from None
        if not isinstance(data, dict) or str(data.get("id")) != self._app_id:
            raise GitHubAppError("App registration mismatch.")
        slug, client = data.get("slug"), data.get("client_id")
        if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9-]+", slug):
            raise GitHubAppError("Invalid app slug.")
        if not isinstance(client, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", client):
            raise GitHubAppError("Invalid app client.")
        return client, slug

    def verify_installation(self, external_installation_id: int) -> None:
        """Confirm the installation exists for this GitHub App using the App JWT."""
        url = f"{self._api_base}/app/installations/{external_installation_id}"
        try:
            response = self._session.get(url, headers=self._app_headers(), timeout=TIMEOUT_SECONDS)
        except requests.RequestException:
            raise GitHubAppError("Could not reach GitHub.") from None
        if response.status_code != 200:
            raise GitHubAppError("GitHub installation could not be verified.")

    def _installation_token(self, external_installation_id: int) -> str:
        url = f"{self._api_base}/app/installations/{external_installation_id}/access_tokens"
        try:
            response = self._session.post(url, headers=self._app_headers(), timeout=TIMEOUT_SECONDS)
        except requests.RequestException:
            raise GitHubAppError("Could not reach GitHub.") from None
        if response.status_code != 201:
            raise GitHubAppError("GitHub rejected installation token exchange.")
        try:
            data = response.json()
        except ValueError:
            raise GitHubAppError("Invalid GitHub token response.") from None
        token = data.get("token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise GitHubAppError("Invalid GitHub token response.")
        return token

    def _get(
        self,
        token: str,
        path: str,
        *,
        params: dict[str, str | int] | None = None,
    ) -> tuple[object, str | None]:
        url = f"{self._api_base}{path}"
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        try:
            response = self._session.get(
                url, headers=headers, params=params, timeout=TIMEOUT_SECONDS
            )
        except requests.RequestException:
            raise GitHubAppError("Could not reach GitHub.") from None
        if response.status_code != 200:
            raise GitHubAppError("GitHub request failed.")
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise GitHubAppError("GitHub response exceeded size limit.")
        try:
            return response.json(), response.headers.get("Link")
        except ValueError:
            raise GitHubAppError("Invalid GitHub JSON response.") from None

    def list_repositories(
        self, external_installation_id: int, cursor: str | None = None
    ) -> CatalogPage:
        page_num = _parse_page(cursor)
        token = self._installation_token(external_installation_id)
        data, link = self._get(
            token,
            "/installation/repositories",
            params={"per_page": PAGE_SIZE, "page": page_num},
        )
        if not isinstance(data, dict) or not isinstance(data.get("repositories"), list):
            raise GitHubAppError("Invalid GitHub repositories response.")
        repos: list[CatalogRepository] = []
        for item in data["repositories"]:
            if not isinstance(item, dict):
                raise GitHubAppError("Invalid GitHub repository item.")
            try:
                repos.append(
                    CatalogRepository.model_validate(
                        {
                            "id": item.get("id"),
                            "name": item.get("name"),
                            "full_name": item.get("full_name"),
                            "private": item.get("private"),
                            "archived": item.get("archived", False),
                            "default_branch": item.get("default_branch"),
                        }
                    )
                )
            except ValidationError:
                raise GitHubAppError("Invalid GitHub repository item.") from None
        return CatalogPage(repositories=repos, next_cursor=_next_page_from_link(link))

    def _verify_repo_access(self, token: str, repository_id: int) -> str:
        """Verify repository_id is accessible under the installation token."""
        data, _ = self._get(token, f"/repositories/{repository_id}")
        if not isinstance(data, dict) or data.get("id") != repository_id:
            raise GitHubAppError("Repository not accessible.")
        full_name = data.get("full_name")
        if not isinstance(full_name, str) or "/" not in full_name:
            raise GitHubAppError("Invalid GitHub repository metadata.")
        return full_name

    def list_branches(
        self, external_installation_id: int, repository_id: int, cursor: str | None = None
    ) -> CatalogBranchesPage:
        page_num = _parse_page(cursor)
        token = self._installation_token(external_installation_id)
        self._verify_repo_access(token, repository_id)
        data, link = self._get(
            token,
            f"/repositories/{repository_id}/branches",
            params={"per_page": PAGE_SIZE, "page": page_num},
        )
        if not isinstance(data, list):
            raise GitHubAppError("Invalid GitHub branches response.")
        branches: list[CatalogBranch] = []
        for item in data:
            if not isinstance(item, dict):
                raise GitHubAppError("Invalid GitHub branch item.")
            try:
                branches.append(
                    CatalogBranch.model_validate(
                        {
                            "name": item.get("name"),
                            "protected": item.get("protected", False),
                        }
                    )
                )
            except ValidationError:
                raise GitHubAppError("Invalid GitHub branch item.") from None
        return CatalogBranchesPage(branches=branches, next_cursor=_next_page_from_link(link))

    def fetch_manifest(
        self,
        external_installation_id: int,
        repository_id: int,
        ref: str,
        filename: Literal["package.json", "requirements.txt", "Dockerfile"],
    ) -> ManifestSnapshot:
        if filename not in ALLOWED_MANIFESTS:
            raise GitHubAppError("Unsupported manifest file.")
        safe_ref = _safe_ref(ref)
        token = self._installation_token(external_installation_id)
        self._verify_repo_access(token, repository_id)
        data, _ = self._get(
            token,
            f"/repositories/{repository_id}/contents/{filename}",
            params={"ref": safe_ref},
        )
        if not isinstance(data, dict) or data.get("type") != "file":
            raise GitHubAppError("Manifest file not found.")
        size = data.get("size")
        encoding = data.get("encoding")
        raw_content = data.get("content")
        if (
            not isinstance(size, int)
            or isinstance(size, bool)
            or size < 1
            or size > MAX_MANIFEST_BYTES
            or encoding != "base64"
            or not isinstance(raw_content, str)
        ):
            raise GitHubAppError("Manifest file exceeded bounds or format.")
        try:
            decoded = base64.b64decode(raw_content, validate=False).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            raise GitHubAppError("Manifest file could not be decoded.") from None
        if not decoded or len(decoded) > MAX_MANIFEST_BYTES:
            raise GitHubAppError("Manifest file exceeded size limit.")
        return ManifestSnapshot(
            filename=filename,
            content=decoded,
            repository_id=repository_id,
            ref=safe_ref,
        )
