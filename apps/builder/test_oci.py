"""Opt-in local BuildKit smoke test. Only a fixed scratch fixture is accepted."""

import hashlib
import json
import os
import subprocess
import tarfile
from pathlib import Path
from typing import Any

import pytest


def verify_blob(archive: tarfile.TarFile, descriptor: dict[str, Any]) -> bytes:
    digest = descriptor["digest"]
    assert digest.startswith("sha256:")
    stream = archive.extractfile("blobs/sha256/" + digest[7:])
    assert stream is not None
    content = stream.read()
    assert len(content) == descriptor["size"]
    assert "sha256:" + hashlib.sha256(content).hexdigest() == digest
    return content


@pytest.mark.skipif(os.getenv("CP_TEST_OCI") != "1", reason="requires local Docker BuildKit")
def test_disposable_scratch_image(tmp_path: Path) -> None:
    context = tmp_path / "context"
    context.mkdir()
    (context / "Dockerfile").write_bytes(b"FROM scratch\nCOPY marker /marker\nUSER 10001\n")
    (context / "marker").write_bytes(b"CloudPilot fixture\n")
    os.utime(context / "marker", (0, 0))
    digests = []
    for i in range(2):
        metadata = tmp_path / f"metadata-{i}.json"
        output = tmp_path / f"image-{i}.tar"
        subprocess.run(
            [
                "docker",
                "--context=default",
                "buildx",
                "build",
                "--builder",
                "default",
                "--network=none",
                "--no-cache",
                "--provenance=false",
                "--build-arg",
                "SOURCE_DATE_EPOCH=0",
                "--metadata-file",
                str(metadata),
                "--output",
                f"type=oci,dest={output},rewrite-timestamp=true",
                str(context),
            ],
            timeout=90,
            check=True,
        )
        with tarfile.open(output) as archive:
            index = archive.extractfile("index.json")
            assert index is not None
            (descriptor,) = json.load(index)["manifests"]
            manifest = json.loads(verify_blob(archive, descriptor))
            config = json.loads(verify_blob(archive, manifest["config"]))
            assert config["config"]["User"] == "10001"
            (layer,) = manifest["layers"]
            verify_blob(archive, layer)
            assert (
                json.loads(metadata.read_bytes())["containerimage.digest"] == descriptor["digest"]
            )
            digests.append(descriptor["digest"])
    assert digests[0] == digests[1]
