"""Test-only provider exchange, mounted exclusively by the disposable browser stack."""

import base64
import hashlib
import os
import re
from unittest.mock import patch

from cloudpilot.auth import google
from cloudpilot.config import Settings
from cloudpilot.main import app

__all__ = ["app"]

if not re.fullmatch(r"cp-browser-[a-f0-9]{12}", os.getenv("FIXTURE_PROJECT", "")):
    raise RuntimeError("Disposable browser project required")


def exchange(settings: Settings, code: str, verifier: str, nonce: str) -> google.GoogleProfile:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    if (
        settings.web_origin != "http://127.0.0.1:3310"
        or settings.google_client_id != "browser-fixture"
        or code != challenge.decode().rstrip("=")
        or not nonce
    ):
        raise google.ProviderError
    return google.GoogleProfile(sub=nonce, email=f"{nonce[:16]}@example.org", name="Browser Test")


patch.object(google, "exchange", exchange).start()
