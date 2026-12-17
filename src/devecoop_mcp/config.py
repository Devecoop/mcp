"""Application configuration loaded from environment variables and ``.env``."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from devecoop_mcp.core.errors import ConfigurationError

DEFAULT_INDEX_PATH = Path(".cache/wiki_index.sqlite3")
DEFAULT_KIMAI_BEGIN_TIME = "09:00"
_BEGIN_TIME_PATTERN = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
DEFAULT_HTTP_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = 8000
DEFAULT_HTTP_PATH = "/mcp"


@dataclass(frozen=True)
class KimaiConfig:
    """Validated Kimai connection settings."""

    base_url: str
    api_user: str
    api_token: SecretStr
    default_user: str
    default_begin_time: str


class Settings(BaseSettings):
    """Runtime configuration for the Devecoop MCP server.

    Features are optional and enabled by their own environment variables:
    ``WIKI_PATH`` enables the wiki oracle, and the ``KIMAI_*`` variables enable
    the Kimai integration. Metadata commands such as ``devecoop-mcp --help``
    and ``--version`` work without any configuration.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    wiki_path: Path | None = Field(
        default=None,
        description="Absolute path to the local clone of the Devecoop wiki.",
    )
    wiki_index_path: Path = Field(
        default=DEFAULT_INDEX_PATH,
        description="Path to the SQLite FTS5 index.",
    )
    wiki_base_url: str | None = Field(
        default=None,
        description="Optional GitLab base URL override for citation links.",
    )
    kimai_url: str | None = Field(
        default=None,
        description="Base URL of the Kimai instance, without the /api suffix.",
    )
    kimai_api_user: str | None = Field(
        default=None,
        description="Kimai API user sent in the X-AUTH-USER header.",
    )
    kimai_api_token: SecretStr | None = Field(
        default=None,
        description="Kimai API token sent in the X-AUTH-TOKEN header.",
    )
    kimai_default_user: str | None = Field(
        default=None,
        description="Default Kimai user username or numeric ID used as the target user.",
    )
    kimai_default_begin_time: str = Field(
        default=DEFAULT_KIMAI_BEGIN_TIME,
        description="Default begin time for new timesheets in 24-hour HH:MM format.",
    )
    log_level: str = Field(
        default="INFO",
        description="Log level for stderr logging.",
    )
    http_host: str = Field(
        default=DEFAULT_HTTP_HOST,
        validation_alias=AliasChoices("http_host", "DEVECOOP_HTTP_HOST"),
        description="Bind host for the HTTP transport.",
    )
    http_port: int = Field(
        default=DEFAULT_HTTP_PORT,
        validation_alias=AliasChoices("http_port", "DEVECOOP_HTTP_PORT"),
        description="Bind port for the HTTP transport.",
    )
    http_path: str = Field(
        default=DEFAULT_HTTP_PATH,
        validation_alias=AliasChoices("http_path", "DEVECOOP_HTTP_PATH"),
        description="Path of the MCP endpoint for the HTTP transport.",
    )
    http_public_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("http_public_url", "DEVECOOP_HTTP_PUBLIC_URL"),
        description=(
            "Public URL of the MCP endpoint, for example https://mcp.example.com/mcp. "
            "Used as the bearer-token resource and required behind a reverse proxy."
        ),
    )
    api_keys: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        validation_alias=AliasChoices("api_keys", "DEVECOOP_API_KEYS"),
        description="Comma-separated API keys accepted as bearer tokens by the HTTP transport.",
    )

    @field_validator(
        "wiki_path",
        "wiki_base_url",
        "kimai_url",
        "kimai_api_user",
        "kimai_api_token",
        "kimai_default_user",
        "http_public_url",
        mode="before",
    )
    @classmethod
    def _empty_string_to_none(cls, value: object) -> object:
        """Treat empty environment values as unset."""
        if isinstance(value, SecretStr):
            return None if not value.get_secret_value().strip() else value
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("kimai_url", mode="after")
    @classmethod
    def _normalize_kimai_url(cls, value: str | None) -> str | None:
        """Normalize the Kimai base URL and validate its scheme."""
        if value is None:
            return None
        normalized = value.strip().rstrip("/")
        if normalized.endswith("/api"):
            normalized = normalized[: -len("/api")].rstrip("/")
        if not normalized.startswith(("http://", "https://")):
            raise ValueError("KIMAI_URL must start with http:// or https://")
        return normalized

    @field_validator("kimai_default_begin_time")
    @classmethod
    def _validate_default_begin_time(cls, value: str) -> str:
        """Require a valid 24-hour HH:MM time."""
        if _BEGIN_TIME_PATTERN.fullmatch(value) is None:
            raise ValueError("KIMAI_DEFAULT_BEGIN_TIME must use 24-hour HH:MM format")
        return value

    @field_validator("api_keys", mode="before")
    @classmethod
    def _split_api_keys(cls, value: object) -> object:
        """Split a comma-separated ``DEVECOOP_API_KEYS`` value into a list."""
        if value is None:
            return []
        if isinstance(value, str):
            return [api_key.strip() for api_key in value.split(",") if api_key.strip()]
        return value

    @field_validator("http_path")
    @classmethod
    def _normalize_http_path(cls, value: str) -> str:
        """Normalize the HTTP endpoint path to a leading slash and no trailing slash."""
        path = value.strip()
        if not path.startswith("/"):
            path = f"/{path}"
        if len(path) > 1:
            path = path.rstrip("/")
        return path or "/"

    def require_api_keys(self) -> list[str]:
        """Return the configured API keys.

        Raises:
            ConfigurationError: If no API key is configured for the HTTP transport.
        """
        if not self.api_keys:
            raise ConfigurationError(
                "HTTP transport requires at least one API key. Set DEVECOOP_API_KEYS "
                "to a comma-separated list of keys generated with "
                "'devecoop-mcp keygen' (see .env.example)."
            )
        return self.api_keys

    def effective_public_url(self) -> str:
        """Return the public URL of the MCP endpoint used as the bearer-token resource.

        Raises:
            ConfigurationError: If ``DEVECOOP_HTTP_PUBLIC_URL`` is set but is not
                an absolute HTTP(S) URL, for example when the scheme is missing.
        """
        if self.http_public_url is not None:
            public_url = self.http_public_url.rstrip("/")
            parts = urlsplit(public_url)
            if parts.scheme not in {"http", "https"} or not parts.netloc:
                raise ConfigurationError(
                    f"DEVECOOP_HTTP_PUBLIC_URL must be an absolute HTTP(S) URL, got "
                    f"{public_url!r}. Include the scheme and host, for example "
                    "'https://mcp.example.com/mcp'."
                )
            return public_url

        host = self.http_host
        if host in {"0.0.0.0", "::", "[::]"}:
            host = DEFAULT_HTTP_HOST
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        return f"http://{host}:{self.http_port}{self.http_path}"

    def require_wiki_path(self) -> Path:
        """Return the configured wiki path.

        Raises:
            ConfigurationError: If ``WIKI_PATH`` is not set.
        """
        if self.wiki_path is None:
            raise ConfigurationError(
                "Missing required environment variable WIKI_PATH. "
                "Set it to the absolute path of your local wiki clone "
                "(see .env.example)."
            )
        return self.wiki_path.expanduser().resolve()

    def kimai_config(self) -> KimaiConfig | None:
        """Return the Kimai configuration, validating its required variables.

        Returns:
            The Kimai configuration, or ``None`` when the four required Kimai
            variables are all unset.

        Raises:
            ConfigurationError: If the Kimai configuration is incomplete.
        """
        kimai_url = self.kimai_url
        api_user = self.kimai_api_user
        api_token = self.kimai_api_token
        default_user = self.kimai_default_user

        if (
            kimai_url is not None
            and api_user is not None
            and api_token is not None
            and default_user is not None
        ):
            return KimaiConfig(
                base_url=kimai_url,
                api_user=api_user,
                api_token=api_token,
                default_user=default_user,
                default_begin_time=self.kimai_default_begin_time,
            )

        missing = [
            name
            for name, value in (
                ("KIMAI_URL", kimai_url),
                ("KIMAI_API_USER", api_user),
                ("KIMAI_API_TOKEN", api_token),
                ("KIMAI_DEFAULT_USER", default_user),
            )
            if value is None
        ]
        if len(missing) == 4:
            return None
        raise ConfigurationError(
            "Incomplete Kimai configuration. Missing environment variables: " + ", ".join(missing)
        )
