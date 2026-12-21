import base64
import io
import subprocess
import zipfile
from unittest.mock import patch
from uuid import uuid4

import pytest
from builder import BuildPayload, build


def payload() -> BuildPayload:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr("repo/README.md", "fixture")
    return BuildPayload(
        deployment_id=uuid4(),
        project_slug="same-slug",
        dockerfile="FROM scratch",
        archive_b64=base64.b64encode(archive.getvalue()).decode(),
    )


def completed(stdout: str = "", code: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["docker"], code, stdout, "private build output")


@pytest.mark.parametrize("response", [completed("invalid"), completed("sha256:" + "a" * 64, 1)])
def test_no_preview_without_inspected_image(response: subprocess.CompletedProcess[str]) -> None:
    with patch("builder.subprocess.run", side_effect=[completed(), response]) as run:
        result = build(payload())
        assert result.status == "failed" and result.image_digest is None
        assert run.call_count == 2


def test_same_slug_deployments_are_independent() -> None:
    image = "sha256:" + "b" * 64
    calls = [completed(), completed(image), completed(), completed("127.0.0.1:49152")]
    with patch("builder.subprocess.run", side_effect=calls * 2) as run:
        for job in (payload(), payload()):
            result = build(job)
            assert result.preview_url == "http://127.0.0.1:49152"
            assert result.image_digest == image and "private" not in result.logs
            command = run.call_args_list[-2].args[0]
            assert command[-1] == image
            assert command[command.index("--name") + 1].endswith(job.deployment_id.hex)
        assert all(call.args[0][1] != "rm" for call in run.call_args_list)


def test_missing_preview_mapping_cleans_only_current_container() -> None:
    job = payload()
    calls = [completed(), completed("sha256:" + "c" * 64), completed(), completed(), completed()]
    with patch("builder.subprocess.run", side_effect=calls) as run:
        assert build(job).status == "failed"
        assert run.call_args.args[0] == [
            "docker",
            "rm",
            "-f",
            f"cloudpilot-preview-{job.deployment_id.hex}",
        ]
