"""Phone pairing, the remote check and the secrets store."""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock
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


STATUS = json.dumps({"BackendState": "Running", "Self": {"DNSName": "orbit-pc.tail1a2b.ts.net."}})


def runner(answers):
    """A stand-in for the tailscale program: answers[first argument] = (exit code, output)."""
    calls = []

    def run(args):
        calls.append(args)
        if args[:2] == ["serve", "status"]:
            return answers.get("serving", (0, "null"))
        return answers.get(args[0], (1, "unknown"))
    run.calls = calls
    return run


class Tailscale(unittest.TestCase):
    def setUp(self):
        # ORBIT also runs these from inside a server that was started with the stand-in.
        clean = mock.patch.dict(os.environ)
        clean.start()
        self.addCleanup(clean.stop)
        os.environ.pop("ORBIT_TAILSCALE_FAKE", None)

    def test_not_installed(self):
        state = phone.tailscale_state(8765, run=runner({}), exe=None)
        self.assertEqual(state, {"installed": False, "running": False, "url": None, "problem": "missing", "enable_url": None})

    def test_stopped(self):
        stopped = json.dumps({"BackendState": "Stopped", "Self": {"DNSName": "orbit-pc.tail1a2b.ts.net."}})
        state = phone.tailscale_state(8765, run=runner({"status": (0, stopped)}), exe="tailscale")
        self.assertEqual((state["running"], state["problem"]), (False, "stopped"))

    def test_running(self):
        state = phone.tailscale_state(8765, run=runner({"status": (0, STATUS)}), exe="tailscale")
        self.assertEqual(state, {"installed": True, "running": True, "url": "https://orbit-pc.tail1a2b.ts.net",
                                 "problem": None, "enable_url": None})

    def test_serve(self):
        run = runner({"status": (0, STATUS), "serve": (0, "Available within your tailnet: https://orbit-pc.tail1a2b.ts.net/")})
        state = phone.tailscale_serve(8765, run=run, exe="tailscale")
        self.assertEqual((state["url"], state["problem"]), ("https://orbit-pc.tail1a2b.ts.net", None))
        self.assertIn(["serve", "--bg", "--https=443", "http://127.0.0.1:8765"], run.calls)

    def test_an_address_another_program_uses_is_left_alone(self):
        def site(port, target):
            return {"TCP": {str(port): {"HTTPS": True}}, "Web": {f"orbit-pc.tail1a2b.ts.net:{port}": {"Handlers": {"/": {"Proxy": target}}}}}

        others = {**site(8443, "http://127.0.0.1:8080"), "Foreground": {"7e46": site(443, "http://127.0.0.1:56243")}}
        run = runner({"status": (0, STATUS), "serving": (0, json.dumps(others)), "serve": (0, "ok")})
        state = phone.tailscale_serve(8765, run=run, exe="tailscale")
        self.assertEqual((state["url"], state["problem"]), ("https://orbit-pc.tail1a2b.ts.net:10000", None))
        self.assertEqual([c for c in run.calls if "--bg" in c], [["serve", "--bg", "--https=10000", "http://127.0.0.1:8765"]])

        ours = {**site(10000, "http://127.0.0.1:8765"), "Foreground": others["Foreground"]}
        run = runner({"status": (0, STATUS), "serving": (0, json.dumps(ours))})
        self.assertEqual(phone.tailscale_state(8765, run=run, exe="tailscale")["url"], "https://orbit-pc.tail1a2b.ts.net:10000")
        self.assertEqual(phone.tailscale_serve(8765, run=run, exe="tailscale")["url"], "https://orbit-pc.tail1a2b.ts.net:10000")
        self.assertFalse([c for c in run.calls if "--bg" in c], "the address is there already")

    def test_nothing_is_replaced_when_tailscale_does_not_say_what_it_serves(self):
        run = runner({"status": (0, STATUS), "serving": (1, "boom"), "serve": (0, "ok")})
        self.assertEqual(phone.tailscale_serve(8765, run=run, exe="tailscale")["problem"], "failed")
        self.assertFalse([c for c in run.calls if "--bg" in c])

    def test_serve_not_allowed_yet(self):
        text = "Serve is not enabled on your tailnet.\nTo enable, visit:\n\n         https://login.tailscale.com/f/serve?node=abc123\n"
        state = phone.tailscale_serve(8765, run=runner({"status": (0, STATUS), "serve": (1, text)}), exe="tailscale")
        self.assertEqual((state["problem"], state["enable_url"]), ("https_off", "https://login.tailscale.com/f/serve?node=abc123"))

    def test_serve_fails_otherwise(self):
        state = phone.tailscale_serve(8765, run=runner({"status": (0, STATUS), "serve": (1, "boom")}), exe="tailscale")
        self.assertEqual(state["problem"], "failed")
        stopped = runner({"status": (0, json.dumps({"BackendState": "NeedsLogin", "Self": {}}))})
        self.assertEqual(phone.tailscale_serve(8765, run=stopped, exe="tailscale")["problem"], "stopped")
        self.assertFalse([c for c in stopped.calls if c[0] == "serve"], "nothing to serve while Tailscale is off")

    def test_fake_for_tests(self):
        os.environ["ORBIT_TAILSCALE_FAKE"] = json.dumps({"installed": True, "running": True, "url": "https://x.ts.net", "problem": None, "enable_url": None})
        self.assertEqual(phone.tailscale_serve(8765)["url"], "https://x.ts.net")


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
