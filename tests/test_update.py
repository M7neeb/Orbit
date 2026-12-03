"""Update flow between the desktop app and the backend: the app reports, the dashboard asks, the app installs."""
from __future__ import annotations

import pytest


@pytest.fixture
def update(orbit):
    orbit.api("/api/update/state", {"available": False, "version": None, "notes": None, "state": "idle", "error": None})
    orbit.api("/api/settings/update", {"auto_update": True})
    yield
    orbit.api("/api/update/state", {"available": False, "version": None, "notes": None, "state": "idle", "error": None})


def test_nothing_to_install_without_an_update(orbit, update):
    body = orbit.api("/api/update")[1]
    assert body["current"] == orbit.api("/api/health")[1]["version"]
    assert body["available"] is False and body["install_requested"] is False
    assert orbit.api("/api/update/install", {})[0] == 409


def test_app_reports_an_update_and_the_dashboard_asks_for_it(orbit, update):
    assert orbit.api("/api/update/state", {"available": True, "version": "9.9.1", "notes": "- Fehler behoben"})[0] == 200
    body = orbit.api("/api/update")[1]
    assert (body["available"], body["version"], body["notes"]) == (True, "9.9.1", "- Fehler behoben")
    assert body["desktop"] is True
    assert orbit.api("/api/update/install", {})[0] == 200
    assert orbit.api("/api/update")[1]["install_requested"] is True
    # The app picks the request up and reports progress; the request is then cleared.
    orbit.api("/api/update/state", {"state": "downloading", "progress": 40})
    body = orbit.api("/api/update")[1]
    assert body["state"] == "downloading" and body["progress"] == 40 and body["install_requested"] is False


def test_auto_update_setting_is_saved(orbit, update):
    assert orbit.api("/api/settings/update", {"auto_update": False})[1]["auto_update"] is False
    assert orbit.api("/api/update")[1]["auto_update"] is False
    assert orbit.api("/api/system")[1]["auto_update"] is False


def test_unknown_state_is_refused(orbit, update):
    assert orbit.api("/api/update/state", {"state": "kaputt"})[0] == 422
