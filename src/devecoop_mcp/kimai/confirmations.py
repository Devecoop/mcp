"""Short, single-use confirmation codes for Kimai confirmation requests.

A confirmation request stores its normalized payload in memory and returns a
short code. The log tools exchange that code for the payload and then revalidate
the configured user, the expected state and duplicates before writing.

The code is a UX and integrity handle, not an authorization mechanism, and it
is not a secret. It is intentionally short so a model can pass it between tool
calls without mistyping a long opaque token.
"""

from __future__ import annotations

import copy
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

CONFIRMATION_TTL_SECONDS = 900
CONFIRMATION_RETENTION_SECONDS = 3600
CODE_LENGTH = 8
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

_NOT_FOUND_MESSAGE = (
    "The confirmation code was not found. It may have been mistyped, already used, "
    "or issued by a previous server process. Run the confirmation request again."
)
_INVALID_FORMAT_MESSAGE = (
    "The confirmation code must be the 8-character code from the confirmation request. "
    "Run the confirmation request again."
)
_EXPIRED_MESSAGE = "The confirmation code expired. Run the confirmation request again."
_ALREADY_USED_MESSAGE = (
    "This confirmation code was already used. Run the confirmation request again."
)


@dataclass
class PendingConfirmation:
    """A confirmation request payload waiting for its confirmation code to be used."""

    payload: dict[str, Any]
    created_at: float
    expires_at: float
    used_at: float | None = None


_confirmations: dict[str, PendingConfirmation] = {}
_lock = threading.Lock()


class ConfirmationCodeError(ValueError):
    """Base error for confirmation codes that cannot be used."""


class ConfirmationCodeNotFoundError(ConfirmationCodeError):
    """The code is unknown, for example after a restart or cleanup."""


class ConfirmationCodeInvalidFormatError(ConfirmationCodeError):
    """The normalized code does not have the expected length."""


class ConfirmationCodeExpiredError(ConfirmationCodeError):
    """The code expired before it was used."""


class ConfirmationCodeAlreadyUsedError(ConfirmationCodeError):
    """The code was already consumed by a previous log call."""


def _normalize_code(code: str) -> str:
    """Uppercase a code and drop quotes, spaces, hyphens and punctuation."""
    return "".join(character for character in code.upper() if character.isalnum())


def _generate_code_locked() -> str:
    """Return a unique code from the allowed alphabet. Caller holds the lock."""
    for _ in range(10):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if code not in _confirmations:
            return code
    raise RuntimeError("Unable to allocate a confirmation code; try again.")


def _cleanup_locked(now: float) -> None:
    """Drop entries past their retention window. Caller holds the lock."""
    stale_codes: list[str] = []
    for code, confirmation in _confirmations.items():
        removed_after = (
            confirmation.expires_at if confirmation.used_at is None else confirmation.used_at
        )
        if now > removed_after + CONFIRMATION_RETENTION_SECONDS:
            stale_codes.append(code)
    for code in stale_codes:
        del _confirmations[code]


def create_confirmation(
    payload: dict[str, Any],
    ttl_seconds: int = CONFIRMATION_TTL_SECONDS,
) -> tuple[str, str]:
    """Store a confirmation request payload and return its confirmation code and expiry."""
    now = time.time()
    with _lock:
        _cleanup_locked(now)
        code = _generate_code_locked()
        stored_payload = copy.deepcopy(payload)
        stored_payload.setdefault("v", 1)
        expires_at = now + ttl_seconds
        _confirmations[code] = PendingConfirmation(
            payload=stored_payload,
            created_at=now,
            expires_at=expires_at,
        )
    return code, datetime.fromtimestamp(expires_at, tz=UTC).isoformat()


def take_confirmation(code: str) -> dict[str, Any]:
    """Consume a confirmation code and return a copy of its confirmation request payload.

    The code is consumed on a successful return, even if a later validation in
    the caller fails. The caller must create the confirmation request again after
    a failure.

    Raises:
        ConfirmationCodeInvalidFormatError: If the normalized code has the wrong length.
        ConfirmationCodeNotFoundError: If the code is unknown.
        ConfirmationCodeAlreadyUsedError: If the code was already consumed.
        ConfirmationCodeExpiredError: If the code expired before it was used.
    """
    normalized_code = _normalize_code(code)
    if len(normalized_code) != CODE_LENGTH:
        raise ConfirmationCodeInvalidFormatError(_INVALID_FORMAT_MESSAGE)

    now = time.time()
    with _lock:
        _cleanup_locked(now)
        confirmation = _confirmations.get(normalized_code)
        if confirmation is None:
            raise ConfirmationCodeNotFoundError(_NOT_FOUND_MESSAGE)
        if confirmation.used_at is not None:
            raise ConfirmationCodeAlreadyUsedError(_ALREADY_USED_MESSAGE)
        if confirmation.expires_at <= now:
            raise ConfirmationCodeExpiredError(_EXPIRED_MESSAGE)
        confirmation.used_at = now
        return copy.deepcopy(confirmation.payload)
