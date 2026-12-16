"""API key authentication for the HTTP transport.

The MCP SDK models authentication as OAuth 2.1 resource-server bearer tokens.
Static API keys are verified by a :class:`TokenVerifier` and presented by the
client as ``Authorization: Bearer <key>``.
"""

from __future__ import annotations

import hashlib
import secrets
from urllib.parse import urlsplit, urlunsplit

from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from pydantic import AnyHttpUrl

from devecoop_mcp.config import Settings

API_KEY_SCOPE = "wiki:read"


class ApiKeyVerifier(TokenVerifier):
    """Verify static API keys presented as bearer tokens."""

    def __init__(self, api_keys: list[str], resource: str) -> None:
        self._api_keys = tuple(api_keys)
        self._resource = resource

    async def verify_token(self, token: str) -> AccessToken | None:
        """Return access info for a configured key, or ``None`` for an invalid one."""
        token_bytes = token.encode("utf-8")
        for api_key in self._api_keys:
            if secrets.compare_digest(token_bytes, api_key.encode("utf-8")):
                fingerprint = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12]
                return AccessToken(
                    token=token,
                    client_id=f"api-key-{fingerprint}",
                    scopes=[API_KEY_SCOPE],
                    resource=self._resource,
                )
        return None


def build_auth(settings: Settings) -> tuple[TokenVerifier, AuthSettings]:
    """Build the bearer verifier and the OAuth resource-server settings."""
    resource = settings.effective_public_url()
    verifier = ApiKeyVerifier(settings.require_api_keys(), resource=resource)
    auth = AuthSettings(
        issuer_url=AnyHttpUrl(_origin(resource)),
        resource_server_url=AnyHttpUrl(resource),
        required_scopes=[API_KEY_SCOPE],
        validate_token_resource=True,
    )
    return verifier, auth


def _origin(url: str) -> str:
    """Return the scheme and host of ``url`` without its path."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, "", "", ""))
