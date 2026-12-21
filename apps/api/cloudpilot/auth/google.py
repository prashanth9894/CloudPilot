import base64
import hashlib
import secrets
from collections.abc import Callable
from typing import Literal
from urllib.parse import urlencode

import requests
from google.auth import exceptions
from google.auth.transport.requests import Request
from google.oauth2 import id_token
from pydantic import BaseModel, EmailStr, Field, ValidationError

from cloudpilot.config import Settings

ISSUER = "https://accounts.google.com"


class GoogleProfile(BaseModel):
    sub: str = Field(min_length=1, max_length=255)
    email: EmailStr
    name: str = ""


class Claims(GoogleProfile):
    iss: Literal["accounts.google.com", "https://accounts.google.com"]
    aud: str
    azp: str | None = None
    nonce: str
    email_verified: bool = Field(strict=True)


class ProviderError(Exception):
    """No provider response details are safe to return to the browser."""


def authorization_url(settings: Settings, state: str, verifier: str, nonce: str) -> str:
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    return (
        ISSUER
        + "/o/oauth2/v2/auth?"
        + urlencode(
            {
                "client_id": settings.google_client_id,
                "redirect_uri": settings.callback_url,
                "scope": "openid email profile",
                "response_type": "code",
                "prompt": "select_account",
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
    )


def exchange(settings: Settings, code: str, verifier: str, nonce: str) -> GoogleProfile:
    try:
        result = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret.get_secret_value(),
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.callback_url,
                "code_verifier": verifier,
            },
            timeout=(3, 5),
            allow_redirects=False,
        )
        if result.status_code != 200:
            raise ProviderError
        token = result.json()["id_token"]
        if not isinstance(token, str):
            raise ProviderError

        def certificates(url: str, method: str) -> object:
            return Request()(url, method=method, timeout=5)

        verify: Callable[[str, Callable[[str, str], object], str], object] = (
            id_token.verify_oauth2_token
        )
        payload = verify(token, certificates, settings.google_client_id)
        claims = Claims.model_validate(payload)
        if (
            not claims.email_verified
            or claims.aud != settings.google_client_id
            or claims.azp not in (None, settings.google_client_id)
            or not secrets.compare_digest(claims.nonce, nonce)
        ):
            raise ProviderError
        return GoogleProfile(sub=claims.sub, email=claims.email.lower(), name=claims.name.strip())
    except (
        requests.RequestException,
        exceptions.GoogleAuthError,
        KeyError,
        TypeError,
        ValueError,
        ValidationError,
    ):
        raise ProviderError from None
