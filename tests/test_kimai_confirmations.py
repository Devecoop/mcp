"""Tests for the Kimai confirmation request codes."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import datetime

import pytest

from devecoop_mcp.kimai.confirmations import (
    CODE_ALPHABET,
    CODE_LENGTH,
    CONFIRMATION_RETENTION_SECONDS,
    ConfirmationCodeAlreadyUsedError,
    ConfirmationCodeExpiredError,
    ConfirmationCodeInvalidFormatError,
    ConfirmationCodeNotFoundError,
    _confirmations,
    create_confirmation,
    take_confirmation,
)


@pytest.fixture(autouse=True)
def _clear_confirmations() -> Iterator[None]:
    """Isolate the in-memory confirmation store per test."""
    _confirmations.clear()
    yield
    _confirmations.clear()


def test_create_confirmation_returns_short_code_from_alphabet() -> None:
    code, expires_at = create_confirmation({"kind": "create"})

    assert len(code) == CODE_LENGTH
    assert set(code) <= set(CODE_ALPHABET)
    assert datetime.fromisoformat(expires_at).tzinfo is not None


def test_two_confirmation_requests_get_different_codes() -> None:
    first, _ = create_confirmation({"kind": "create", "marker": 1})
    second, _ = create_confirmation({"kind": "create", "marker": 2})

    assert first != second


def test_take_confirmation_returns_the_stored_payload() -> None:
    code, _ = create_confirmation(
        {"kind": "create", "user_id": 7, "entries": [{"begin": "2026-11-19T09:00:00"}]}
    )

    payload = take_confirmation(code)

    assert payload["kind"] == "create"
    assert payload["user_id"] == 7
    assert payload["entries"] == [{"begin": "2026-11-19T09:00:00"}]
    assert payload["v"] == 1


def test_a_code_cannot_be_used_twice() -> None:
    code, _ = create_confirmation({"kind": "create"})
    take_confirmation(code)

    with pytest.raises(ConfirmationCodeAlreadyUsedError, match="already used"):
        take_confirmation(code)


def test_expired_code_is_rejected() -> None:
    code, _ = create_confirmation({"kind": "create"}, ttl_seconds=-1)

    with pytest.raises(ConfirmationCodeExpiredError, match="expired"):
        take_confirmation(code)


def test_unknown_code_is_not_found_instead_of_expired() -> None:
    with pytest.raises(ConfirmationCodeNotFoundError, match="not found") as exc_info:
        take_confirmation("ABCDEFGH")

    message = str(exc_info.value)
    assert "mistyped" in message
    assert "expired" not in message


def test_code_is_normalized_before_lookup() -> None:
    variants = [
        lambda code: code.lower(),
        lambda code: f" {code} ",
        lambda code: f"{code[:4]}-{code[4:]}",
        lambda code: f'"{code}"',
        lambda code: f"({code}).",
    ]

    for index, variant in enumerate(variants):
        code, _ = create_confirmation({"kind": "create", "marker": index})
        assert take_confirmation(variant(code))["marker"] == index


def test_wrong_length_code_is_rejected_as_invalid_format() -> None:
    with pytest.raises(ConfirmationCodeInvalidFormatError, match="8-character code"):
        take_confirmation("ABC")


def test_server_restart_makes_code_not_found() -> None:
    code, _ = create_confirmation({"kind": "create"})
    _confirmations.clear()

    with pytest.raises(ConfirmationCodeNotFoundError, match="not found"):
        take_confirmation(code)


def test_retention_window_turns_stale_codes_into_not_found() -> None:
    expired_code, _ = create_confirmation({"kind": "create"}, ttl_seconds=-1)
    used_code, _ = create_confirmation({"kind": "create"})
    take_confirmation(used_code)

    stale_at = time.time() - CONFIRMATION_RETENTION_SECONDS - 1
    _confirmations[expired_code].expires_at = stale_at
    used_confirmation = _confirmations[used_code]
    assert used_confirmation.used_at is not None
    used_confirmation.used_at = stale_at

    with pytest.raises(ConfirmationCodeNotFoundError, match="not found"):
        take_confirmation(expired_code)
    with pytest.raises(ConfirmationCodeNotFoundError, match="not found"):
        take_confirmation(used_code)
