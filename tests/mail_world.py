"""A mail account and calendars on this machine, for the browser tests."""
from __future__ import annotations

import json

import pytest
from test_calendar_api import dav, ics, stamp, tomorrow  # noqa: F401
from test_mail_api import note

TS = {"installed": True, "running": True, "url": "https://orbit-pc.tail1a2b.ts.net", "problem": None, "enable_url": None}


@pytest.fixture
def world(orbit, tmp_path, monkeypatch, dav):  # noqa: F811
    port = orbit.ollama.rsplit(":", 1)[1]
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", f"127.0.0.1:{port}")
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(TS))
    dav.box.add(note("Treffen", text="Hallo Muneeb,\nder Plan steht hier: https://example.org/plan.\nLisa", message_id="<treffen-1@example.org>"))
    dav.box.add(note("Noten", sender="Schule <info@schule.de>", text="Die Noten sind da."))
    orbit.fake({"caldav": {"events": {"home": {"a.ics": ics("a", stamp(tomorrow(), 14), "Zahnarzt", "LOCATION:Praxis")},
                                      "shared": {"f.ics": ics("f", stamp(tomorrow(), 18), "Familienessen")}},
                           "ics": {"schule": ics("g1", stamp(tomorrow(), 8), "Mathe-Klausur")["ics"]}}})
    return dav


def point_at_fake(page, fake):
    """The settings form sends no servers for iCloud; in the test they are the fake ones on this machine."""
    account = fake.account()

    def handle(route):
        if route.request.method != "POST":
            return route.continue_()
        body = {**json.loads(route.request.post_data), **{k: account[k] for k in ("imap_host", "imap_port", "smtp_host", "smtp_port")}}
        route.continue_(post_data=json.dumps(body))
    page.route("**/api/mail/accounts", handle)
