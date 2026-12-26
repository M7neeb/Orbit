"""Reminders and replies reach paired phones as push notifications, once each."""
from __future__ import annotations

import base64
import datetime as dt
import json

import http_ece
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from test_memory_api import server, wait
from test_phone_api import PHONE, ask, pair

import pytest


@pytest.fixture(autouse=True)
def clean(orbit):
    orbit.fake({"reset": True, "loaded": []})
    yield
    orbit.fake({"reset": True, "loaded": []})


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class Phone:
    """A paired phone with a push subscription that points at the fake push service."""

    def __init__(self, orbit, api, name):
        self.name, self.orbit = name, orbit
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"0123456789abcdef"
        self.cookie = pair(api, name)
        public = self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        sub = {"endpoint": f"{orbit.ollama}/test/push/{name}", "keys": {"p256dh": b64(public), "auth": b64(self.auth)}}
        status, body, _ = ask(api, "/api/push/subscribe", sub, host=PHONE, cookie=self.cookie)
        assert status == 200, body

    def received(self) -> list[dict]:
        out = []
        for push in self.orbit.fake()["pushes"]:
            if push["name"] == self.name:
                plain = http_ece.decrypt(base64.b64decode(push["body"]), private_key=self.key, auth_secret=self.auth, version="aes128gcm")
                out.append(json.loads(plain))
        return out


def due_task(api, title, minutes_ago=1):
    when = dt.datetime.now() - dt.timedelta(minutes=minutes_ago)
    return api("/api/plan/tasks", {"title": title, "due_date": when.date().isoformat(), "due_time": when.strftime("%H:%M")})[1]


def tick(api):
    return api("/api/push/tick", {})


def test_push_key_and_subscribe_rules(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        key = ask(api, "/api/push/key", host=PHONE, cookie=pair(api))[1]["key"]
        assert len(base64.urlsafe_b64decode(key + "==")) == 65
        assert api("/api/push/key")[1]["key"] == key, "the same key every time"
        assert ask(api, "/api/push/subscribe", {"endpoint": "https://x", "keys": {"p256dh": "a", "auth": "b"}})[0] == 403, "the PC has no phone"
        assert ask(api, "/api/push/subscribe", {"endpoint": "https://x", "keys": {"p256dh": "a", "auth": "b"}}, host=PHONE)[0] == 401
    with server(orbit, tmp_path) as api:
        assert api("/api/push/key")[1]["key"] == key, "kept across restarts"


def test_reminder_reaches_phone_once(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        phone = Phone(orbit, api, "a")
        task = due_task(api, "Referat")
        tick(api)
        got = wait(phone.received)
        assert got == [{"title": "Referat", "body": got[0]["body"], "tag": f"rem-task-{task['id']}", "url": f"/?reminder=task:{task['id']}",
                        "kind": "task", "id": task["id"]}]
        tick(api)
        assert len(phone.received()) == 1
        assert api("/api/reminders/due")[1]["due"], "the PC toast still gets its own turn"
    with server(orbit, tmp_path) as api:
        tick(api)
        assert len(phone.received()) == 1, "not again after a restart"


def test_missed_reminders_come_as_one_summary(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        phone = Phone(orbit, api, "a")
        for i in range(5):
            due_task(api, f"Aufgabe {i}", minutes_ago=120 + i)
        tick(api)
        got = wait(phone.received)
        assert [(g["title"], g["body"]) for g in got] == [("5 Erinnerungen verpasst", "Aufgabe 4, Aufgabe 3, Aufgabe 2, und 2 weitere")]
        assert got[0]["url"] == "/" and "kind" not in got[0]
        tick(api)
        assert len(phone.received()) == 1


def test_dead_endpoint_is_removed_and_others_still_get_it(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        a, b = Phone(orbit, api, "a"), Phone(orbit, api, "b")
        orbit.fake({"push_status": {"a": 410}})
        due_task(api, "Lernen")
        tick(api)
        assert [g["title"] for g in wait(b.received)] == ["Lernen"]
        assert a.received() == []
        orbit.fake({"push_status": {}})
        due_task(api, "Zweite")
        tick(api)
        wait(lambda: len(b.received()) == 2)
        assert a.received() == [], "the dead subscription was deleted"


def test_failed_delivery_is_tried_again(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        phone = Phone(orbit, api, "a")
        orbit.fake({"push_status": {"a": 503}})
        due_task(api, "Lernen")
        tick(api)
        orbit.fake({"push_status": {}})
        tick(api)
        assert [g["title"] for g in wait(phone.received)] == ["Lernen"]


def test_done_on_any_channel_closes_it_everywhere(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        phone = Phone(orbit, api, "a")
        start = dt.datetime.now() + dt.timedelta(minutes=5)
        event = api("/api/plan/events", {"title": "Kino", "date": start.date().isoformat(), "time": start.strftime("%H:%M")})[1]
        assert ask(api, "/api/reminders/done", {"kind": "event", "id": event["id"]}, host=PHONE, cookie=phone.cookie)[0] == 200
        tick(api)
        assert phone.received() == [] and api("/api/reminders/due")[1]["due"] == []


def test_reply_push_only_to_the_phone_that_asked(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        a, b = Phone(orbit, api, "a"), Phone(orbit, api, "b")
        status, body, _ = ask(api, "/api/chat", {"message": "Hallo vom Handy"}, host=PHONE, cookie=a.cookie)
        assert status == 200
        got = wait(a.received)
        assert got[0]["tag"] == "reply" and got[0]["title"] == "ORBIT" and got[0]["body"] == body["response"][:140]
        assert got[0]["url"] == f"/#/chat/{body['conversation_id']}", "the tap leads to the answer"
        assert b.received() == []
        api("/api/chat", {"message": "Hallo vom PC"})
        assert len(a.received()) == 1, "messages typed at the PC send nothing"


def test_removed_phone_loses_its_subscription(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        phone = Phone(orbit, api, "a")
        device = api("/api/phone")[1]["devices"][0]
        api(f"/api/phone/devices/{device['id']}", method="DELETE")
        due_task(api, "Lernen")
        tick(api)
        assert phone.received() == []


def test_no_reply_buzz_while_orbit_is_open_on_the_phone(orbit, tmp_path):
    with server(orbit, tmp_path) as api:
        phone = Phone(orbit, api, "a")
        assert ask(api, "/api/phone/active", {"visible": True}, host=PHONE, cookie=phone.cookie)[0] == 200
        ask(api, "/api/chat", {"message": "Hallo"}, host=PHONE, cookie=phone.cookie)
        ask(api, "/api/phone/active", {"visible": False}, host=PHONE, cookie=phone.cookie)
        ask(api, "/api/chat", {"message": "Noch was"}, host=PHONE, cookie=phone.cookie)
        assert [g["body"] for g in wait(phone.received)] == ["Antwort auf: Noch was"]
