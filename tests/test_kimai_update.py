"""Tests for the Kimai timesheet update confirmation request and log flow."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections.abc import Iterator
from datetime import datetime
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import SecretStr

from devecoop_mcp.config import KimaiConfig, Settings
from devecoop_mcp.core.errors import KimaiError
from devecoop_mcp.kimai.client import KimaiClient
from devecoop_mcp.kimai.confirmations import _confirmations, create_confirmation
from devecoop_mcp.kimai.models import (
    KimaiTimesheetUpdateConfirmationResponse,
    KimaiWrittenEntry,
)
from devecoop_mcp.kimai.timesheets import (
    log_timesheet_update,
    request_timesheet_update_confirmation,
)
from devecoop_mcp.server import create_server

ENTRY_ID = 28183
DEFAULT_USER = {
    "id": 7,
    "username": "MCP-test",
    "alias": "MCP test",
    "timezone": "Europe/Berlin",
    "enabled": True,
    "roles": ["ROLE_USER"],
}
API_USER = {
    "id": 1,
    "username": "shared-superuser",
    "alias": "Shared superuser",
    "timezone": "Europe/Berlin",
    "enabled": True,
    "roles": ["ROLE_SUPER_ADMIN"],
}
PROJECT = {"id": 3, "name": "Deve_General", "customer": 1, "parentTitle": "Devecoop"}
ACTIVITY = {"id": 5, "name": "Testing", "project": 3, "parentTitle": "Deve_General"}
OTHER_PROJECT = {"id": 8, "name": "Deve_Clientes", "customer": 2, "parentTitle": "Devecoop"}
OTHER_ACTIVITY = {"id": 2, "name": "Soporte", "project": 8, "parentTitle": "Deve_Clientes"}


@pytest.fixture(autouse=True)
def _clear_confirmations() -> Iterator[None]:
    """Isolate the in-memory confirmation store per test."""
    _confirmations.clear()
    yield
    _confirmations.clear()


def _update_payload(user_id: int = 7) -> dict[str, Any]:
    return {
        "kind": "update",
        "v": 1,
        "user_id": user_id,
        "entry_id": ENTRY_ID,
        "project_name": "Deve_General",
        "activity_name": "Testing",
        "expected": {},
        "changes": {},
    }


def _entry(
    entry_id: int = ENTRY_ID,
    begin: str = "2026-11-19T09:00:00-0300",
    end: str | None = "2026-11-19T10:00:00-0300",
    description: str | None = "Prueba MCP",
    user: int = 7,
    project: int = 3,
    activity: int = 5,
) -> dict[str, Any]:
    if end is None:
        duration = 1800
    else:
        begin_datetime = datetime.fromisoformat(begin[:19])
        end_datetime = datetime.fromisoformat(end[:19])
        duration = int((end_datetime - begin_datetime).total_seconds())
    return {
        "id": entry_id,
        "begin": begin,
        "end": end,
        "duration": duration,
        "description": description,
        "user": user,
        "project": project,
        "activity": activity,
    }


class FakeKimaiUpdate:
    """In-memory Kimai API used as the client transport in update tests."""

    def __init__(
        self,
        entries: list[dict[str, Any]] | None = None,
        list_entries: list[dict[str, Any]] | None = None,
    ) -> None:
        self.entries = entries if entries is not None else [_entry()]
        self.list_entries = list_entries
        self.projects = {3: dict(PROJECT), 8: dict(OTHER_PROJECT)}
        self.activities = {5: dict(ACTIVITY), 2: dict(OTHER_ACTIVITY)}
        self.requests: list[urllib.request.Request] = []
        self.patch_payloads: list[dict[str, Any]] = []
        self.patch_entry_ids: list[int] = []

    def __call__(
        self,
        request: urllib.request.Request,
        timeout: float,
    ) -> tuple[int, bytes]:
        self.requests.append(request)
        path = urllib.parse.urlsplit(request.full_url).path
        if path == "/api/users":
            return self._json([DEFAULT_USER])
        if path == "/api/users/me":
            return self._json(API_USER)
        if path == f"/api/users/{DEFAULT_USER['id']}":
            return self._json(DEFAULT_USER)
        if path == "/api/projects":
            return self._json(list(self.projects.values()))
        if path.startswith("/api/projects/"):
            return self._entity_response(self.projects, path)
        if path == "/api/activities":
            return self._json(list(self.activities.values()))
        if path.startswith("/api/activities/"):
            return self._entity_response(self.activities, path)
        if path == "/api/timesheets":
            return self._json(self._list_timesheets())
        if path.startswith("/api/timesheets/"):
            entry_id = int(path.rsplit("/", 1)[-1])
            if request.method == "PATCH":
                return self._patch(request, entry_id)
            return self._entry_response(entry_id)
        return 404, b'{"message": "Not Found"}'

    def _entity_response(
        self,
        entities: dict[int, dict[str, Any]],
        path: str,
    ) -> tuple[int, bytes]:
        entity_id = int(path.rsplit("/", 1)[-1])
        entity = entities.get(entity_id)
        if entity is None:
            return 404, b'{"message": "Not Found"}'
        return self._json(entity)

    def _list_timesheets(self) -> list[dict[str, Any]]:
        entries = self.list_entries if self.list_entries is not None else self.entries
        return [self._full_entry(entry) for entry in entries]

    def _full_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        project = self.projects[int(entry["project"])]
        activity = self.activities[int(entry["activity"])]
        return {
            **entry,
            "project": {"id": project["id"], "name": project["name"]},
            "activity": {"id": activity["id"], "name": activity["name"]},
        }

    def _entry_response(self, entry_id: int) -> tuple[int, bytes]:
        entry = self._find_entry(entry_id)
        if entry is None:
            return 404, b'{"message": "Not Found"}'
        return self._json(entry)

    def _find_entry(self, entry_id: int) -> dict[str, Any] | None:
        return next(
            (entry for entry in self.entries if int(entry["id"]) == entry_id),
            None,
        )

    def _patch(self, request: urllib.request.Request, entry_id: int) -> tuple[int, bytes]:
        raw_payload = json.loads(request.data or b"{}")
        assert isinstance(raw_payload, dict)
        payload: dict[str, Any] = raw_payload
        self.patch_payloads.append(payload)
        self.patch_entry_ids.append(entry_id)

        entry = self._find_entry(entry_id)
        if entry is None:
            return 404, b'{"message": "Not Found"}'

        updated = dict(entry)
        for field_name in ("begin", "end", "project", "activity"):
            if field_name in payload:
                updated[field_name] = payload[field_name]
        if "description" in payload:
            updated["description"] = payload["description"] or None
        updated["begin"] = _with_offset(str(updated["begin"]))
        updated["end"] = _with_offset(str(updated["end"]))
        begin_datetime = datetime.fromisoformat(str(updated["begin"])[:19])
        end_datetime = datetime.fromisoformat(str(updated["end"])[:19])
        updated["duration"] = int((end_datetime - begin_datetime).total_seconds())

        for index, existing in enumerate(self.entries):
            if int(existing["id"]) == entry_id:
                self.entries[index] = updated
                break
        return self._json(updated)

    @staticmethod
    def _json(payload: object) -> tuple[int, bytes]:
        return 200, json.dumps(payload).encode("utf-8")


def _with_offset(value: str) -> str:
    if len(value) <= 19:
        return f"{value}-0300"
    return value


def _make_config() -> KimaiConfig:
    return KimaiConfig(
        base_url="https://kimai.example.com",
        api_user="shared-superuser",
        api_token=SecretStr("super-secret-token"),
        default_user="MCP-test",
        default_begin_time="09:00",
    )


def _make_settings() -> Settings:
    return Settings(
        _env_file=None,
        kimai_url="https://kimai.example.com",
        kimai_api_user="shared-superuser",
        kimai_api_token="super-secret-token",
        kimai_default_user="MCP-test",
        kimai_default_begin_time="09:00",
    )


def _request_confirmation(
    fake: FakeKimaiUpdate,
    **overrides: Any,
) -> KimaiTimesheetUpdateConfirmationResponse:
    config = _make_config()
    arguments: dict[str, Any] = {"entry_id": ENTRY_ID, **overrides}
    return request_timesheet_update_confirmation(
        KimaiClient(config, transport=fake), config, **arguments
    )


def _log(fake: FakeKimaiUpdate, confirmation_code: str) -> KimaiWrittenEntry:
    config = _make_config()
    return log_timesheet_update(
        KimaiClient(config, transport=fake),
        config,
        confirmation_code,
    )


def _patch_requests(fake: FakeKimaiUpdate) -> list[urllib.request.Request]:
    return [request for request in fake.requests if request.method == "PATCH"]


def test_request_confirmation_changes_duration_and_reports_before_after() -> None:
    fake = FakeKimaiUpdate()

    response = _request_confirmation(fake, duration_minutes=240)

    assert response.entry_id == ENTRY_ID
    assert response.user.id == 7
    assert response.before.begin == "2026-11-19T09:00:00"
    assert response.before.end == "2026-11-19T10:00:00"
    assert response.before.duration_minutes == 60
    assert response.after.begin == "2026-11-19T09:00:00"
    assert response.after.end == "2026-11-19T13:00:00"
    assert response.after.duration_minutes == 240
    assert "Antes:" in response.summary
    assert "Después:" in response.summary
    assert "1 h (09:00–10:00)" in response.summary  # noqa: RUF001
    assert "4 h (09:00–13:00)" in response.summary  # noqa: RUF001
    assert response.expires_at
    assert _patch_requests(fake) == []


def test_request_confirmation_changes_begin_and_preserves_duration() -> None:
    fake = FakeKimaiUpdate()

    response = _request_confirmation(fake, begin="10:30")

    assert response.after.begin == "2026-11-19T10:30:00"
    assert response.after.end == "2026-11-19T11:30:00"
    assert response.after.duration_minutes == 60
    assert response.before.duration_minutes == 60


def test_request_confirmation_changes_end_and_preserves_begin() -> None:
    fake = FakeKimaiUpdate()

    response = _request_confirmation(fake, end="12:00")

    assert response.after.begin == "2026-11-19T09:00:00"
    assert response.after.end == "2026-11-19T12:00:00"
    assert response.after.duration_minutes == 180


def test_request_confirmation_changes_date_and_preserves_times_and_duration() -> None:
    fake = FakeKimaiUpdate()

    response = _request_confirmation(fake, date="2026-11-20")

    assert response.after.begin == "2026-11-20T09:00:00"
    assert response.after.end == "2026-11-20T10:00:00"
    assert response.after.duration_minutes == 60


def test_request_confirmation_changes_project_and_activity_to_a_compatible_pair() -> None:
    fake = FakeKimaiUpdate()

    response = _request_confirmation(fake, project="Deve_Clientes", activity="Soporte")

    assert response.after.project_id == 8
    assert response.after.project_name == "Deve_Clientes"
    assert response.after.activity_id == 2
    assert response.after.activity_name == "Soporte"
    assert "Proyecto: Deve_Clientes" in response.summary
    assert "Actividad: Soporte" in response.summary


def test_request_confirmation_clears_description_with_empty_string() -> None:
    fake = FakeKimaiUpdate()

    response = _request_confirmation(fake, description="")

    assert response.before.description == "Prueba MCP"
    assert response.after.description is None
    assert response.summary.count("Descripción:") == 1
    assert "Descripción: Prueba MCP" in response.summary


def test_request_confirmation_rejects_entry_from_another_user() -> None:
    fake = FakeKimaiUpdate(entries=[_entry(user=9)])

    with pytest.raises(
        ValueError,
        match="Only timesheets of the configured KIMAI_DEFAULT_USER can be edited",
    ):
        _request_confirmation(fake, duration_minutes=60)


def test_request_confirmation_rejects_running_entry() -> None:
    fake = FakeKimaiUpdate(entries=[_entry(end=None)])

    with pytest.raises(ValueError, match="Cannot edit a running timesheet"):
        _request_confirmation(fake, duration_minutes=60)


def test_request_confirmation_rejects_no_op() -> None:
    with pytest.raises(ValueError, match="does not change the entry"):
        _request_confirmation(FakeKimaiUpdate())


def test_request_confirmation_rejects_end_and_duration_together() -> None:
    with pytest.raises(ValueError, match="Provide either end or duration_minutes, not both"):
        _request_confirmation(FakeKimaiUpdate(), end="10:00", duration_minutes=60)


@pytest.mark.parametrize("invalid_time", ["25:00", "9:00", "09:60"])
def test_request_confirmation_rejects_invalid_time(invalid_time: str) -> None:
    with pytest.raises(ValueError):
        _request_confirmation(FakeKimaiUpdate(), begin=invalid_time)


def test_request_confirmation_rejects_end_before_begin() -> None:
    with pytest.raises(ValueError, match="end must be after begin"):
        _request_confirmation(FakeKimaiUpdate(), end="08:00")


def test_request_confirmation_rejects_overnight_duration() -> None:
    with pytest.raises(ValueError, match="must not cross midnight"):
        _request_confirmation(FakeKimaiUpdate(), begin="23:30", duration_minutes=60)


def test_request_confirmation_rejects_activity_from_another_project() -> None:
    with pytest.raises(ValueError, match="belongs to project"):
        _request_confirmation(FakeKimaiUpdate(), project="Deve_Clientes", activity="Testing")


def test_request_confirmation_rejects_duplicate_on_the_new_date() -> None:
    duplicate = _entry(
        entry_id=999,
        begin="2026-11-20T09:00:00-0300",
        end="2026-11-20T13:00:00-0300",
    )
    fake = FakeKimaiUpdate(entries=[_entry(), duplicate])

    with pytest.raises(ValueError, match="already exists") as exc_info:
        _request_confirmation(fake, date="2026-11-20", duration_minutes=240)

    assert "999" in str(exc_info.value)


def test_request_confirmation_does_not_treat_the_edited_entry_as_its_own_duplicate() -> None:
    # Simulate the list endpoint already reflecting the edited entry's new state.
    fake = FakeKimaiUpdate(
        entries=[_entry()],
        list_entries=[
            _entry(
                begin="2026-11-19T09:00:00-0300",
                end="2026-11-19T13:00:00-0300",
            )
        ],
    )

    response = _request_confirmation(fake, duration_minutes=240)

    assert response.after.end == "2026-11-19T13:00:00"


def test_log_applies_the_patch_with_only_changed_fields() -> None:
    fake = FakeKimaiUpdate()
    confirmation_request = _request_confirmation(fake, duration_minutes=240)

    written = _log(fake, confirmation_request.confirmation_code)

    assert fake.patch_payloads == [{"end": "2026-11-19T13:00:00"}]
    assert fake.patch_entry_ids == [ENTRY_ID]
    assert written.id == ENTRY_ID
    assert written.begin == "2026-11-19T09:00:00-0300"
    assert written.end == "2026-11-19T13:00:00-0300"
    assert written.duration_minutes == 240
    assert written.project_name == "Deve_General"
    assert written.activity_name == "Testing"
    assert written.description == "Prueba MCP"


def test_log_sends_project_activity_and_description_when_changed() -> None:
    fake = FakeKimaiUpdate()
    confirmation_request = _request_confirmation(
        fake,
        project="Deve_Clientes",
        activity="Soporte",
        description="Nueva descripción",
    )

    written = _log(fake, confirmation_request.confirmation_code)

    assert fake.patch_payloads == [
        {"project": 8, "activity": 2, "description": "Nueva descripción"}
    ]
    assert written.project_name == "Deve_Clientes"
    assert written.activity_name == "Soporte"
    assert written.description == "Nueva descripción"


def test_log_rejects_mistyped_code_without_patching() -> None:
    fake = FakeKimaiUpdate()
    confirmation_request = _request_confirmation(fake, duration_minutes=240)
    code = confirmation_request.confirmation_code
    replacement = "A" if code[0] != "A" else "B"
    mistyped = f"{replacement}{code[1:]}"

    with pytest.raises(ValueError, match="was not found") as exc_info:
        _log(fake, mistyped)

    assert "expired" not in str(exc_info.value)
    assert _patch_requests(fake) == []


def test_log_rejects_expired_code_without_patching() -> None:
    fake = FakeKimaiUpdate()
    code, _ = create_confirmation(_update_payload(), ttl_seconds=-1)

    with pytest.raises(ValueError, match="expired"):
        _log(fake, code)

    assert _patch_requests(fake) == []


def test_log_rejects_a_used_code_on_second_call() -> None:
    fake = FakeKimaiUpdate()
    confirmation_request = _request_confirmation(fake, duration_minutes=240)

    _log(fake, confirmation_request.confirmation_code)
    with pytest.raises(ValueError, match="already used"):
        _log(fake, confirmation_request.confirmation_code)

    assert len(fake.patch_payloads) == 1


def test_log_rejects_code_for_a_different_user_without_patching() -> None:
    fake = FakeKimaiUpdate()
    code, _ = create_confirmation(_update_payload(user_id=999))

    with pytest.raises(ValueError, match="different user"):
        _log(fake, code)

    assert _patch_requests(fake) == []


def test_log_rejects_entry_changed_since_confirmation_request_without_patching() -> None:
    fake = FakeKimaiUpdate()
    confirmation_request = _request_confirmation(fake, duration_minutes=240)
    fake.entries[0]["description"] = "Changed elsewhere"

    with pytest.raises(ValueError, match="changed since the confirmation request"):
        _log(fake, confirmation_request.confirmation_code)

    assert _patch_requests(fake) == []


def test_log_rejects_duplicate_appeared_after_confirmation_request_without_patching() -> None:
    fake = FakeKimaiUpdate()
    confirmation_request = _request_confirmation(fake, duration_minutes=240)
    fake.entries.append(
        _entry(
            entry_id=999,
            begin="2026-11-19T09:00:00-0300",
            end="2026-11-19T13:00:00-0300",
        )
    )

    with pytest.raises(KimaiError, match="already exists") as exc_info:
        _log(fake, confirmation_request.confirmation_code)

    assert "999" in str(exc_info.value)
    assert _patch_requests(fake) == []


def test_log_sends_empty_description_to_clear_it() -> None:
    fake = FakeKimaiUpdate()
    confirmation_request = _request_confirmation(fake, description="")

    written = _log(fake, confirmation_request.confirmation_code)

    assert fake.patch_payloads == [{"description": ""}]
    assert written.description is None


def test_log_never_sends_duration_user_or_delete() -> None:
    fake = FakeKimaiUpdate()
    confirmation_request = _request_confirmation(
        fake,
        date="2026-11-20",
        begin="10:00",
        end="12:00",
        project="Deve_Clientes",
        activity="Soporte",
        description="Actualizada",
    )

    _log(fake, confirmation_request.confirmation_code)

    payload = fake.patch_payloads[0]
    assert set(payload) <= {"begin", "end", "project", "activity", "description"}
    assert "duration" not in payload
    assert "user" not in payload
    assert all(request.method != "DELETE" for request in fake.requests)


async def test_update_tools_are_registered_when_configured() -> None:
    server = create_server(_make_settings())

    tool_names = {tool.name for tool in await server.list_tools()}
    assert "kimai_request_timesheet_update_confirmation" in tool_names
    assert "kimai_log_timesheet_update" in tool_names
    assert server.instructions is not None
    assert "kimai_request_timesheet_update_confirmation" in server.instructions
    assert "kimai_log_timesheet_update" in server.instructions


async def test_request_confirmation_tool_reports_real_validation_error() -> None:
    server = create_server(_make_settings())

    with pytest.raises(ToolError, match="Provide either end or duration_minutes, not both"):
        await server.call_tool(
            "kimai_request_timesheet_update_confirmation",
            {"entry_id": ENTRY_ID, "end": "10:00", "duration_minutes": 60},
        )
