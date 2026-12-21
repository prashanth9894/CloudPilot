"""Isolated opt-in local builder service.

Runs ONLY in the separate `builder` Compose profile — never in the API or queue worker.
Authenticates callers with constant-time Bearer token comparison, extracts archives safely
(blocks path traversal / symlinks), enforces build timeouts, and runs previews on loopback.
"""

import base64
import hmac
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

BUILDER_TOKEN = os.environ.get("BUILDER_TOKEN", "")
PREVIEW_HOST = os.environ.get("BUILDER_PREVIEW_HOST", "127.0.0.1")
MAX_ARCHIVE_BYTES = 26_214_400  # 25 MiB
MAX_EXTRACTED_BYTES = 104_857_600  # 100 MiB
MAX_FILES = 5_000
SLUG_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

app = FastAPI(title="CloudPilot Isolated Builder", version="0.1.0")


class BuildPayload(BaseModel):
    deployment_id: UUID
    project_slug: str = Field(pattern=SLUG_PATTERN.pattern)
    dockerfile: str = Field(min_length=1, max_length=32_000)
    archive_b64: str = Field(min_length=4, max_length=36_000_000)


class BuildOutput(BaseModel):
    status: str
    image_digest: str | None = None
    preview_url: str | None = None
    logs: str


def verify_token(authorization: Annotated[str | None, Header()] = None) -> None:
    if not BUILDER_TOKEN:
        raise HTTPException(503, "Builder token not configured.")
    expected = f"Bearer {BUILDER_TOKEN}"
    if not authorization or not hmac.compare_digest(authorization, expected):
        raise HTTPException(403, "Forbidden.")


def _safe_extract(archive_bytes: bytes, dest: Path) -> Path:
    """Safely extract a GitHub zipball while blocking traversal, symlinks, and zip bombs."""
    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise HTTPException(413, "Archive exceeds 25 MiB limit.")
    total = 0
    count = 0
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as zf:
        for info in zf.infolist():
            count += 1
            if count > MAX_FILES:
                raise HTTPException(400, "Archive contains too many entries.")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                continue  # skip symlinks
            member = Path(info.filename)
            if member.is_absolute() or ".." in member.parts:
                raise HTTPException(400, "Unsafe archive path detected.")
            target = (dest / member).resolve()
            if not str(target).startswith(str(dest.resolve())):
                raise HTTPException(400, "Unsafe archive path detected.")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            total += info.file_size
            if total > MAX_EXTRACTED_BYTES:
                raise HTTPException(413, "Extracted archive exceeds 100 MiB limit.")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
    # GitHub zipballs wrap contents in a single top-level directory.
    children = [p for p in dest.iterdir() if p.is_dir()]
    return children[0] if len(children) == 1 else dest


def _exposed_port(dockerfile: str) -> int:
    match = re.search(r"(?im)^\s*EXPOSE\s+(\d{1,5})\b", dockerfile)
    if match:
        port = int(match.group(1))
        if 1 <= port <= 65535:
            return port
    return 3000


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/build", response_model=BuildOutput, dependencies=[Depends(verify_token)])
def build(payload: BuildPayload) -> BuildOutput:
    try:
        archive = base64.b64decode(payload.archive_b64, validate=True)
    except ValueError:
        raise HTTPException(400, "Invalid archive encoding.") from None

    image_tag = f"cloudpilot-local/{payload.project_slug}:{payload.deployment_id.hex}"
    container_name = f"cloudpilot-preview-{payload.deployment_id.hex}"
    port = _exposed_port(payload.dockerfile)

    with tempfile.TemporaryDirectory(prefix="cp-build-") as tmp:
        try:
            src_root = _safe_extract(archive, Path(tmp))
        except zipfile.BadZipFile:
            raise HTTPException(400, "Invalid ZIP archive.") from None
        (src_root / "Dockerfile").write_text(payload.dockerfile, encoding="utf-8")

        try:
            proc = subprocess.run(
                ["docker", "build", "-t", image_tag, str(src_root)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=150,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return BuildOutput(status="failed", logs="Build timed out after 150s.")

        if proc.returncode != 0:
            return BuildOutput(status="failed", logs="Image build failed.")

        inspect_img = subprocess.run(
            ["docker", "image", "inspect", image_tag, "--format", "{{.Id}}"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        raw_id = inspect_img.stdout.strip()
        if inspect_img.returncode or not re.fullmatch(r"sha256:[0-9a-f]{64}", raw_id):
            return BuildOutput(status="failed", logs="Image inspection failed.")

        run_proc = subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--security-opt=no-new-privileges",
                "--cap-drop=ALL",
                "--pids-limit=128",
                "--name",
                container_name,
                "--memory",
                "512m",
                "--cpus",
                "0.5",
                "-p",
                f"127.0.0.1::{port}",
                raw_id,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if run_proc.returncode != 0:
            return BuildOutput(
                status="failed",
                image_digest=raw_id,
                logs="Preview startup failed.",
            )

        port_proc = subprocess.run(
            ["docker", "port", container_name, f"{port}/tcp"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        preview_url: str | None = None
        for line in port_proc.stdout.splitlines():
            match = re.fullmatch(r"127\.0\.0\.1:([1-9][0-9]{0,4})", line)
            if match and int(match[1]) <= 65535 and PREVIEW_HOST == "127.0.0.1":
                preview_url = f"http://127.0.0.1:{match[1]}"
                break
        if port_proc.returncode or not preview_url:
            subprocess.run(
                ["docker", "rm", "-f", container_name], capture_output=True, timeout=15, check=False
            )
            return BuildOutput(status="failed", logs="Preview port unavailable.")
        return BuildOutput(
            status="successful",
            image_digest=raw_id,
            preview_url=preview_url,
            logs="Preview started.",
        )
