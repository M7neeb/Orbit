"""WebUntis: the QR text, the one-time code, and reading a timetable from a stand-in server."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import webuntis  # noqa: E402


def test_otp_rfc_vector():
    key = base64.b32encode(b"12345678901234567890").decode()
    assert webuntis.otp(key, 59) == "287082"
    assert webuntis.otp(key, 1111111109) == "081804"
    assert webuntis.otp(key.lower() + "=", 59) == "287082", "case and padding do not matter"


def test_parse_qr():
    text = "untis://setschool?url=nessa.webuntis.com&school=gym-musterstadt&user=muneeb.khan&key=JBSWY3DPEHPK3PXP&schoolNumber=4242"
    assert webuntis.parse_qr(text) == {"server": "nessa.webuntis.com", "school": "gym-musterstadt", "user": "muneeb.khan", "key": "JBSWY3DPEHPK3PXP"}
    encoded = "untis://setschool?url=https%3A%2F%2Fnessa.webuntis.com%2F&school=Gym%20Muster&user=m%C3%BCller&key=JBSWY3DPEHPK3PXP"
    assert webuntis.parse_qr(encoded) == {"server": "nessa.webuntis.com", "school": "Gym Muster", "user": "müller", "key": "JBSWY3DPEHPK3PXP"}
    for bad in ("untis://setschool?url=a.webuntis.com&school=x&user=y", "hallo", "untis://setschool?url=a.com&school=x&user=y&key=!!!"):
        with pytest.raises(webuntis.UntisError, match="unvollständig"):
            webuntis.parse_qr(bad)


def test_base_url(monkeypatch):
    monkeypatch.delenv("ORBIT_UNTIS_URL", raising=False)
    assert webuntis.base_url("nessa.webuntis.com") == "https://nessa.webuntis.com/WebUntis/"
    monkeypatch.setenv("ORBIT_UNTIS_URL", "http://127.0.0.1:9/untis/WebUntis/")
    assert webuntis.base_url("nessa.webuntis.com") == "http://127.0.0.1:9/untis/WebUntis/"
