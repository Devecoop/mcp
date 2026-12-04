"""Tests for HTTP bearer API key authentication."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from devecoop_mcp.auth import API_KEY_SCOPE, ApiKeyVerifier
from devecoop_mcp.config import Settings
from devecoop_mcp.core.errors import ConfigurationError
from devecoop_mcp.server import create_server, run_server

API_KEY = "test-api-key"
RESOURCE = "http://testserver/mcp"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "api_keys": [API_KEY],
        "http_public_url": RESOURCE,
    }
    values.update(overrides)
    return Settings(**values)


def _initialize_request() -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }


async def test_verifier_accepts_configured_key() -> None:
    verifier = ApiKeyVerifier([API_KEY], resource=RESOURCE)

    token = await verifier.verify_token(API_KEY)

    assert token is not None
    assert token.resource == RESOURCE
    assert token.scopes == [API_KEY_SCOPE]
    assert token.client_id.startswith("api-key-")
    assert API_KEY not in token.client_id


async def test_verifier_rejects_unknown_key() -> None:
    verifier = ApiKeyVerifier([API_KEY], resource=RESOURCE)

    assert await verifier.verify_token("wrong-key") is None


async def test_verifier_rejects_non_ascii_key_without_raising() -> None:
    verifier = ApiKeyVerifier([API_KEY], resource=RESOURCE)

    assert await verifier.verify_token("café") is None


def test_http_server_rejects_missing_key() -> None:
    app = create_server(_settings()).streamable_http_app(json_response=True, host="testserver")

    with TestClient(app) as client:
        response = client.post("/mcp", json=_initialize_request())

    assert response.status_code == 401
    assert "Bearer" in response.headers["www-authenticate"]


def test_http_server_accepts_valid_bearer_key() -> None:
    app = create_server(_settings()).streamable_http_app(json_response=True, host="testserver")

    with TestClient(app) as client:
        response = client.post(
            "/mcp",
            json=_initialize_request(),
            headers={"Authorization": f"Bearer {API_KEY}"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["jsonrpc"] == "2.0"
    assert body["id"] == 1


def test_http_server_rejects_invalid_bearer_key() -> None:
    app = create_server(_settings()).streamable_http_app(json_response=True, host="testserver")

    with TestClient(app) as client:
        response = client.post(
            "/mcp",
            json=_initialize_request(),
            headers={"Authorization": "Bearer wrong-key"},
        )

    assert response.status_code == 401


def test_settings_parse_comma_separated_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEVECOOP_API_KEYS", "one, two ,three")

    assert Settings().api_keys == ["one", "two", "three"]


def test_settings_derive_public_url() -> None:
    settings = Settings(http_host="0.0.0.0", http_port=9000, http_path="mcp/")

    assert settings.http_path == "/mcp"
    assert settings.effective_public_url() == "http://127.0.0.1:9000/mcp"


def test_settings_use_public_url_override() -> None:
    settings = Settings(http_public_url="https://mcp.example.com/mcp/")

    assert settings.effective_public_url() == "https://mcp.example.com/mcp"


def test_settings_reject_public_url_without_scheme() -> None:
    settings = Settings(http_public_url="mcp.example.com/mcp")

    with pytest.raises(ConfigurationError, match="DEVECOOP_HTTP_PUBLIC_URL"):
        settings.effective_public_url()


def test_http_transport_requires_api_keys(tmp_path: Path) -> None:
    settings = Settings(wiki_path=tmp_path, api_keys=[])

    with pytest.raises(ConfigurationError, match="API key"):
        run_server(settings, transport="http")
