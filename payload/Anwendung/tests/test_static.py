from __future__ import annotations

import ast
import hashlib
import os
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(os.environ.get("ORBIT_TEST_ROOT", Path(__file__).resolve().parents[2]))
APP = ROOT / "Anwendung"


class StaticHTMLParser(HTMLParser):
    pass


class OrbitStaticTests(unittest.TestCase):
    def test_backend_python_files_parse(self):
        files = list((APP / "backend").rglob("*.py"))
        self.assertGreaterEqual(len(files), 2)
        for path in files:
            ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))

    def test_core_single_model_guard_is_present(self):
        source = (APP / "backend" / "main.py").read_text(encoding="utf-8-sig")
        for marker in ("MODEL_LOCK", "assert_single_model", "max_loaded_models", "include_router(chat_stream.router)", "/api/dev/start"):
            self.assertIn(marker, source)

    def test_connections_share_their_certificates(self):
        # Without it every client reads all certificates again: a third of a second, several times per question.
        for path in (APP / "backend").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "httpx"
                        and node.func.attr in ("AsyncClient", "Client", "get", "post", "put", "delete", "request", "stream")):
                    with self.subTest(f"{path.name}:{node.lineno}"):
                        self.assertIn("net.tls()", [ast.unparse(k.value) for k in node.keywords if k.arg == "verify"])

    def test_certificates_are_read_once_and_still_checked(self):
        import ssl
        from backend import net
        self.assertIs(net.tls(), net.tls())
        self.assertEqual(net.tls().verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(net.tls().check_hostname)

    def test_page_and_its_files_belong_together(self):
        html = (APP / "frontend" / "index.html").read_text(encoding="utf-8-sig")
        parser = StaticHTMLParser()
        parser.feed(html)
        self.assertIn("ORBIT", html)
        for name in ("app.js", "index.css"):
            data = (APP / "frontend" / "next" / name).read_bytes().replace(b"\r\n", b"\n")
            self.assertIn(f"/static/next/{name}?v={hashlib.sha256(data).hexdigest()[:10]}", html)
        source = (APP / "frontend" / "next" / "app.js").read_text(encoding="utf-8")
        self.assertIn("/api/chat/stream", source)
        self.assertIn("/api/dev/status", source)

    def test_development_controller_is_separate_and_present(self):
        controller = APP / "backend" / "self_development.py"
        self.assertTrue(controller.exists())
        source = controller.read_text(encoding="utf-8-sig")
        self.assertIn("_static_tests", source)
        self.assertIn("_commit_changes", source)
        self.assertIn("self_development.py", source)


    def test_development_resumes_after_restart_and_cycle_checkpoint(self):
        source = (APP / "backend" / "main.py").read_text(encoding="utf-8-sig")
        self.assertIn("paused_after_restart", source)
        self.assertIn("if resume:", source)
        self.assertIn("if result.get(\"status\") == \"paused_cycle_limit\"", source)

    def test_v030_stability_markers(self):
        source = (APP / "backend" / "main.py").read_text(encoding="utf-8-sig")
        for marker in ("model_events", "num_ctx", "num_predict", "task.cancel()", "/api/ollama/test", "type(exc).__name__", "'restarting'", ".py.defekt"):
            self.assertIn(marker, source)
        self.assertNotIn("timeout=httpx.Timeout(900.0", source)

    def test_self_development_controller_is_not_an_allowed_target(self):
        import sys
        sys.path.insert(0, str(APP))
        try:
            from backend.self_development import _allowed_target
            with self.assertRaises(ValueError):
                _allowed_target(APP, "Anwendung/backend/self_development.py")
            with self.assertRaises(ValueError):
                _allowed_target(APP, "Anwendung/backend/main.py")
            for built in ("Anwendung/frontend/next/app.js", "Anwendung/frontend/next/new.css", "Anwendung/frontend/./next/index.css"):
                with self.assertRaises(ValueError):
                    _allowed_target(APP, built)
            self.assertEqual(_allowed_target(APP, "Anwendung/backend/extensions/new_feature.py").suffix, ".py")
            from backend.self_development import _check_python_policy
            import tempfile
            with tempfile.TemporaryDirectory() as td:
                source = Path(td) / "unsafe.py"
                source.write_text("import os\nos.remove('important.txt')", encoding="utf-8")
                with self.assertRaises(ValueError):
                    _check_python_policy(source)
        finally:
            sys.path.pop(0)


if __name__ == "__main__":
    unittest.main()
