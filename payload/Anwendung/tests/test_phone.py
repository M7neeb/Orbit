"""Phone pairing, the remote check and the secrets store."""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import phone, secrets_store  # noqa: E402

NOW = dt.datetime(2026, 12, 3, 15, 0)


class Pairing(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        phone.init(self.con)
        phone.init(self.con)

    def test_code_pairs_once(self):
        code = phone.new_code(self.con, NOW)
        self.assertRegex(code, r"^\d{6}$")
        token = phone.pair(self.con, code, "iPhone", NOW)
        self.assertTrue(token and len(token) >= 40)
        self.assertIsNone(phone.pair(self.con, code, "Zweites", NOW), "a code works once")
        self.assertEqual(phone.device_for(self.con, token, NOW)["name"], "iPhone")
        stored = self.con.execute("SELECT token_hash FROM phone_devices").fetchone()[0]
        self.assertNotIn(token, stored, "only a hash is kept")

    def test_code_expires_after_ten_minutes(self):
        code = phone.new_code(self.con, NOW)
        self.assertIsNone(phone.pair(self.con, code, "iPhone", NOW + dt.timedelta(minutes=11)))

    def test_five_wrong_tries_end_the_code(self):
        code = phone.new_code(self.con, NOW)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertIsNone(phone.pair(self.con, wrong, "x", NOW))
        self.assertIsNone(phone.pair(self.con, code, "iPhone", NOW))

    def test_removed_device_and_unknown_token(self):
        token = phone.pair(self.con, phone.new_code(self.con, NOW), "iPhone", NOW)
        device = phone.device_for(self.con, token, NOW)
        phone.remove(self.con, device["id"])
        self.assertIsNone(phone.device_for(self.con, token, NOW))
        self.assertIsNone(phone.device_for(self.con, "", NOW))
        self.assertIsNone(phone.device_for(self.con, None, NOW))

    def test_name_is_trimmed(self):
        token = phone.pair(self.con, phone.new_code(self.con, NOW), "   " + "x" * 200, NOW)
        self.assertEqual(len(phone.device_for(self.con, token, NOW)["name"]), 60)
        token = phone.pair(self.con, phone.new_code(self.con, NOW), "  ", NOW)
        self.assertEqual(phone.device_for(self.con, token, NOW)["name"], "Handy")


class Remote(unittest.TestCase):
    def test_only_localhost_is_local(self):
        self.assertFalse(phone.is_remote("127.0.0.1:8765", {}))
        self.assertFalse(phone.is_remote("localhost:8765", {}))
        self.assertFalse(phone.is_remote("localhost", {}))
        self.assertTrue(phone.is_remote("pc.tail1.ts.net", {}))
        self.assertTrue(phone.is_remote("127.0.0.1:8765", {"x-forwarded-for": "100.64.0.2"}))
        self.assertTrue(phone.is_remote("", {}))
        self.assertTrue(phone.is_remote("127.0.0.1.evil.com", {}))


class Secrets(unittest.TestCase):
    def test_file_mode_for_tests(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.json"
            os.environ["ORBIT_SECRETS_FILE"] = str(path)
            try:
                self.assertIsNone(secrets_store.get("telegram_bot_token"))
                secrets_store.set("telegram_bot_token", "123:abc")
                self.assertEqual(secrets_store.get("telegram_bot_token"), "123:abc")
                self.assertEqual(json.loads(path.read_text()), {"telegram_bot_token": "123:abc"})
                secrets_store.delete("telegram_bot_token")
                secrets_store.delete("telegram_bot_token")
                self.assertIsNone(secrets_store.get("telegram_bot_token"))
            finally:
                del os.environ["ORBIT_SECRETS_FILE"]


if __name__ == "__main__":
    unittest.main()
