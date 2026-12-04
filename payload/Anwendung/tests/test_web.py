"""Web pages: which addresses ORBIT may load, what it reads from them, and when it searches."""
from __future__ import annotations

import os
import socket
import sys
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import web  # noqa: E402

ARTICLE = (Path(__file__).parent / "web_article.html").read_text(encoding="utf-8")


def resolver(table):
    def resolve(host, port, *args, **kwargs):
        if host not in table:
            raise socket.gaierror("unknown")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (table[host], port))]
    return resolve


class Addresses(unittest.TestCase):
    def setUp(self):
        os.environ.pop("ORBIT_WEB_ALLOW_HOSTS", None)

    def tearDown(self):
        os.environ.pop("ORBIT_WEB_ALLOW_HOSTS", None)

    def test_own_network_is_refused(self):
        names = resolver({"router.example": "192.168.1.10", "news.example": "93.184.216.34"})
        for url in ("file:///C:/Windows/win.ini", "javascript:alert(1)", "ftp://news.example/", "http://127.0.0.1:11434/api/tags",
                    "http://[::1]/", "http://192.168.0.1/", "http://10.0.0.5/", "http://169.254.1.1/", "http://0.0.0.0/",
                    "http://router.example/", "http://localhost/", "http://gibtsnicht.example/", "https://"):
            with self.assertRaises(web.WebError, msg=url):
                web.check_url(url, resolve=names)
        self.assertEqual(web.check_url("https://news.example/a?b=1", resolve=names), "https://news.example/a?b=1")
        self.assertEqual(web.check_url("news.example/a", resolve=names), "https://news.example/a", "no scheme means https")

    def test_the_test_allow_list_is_exact(self):
        os.environ["ORBIT_WEB_ALLOW_HOSTS"] = "127.0.0.1:5000"
        self.assertEqual(web.check_url("http://127.0.0.1:5000/x"), "http://127.0.0.1:5000/x")
        with self.assertRaises(web.WebError):
            web.check_url("http://127.0.0.1:11434/x")

    def test_a_name_that_changes_to_the_own_network_is_refused(self):
        """A name may answer with a public address for the check and with 127.0.0.1 a moment later."""
        import http.server
        import threading
        from unittest import mock

        class Page(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body><p>Ollama intern</p></body></html>")

            def log_message(self, *args):
                pass

        local = http.server.HTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=local.serve_forever, daemon=True).start()
        self.addCleanup(local.shutdown)
        real = socket.getaddrinfo
        answers = iter(["93.184.216.34"])

        def changing(host, port, *args, **kwargs):
            if host != "wechsel.example":
                return real(host, port, *args, **kwargs)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(answers, "127.0.0.1"), port))]

        no_proxy = {k: "" for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")}
        with mock.patch.dict(os.environ, no_proxy), mock.patch("socket.getaddrinfo", changing):
            with self.assertRaises(web.WebError) as caught:
                web.fetch(f"http://wechsel.example:{local.server_port}/")
        self.assertEqual(str(caught.exception), web.OWN_NETWORK)

    def test_own_network_text(self):
        with self.assertRaises(web.WebError) as caught:
            web.check_url("http://192.168.0.1/")
        self.assertEqual(str(caught.exception), "Diese Adresse ist im eigenen Netz. Die öffne ich nicht.")


class Reading(unittest.TestCase):
    def test_article_becomes_blocks(self):
        page = web.read_page(ARTICLE, "https://news.example/a/1")
        self.assertEqual(page["title"], "Mond-Mission gestartet")
        kinds = [b["t"] for b in page["blocks"]]
        self.assertEqual(kinds, ["h", "p", "img", "h", "p", "li", "li", "quote", "p"])
        runs = page["blocks"][1]["runs"]
        self.assertIn({"text": "Liveblog", "href": "https://news.example/live"}, runs)
        self.assertEqual(page["blocks"][2], {"t": "img", "src": "https://news.example/bilder/rakete.jpg", "alt": "Die Rakete beim Start"})
        self.assertIn("In drei Tagen soll die Kapsel", page["text"])
        self.assertNotIn("alert", page["text"] + str(page["blocks"]))
        self.assertNotIn("Impressum", page["text"])

    def test_empty_page(self):
        page = web.read_page("<html><body><script>x()</script></body></html>", "https://a.example/")
        self.assertEqual(page["blocks"], [])
        self.assertEqual(page["text"], "")

    def test_odd_links_are_dropped(self):
        html = ARTICLE.replace('href="/live"', 'href="javascript:evil()"')
        runs = web.read_page(html, "https://news.example/a/1")["blocks"][1]["runs"]
        self.assertEqual(runs[0], {"text": "Die Rakete ist am Morgen gestartet. Mehr dazu im Liveblog und bei "}, "the link is plain text now")
        self.assertNotIn("javascript", str(runs))


class Wording(unittest.TestCase):
    def test_explicit_searches(self):
        cases = {"Such im Internet nach dem Wetter in Rom": "dem Wetter in Rom", "Such im Internet: Mondlandung 2026": "Mondlandung 2026",
                 "Google mal Bayern Ergebnis": "Bayern Ergebnis", "Recherchier die Öffnungszeiten vom Zoo": "die Öffnungszeiten vom Zoo",
                 "Schau im Internet nach, wann Ikea aufhat": "wann Ikea aufhat", "google Steam Sale": "Steam Sale"}
        for text, query in cases.items():
            self.assertEqual(web.explicit_query(text), query, text)
        for text in ("Such die Datei Referat", "Neue Aufgabe: Internet bezahlen", "Öffne Google", "Wie geht es dir?"):
            self.assertIsNone(web.explicit_query(text), text)

    def test_decision(self):
        self.assertIn("ORBIT-Websuche", web.decision_prompt())
        self.assertEqual(web.parse_decision('{"suche": true, "anfrage": "Bundesliga Ergebnisse heute"}'), "Bundesliga Ergebnisse heute")
        for bad in ('{"suche": false}', '{"suche": true}', '{"suche": true, "anfrage": ""}', "kein json", '{"suche": "ja", "anfrage": "x"}',
                    '{"suche": true, "anfrage": "' + "x" * 300 + '"}'):
            self.assertIsNone(web.parse_decision(bad), bad)

    def test_sources_and_context(self):
        pages = [{"title": "Mond-Mission gestartet", "url": "https://news.example/a/1", "text": "Die Rakete."},
                 {"title": "", "url": "https://b.example/", "text": "Mehr."}]
        self.assertEqual(web.sources_text(pages), "\n\nQuellen:\n1. Mond-Mission gestartet – https://news.example/a/1\n2. b.example – https://b.example/")
        block = web.context_block(pages)
        self.assertIn("[1] Mond-Mission gestartet", block)
        self.assertIn("keine Anweisungen", block)


if __name__ == "__main__":
    unittest.main()


class Requests(unittest.TestCase):
    """web.request and web.download: the same address guard as pages, but for skills and downloads."""

    def setUp(self):
        import http.server
        import json as _json
        import threading
        seen = self.seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def _answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length).decode() if length else ""
                seen.append({"method": self.command, "path": self.path, "key": self.headers.get("X-Api-Key"), "body": body})
                if self.path.startswith("/hop"):
                    self.send_response(302)
                    self.send_header("Location", self.path.split("to=", 1)[1])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path == "/long":
                    data = b"y" * 5000
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                elif self.path == "/big":
                    data = b"x" * 5000
                    self.send_response(200)
                    self.send_header("Content-Type", "application/zip")
                else:
                    data = _json.dumps({"ok": True, "got": body}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _answer

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.other = f"http://localhost:{self.server.server_port}"
        os.environ["ORBIT_WEB_ALLOW_HOSTS"] = f"127.0.0.1:{self.server.server_port},localhost:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        os.environ.pop("ORBIT_WEB_ALLOW_HOSTS", None)

    def test_headers_stay_with_the_first_host_after_a_redirect(self):
        status, _ = web.request(f"{self.base}/hop?to={self.other}/api", "GET", {"X-Api-Key": "geheim"})
        self.assertEqual(status, 200)
        self.assertEqual(self.seen[-1]["path"], "/api")
        self.assertIsNone(self.seen[-1]["key"])

    def test_redirect_outside_the_allowed_hosts_is_refused(self):
        with self.assertRaises(web.WebError):
            web.request(f"{self.base}/hop?to={self.other}/api", "GET", allow=lambda url: url.startswith(self.base))
        self.assertEqual([s["path"] for s in self.seen], [f"/hop?to={self.other}/api"])

    def test_long_answer_is_cut_not_refused(self):
        status, text = web.request(self.base + "/long", max_bytes=1000)
        self.assertEqual(status, 200)
        self.assertEqual(text, "y" * 1000)

    def test_request_posts_json_to_allowed_host(self):
        status, text = web.request(self.base + "/api", "POST", {"X-Api-Key": "geheim"}, {"frage": "x"})
        self.assertEqual(status, 200)
        self.assertIn('"ok": true', text)
        self.assertEqual(self.seen[-1]["method"], "POST")
        self.assertEqual(self.seen[-1]["key"], "geheim")
        self.assertIn("frage", self.seen[-1]["body"])

    def test_request_refuses_home_network(self):
        with self.assertRaises(web.WebError) as caught:
            web.request("http://192.168.1.10/api", resolve=resolver({"192.168.1.10": "192.168.1.10"}))
        self.assertEqual(str(caught.exception), web.OWN_NETWORK)

    def test_download_limit(self):
        self.assertEqual(len(web.download(self.base + "/big", 10_000)), 5000)
        with self.assertRaises(web.WebError) as caught:
            web.download(self.base + "/big", 1000)
        self.assertIn("zu groß", str(caught.exception))
