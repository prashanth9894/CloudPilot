"""Bounded static inspection. Inputs never become shell commands or persisted source."""

import json
import re
from typing import Annotated, Literal, NoReturn

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

router = APIRouter(tags=["Analysis"])


class Inspection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: Literal["package.json", "requirements.txt", "Dockerfile"]
    content: str = Field(min_length=1, max_length=32000)
    hours: int = Field(default=40, ge=1, le=744)
    hourly_inr: float = Field(default=0, ge=0, le=100000, allow_inf_nan=False)
    budget_inr: float = Field(default=1000, ge=0, le=1000000, allow_inf_nan=False)


class Plan(BaseModel):
    framework: str
    runtime: str
    manager: str
    port: int
    build: str
    start: str
    dependencies: int
    dockerfile: str
    notes: list[str]
    cpu: float
    memory_mib: int
    reason: str
    cost_inr: float | None
    over_budget: bool


def node_plan(content: str, notes: list[str]) -> tuple[str, str, str, int, str, str, int, str]:
    try:
        pkg = json.loads(content)
        if not isinstance(pkg, dict):
            raise ValueError
        raw_deps = pkg.get("dependencies", {})
        raw_dev_deps = pkg.get("devDependencies", {})
        scripts = pkg.get("scripts", {})
        engines = pkg.get("engines", {})
        raw_manager = pkg.get("packageManager", "npm")
        if (
            not isinstance(raw_deps, dict)
            or not isinstance(raw_dev_deps, dict)
            or not isinstance(scripts, dict)
            or not isinstance(engines, dict)
            or not isinstance(raw_manager, str)
        ):
            raise ValueError
        deps = raw_deps | raw_dev_deps
        engine = str(engines.get("node", "unspecified"))[:60]
        manager = raw_manager.split("@")[0]
    except (TypeError, AttributeError, ValueError, RecursionError):
        raise HTTPException(422, "Use a valid package.json object.") from None
    if manager not in ("npm", "pnpm", "yarn", "bun"):
        raise HTTPException(422, "Unsupported package manager.")
    framework = "Next.js" if "next" in deps else "React" if "react" in deps else "Node.js"
    build = f"{manager} run build" if "build" in scripts else ""
    start = f"{manager} run start" if "start" in scripts else ""
    static = framework == "React" and "vite" in deps and bool(build)
    if static:
        start = "serve dist"
    if not start:
        raise HTTPException(422, "Provide a start script or a Vite React build script.")
    docker = ""
    port = 8080 if static else 3000
    if manager != "npm":
        notes.append("Automatic recipes currently require npm. Supply a reviewed Dockerfile.")
    else:
        notes.append(
            "Requires package-lock.json, Node 22 compatibility and a reviewed .dockerignore."
        )
        docker = """FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
"""
        if build:
            docker += "RUN npm run build\n"
        if static:
            docker += """FROM nginxinc/nginx-unprivileged:alpine
COPY --from=build /app/dist /usr/share/nginx/html
USER 101
EXPOSE 8080
"""
        else:
            docker += """RUN npm prune --omit=dev
FROM node:22-bookworm-slim
WORKDIR /app
ENV NODE_ENV=production PORT=3000
COPY --from=build --chown=node:node /app ./
USER node
EXPOSE 3000
CMD ["npm","start"]
"""
    return framework, "Node " + engine, manager, port, build, start, len(deps), docker


def _reject_constant(value: str) -> NoReturn:
    raise ValueError(f"Unsupported JSON constant: {value}")


MAX_ANALYSIS_BYTES = 262_144


async def parse_inspection(request: Request) -> Inspection:
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > MAX_ANALYSIS_BYTES:
            raise HTTPException(413, "Inspection payload too large.")
        buf.extend(chunk)
    try:
        parsed: object = json.loads(buf.decode("utf-8"), parse_constant=_reject_constant)
        return Inspection.model_validate(parsed)
    except (UnicodeDecodeError, ValueError, RecursionError, ValidationError):
        raise HTTPException(422, "Provide a valid analysis request.") from None


@router.post("/api/analyze", response_model=Plan)
def analyze(body: Annotated[Inspection, Depends(parse_inspection)]) -> Plan:
    notes = ["Review only. No source was built, scanned or deployed."]
    text = body.content
    if body.filename == "package.json":
        framework, runtime, manager, port, build, start, count, docker = node_plan(text, notes)
    elif body.filename == "requirements.txt":
        packages = {
            re.split(r"[<>=!~;\[\s]", line.strip())[0].lower()
            for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        packages.discard("")
        fast = "fastapi" in packages
        framework = "FastAPI" if fast else "Python"
        runtime, manager, port = "Python 3.12 (assumed)", "pip", 8000
        build = "pip install -r requirements.txt"
        start = "uvicorn main:app --host 0.0.0.0 --port 8000" if fast else "python main.py"
        count = len(packages)
        notes.append("Confirm main.py, application entry point and dependency pins.")
        if fast and "uvicorn" not in packages and "fastapi[standard]" not in text.lower():
            notes.append("Add uvicorn to requirements before building.")
        docker = (
            """FROM python:3.12-slim AS build
WORKDIR /app
COPY requirements.txt .
RUN pip install --prefix=/install -r requirements.txt
FROM python:3.12-slim
WORKDIR /app
COPY --from=build /install /usr/local
COPY . .
USER 10001
EXPOSE 8000
CMD """
            + json.dumps(start.split())
            + "\n"
        )
    else:
        if not re.search(r"(?im)^\s*FROM\s+\S+", text):
            raise HTTPException(422, "Dockerfile needs a FROM instruction.")
        users = re.findall(r"(?im)^\s*USER\s+(\S+)", text)
        if not users or users[-1].split(":")[0] in ("0", "root"):
            notes.append("Set a non-root USER in the final stage.")
        match = re.search(r"(?im)^\s*EXPOSE\s+(\d{1,5})\b", text)
        port = int(match[1]) if match else 8080
        if not 1 <= port <= 65535:
            raise HTTPException(422, "Invalid exposed port.")
        if not match:
            notes.append("No port found. Confirm the 8080 assumption.")
        framework, runtime, manager = "Dockerfile", "Custom", "Custom"
        build, start, count, docker = "Docker build", "Image default", 0, ""
        notes.append("Static hints only. Review every stage, entry point and base image.")
    heavy = framework in ("Next.js", "Dockerfile") or count > 50
    cost = round(body.hours * body.hourly_inr, 2) if body.hourly_inr else None
    return Plan(
        framework=framework,
        runtime=runtime,
        manager=manager,
        port=port,
        build=build or "None",
        start=start,
        dependencies=count,
        dockerfile=docker,
        notes=notes,
        cpu=0.5 if heavy else 0.25,
        memory_mib=1024 if heavy else 512,
        reason=(
            "SSR, custom images or more than 50 dependencies get extra headroom."
            if heavy
            else "Small service baseline. Validate capacity with measured load."
        ),
        cost_inr=cost,
        over_budget=cost is not None and cost > body.budget_inr,
    )
