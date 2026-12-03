"""Startet ORBIT wie beim Nutzer (mit Ersatz-Ollama) und bedient das Dashboard im Browser."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")

REPO = Path(__file__).resolve().parents[1]
SHOTS = Path(os.environ.get("ORBIT_SCREENSHOTS", REPO / "dist" / "screenshots"))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url: str, proc: subprocess.Popen, seconds: float = 30) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"Server beendet: {proc.stdout.read() if proc.stdout else ''}")
        try:
            urllib.request.urlopen(url, timeout=1)
            return
        except Exception:
            time.sleep(0.2)
    raise TimeoutError(url)


def start(args: list[str], cwd: Path, url: str) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", *args], cwd=cwd,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    wait_for(url, proc)
    return proc


@pytest.fixture(scope="module")
def orbit(tmp_path_factory):
    root = tmp_path_factory.mktemp("orbit")
    shutil.copytree(REPO / "payload", root, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    o_port, a_port = free_port(), free_port()
    (root / "Anwendung" / "config").mkdir(parents=True, exist_ok=True)
    (root / "Anwendung" / "config" / "settings.json").write_text(json.dumps({
        "ollama_url": f"http://127.0.0.1:{o_port}", "default_model": "testmodell:latest", "max_loaded_models": 1,
    }), encoding="utf-8")
    procs = [start(["fake_ollama:app", "--port", str(o_port)], REPO / "tests", f"http://127.0.0.1:{o_port}/api/version")]
    try:
        procs.append(start(["backend.main:app", "--port", str(a_port)], root / "Anwendung", f"http://127.0.0.1:{a_port}/api/health"))
        yield f"http://127.0.0.1:{a_port}"
    finally:
        for p in procs:
            p.terminate()
            p.wait(10)


@pytest.mark.parametrize("width,height,name", [(1440, 900, "desktop"), (390, 844, "phone")])
def test_dashboard_screens_and_chat(orbit, width, height, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        # Karte lädt Kacheln aus dem Netz; im Test blockieren, damit nichts nach außen geht.
        page.route("http*://**", lambda r: r.continue_() if r.request.url.startswith(orbit) else r.abort())
        page.goto(orbit)
        page.wait_for_selector("#nav .nav")

        for nav_id in page.eval_on_selector_all(".nav[data-id]", "els => els.map(e => e.dataset.id)"):
            page.locator(f".nav[data-id='{nav_id}']").first.click(force=True)
            page.wait_for_timeout(250)
        assert not errors, errors
        # Mit vielen offenen Bereichen muss der Arbeitsbereich im Bildschirm bleiben und selbst scrollen,
        # sonst ist auf dem Handy alles unterhalb des ersten Bildschirms unerreichbar.
        box = page.evaluate("(() => { const r = document.querySelector('#ws').getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; })()")
        assert box[0] >= 0 and box[1] <= box[2] + 1, box

        page.locator(".nav[data-id='sprechen']").first.click(force=True)
        page.wait_for_selector("#orbitChatInput")
        page.wait_for_function("document.querySelector('#orbitChatState').textContent === 'Lokal verbunden'")
        page.fill("#orbitChatInput", f"Hallo vom {name}")
        page.click("#orbitChatSend")
        page.wait_for_function(f"document.querySelector('#orbitChatLog').innerText.includes('Antwort auf: Hallo vom {name}')")
        assert page.inner_text("#orbitChatState") == "Bereit"
        assert page.evaluate("document.documentElement.scrollWidth") <= width + 1
        page.screenshot(path=str(SHOTS / f"chat-{name}.png"))
        assert not errors, errors
        browser.close()


def test_chat_history_survives_restart_of_page(orbit):
    with urllib.request.urlopen(f"{orbit}/api/history?conversation_id=main&limit=100") as r:
        messages = json.load(r)["messages"]
    texts = [m["content"] for m in messages]
    assert any(t.startswith("Antwort auf: Hallo vom") for t in texts)
