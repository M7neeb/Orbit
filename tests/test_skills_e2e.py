"""Settings → Skills und Add-ons in a real browser: taking skills over, the consent view, rights, WebUntis."""
from __future__ import annotations

import json

import pytest
from test_memory_api import server
from test_pc_e2e import pc_page, say
from test_phone_e2e import TS, paired_page
from test_skills_api import BRIEFE, install_zip, put_skill, skill_md
from test_untis_api import QR

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def world(orbit, tmp_path, monkeypatch):
    port = orbit.ollama.rsplit(":", 1)[1]
    monkeypatch.setenv("ORBIT_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ORBIT_SECRETS_FILE", str(tmp_path / "secrets.json"))
    monkeypatch.setenv("ORBIT_GITHUB_API", orbit.ollama + "/github")
    monkeypatch.setenv("ORBIT_UNTIS_URL", orbit.ollama + "/untis/WebUntis/")
    monkeypatch.setenv("ORBIT_UNTIS_MIN_GAP_S", "0")
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", f"127.0.0.1:{port}")
    monkeypatch.setenv("ORBIT_TAILSCALE_FAKE", json.dumps(TS))
    orbit.fake({"reset": True, "loaded": []})
    orbit.fake({"untis": {"weekend": True}})
    yield tmp_path / "home"
    orbit.fake({"reset": True, "loaded": []})


def open_skills(page):
    page.keyboard.press("Alt+0")
    box = page.locator("#skillSection")
    box.wait_for()
    box.scroll_into_view_if_needed()
    return box


def shoot(page, box, path):
    box.scroll_into_view_if_needed()
    page.screenshot(path=str(path))


def test_skills_on_the_pc(orbit, tmp_path, world):
    put_skill(world / ".claude" / "skills" / "briefe", BRIEFE)
    put_skill(world / ".codex" / "skills" / "wetter-api", {"SKILL.md": skill_md("wetter-api", "Fragt eine Wetter-API ab.", orbit_hosts="api.wetter.example",
                                                                                     orbit_secrets="token@api.wetter.example:X-Api-Key")})
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = pc_page(pw, api)
        box = open_skills(page)
        assert box.locator(".sk-addon .sk-row").inner_text().startswith("WebUntis")
        box.get_by_text("Noch kein Skill.").wait_for()

        box.get_by_role("button", name="Von diesem PC übernehmen").click()
        found = box.locator("#skLocal")
        found.get_by_text("Claude · Schreibt Briefe im Ton des Nutzers.").wait_for()
        found.get_by_label("wetter-api").check()
        found.get_by_role("button", name="Weiter").click()
        consent = box.locator("#skConsent")
        consent.get_by_text("Darf diese Websites abrufen: api.wetter.example", exact=False).wait_for()
        assert "wetter-api" in consent.inner_text() and "Codex" in consent.inner_text()
        for theme in ("light", "dark"):
            page.evaluate(f"document.documentElement.dataset.theme='{theme}'")
            shoot(page, consent, tmp_path / ("skills-consent.png" if theme == "light" else "skills-consent-dark.png"))
        page.evaluate("document.documentElement.dataset.theme='light'")
        consent.get_by_role("button", name="Installieren").click()
        row = box.locator("#skList li", has_text="wetter-api")
        row.wait_for()
        assert row.locator("input[type=checkbox]").is_checked()

        row.get_by_role("button", name="Öffnen").click()
        detail = box.locator("#skDetail")
        detail.get_by_text("Fragt eine Wetter-API ab.").wait_for()
        assert detail.locator("#skHosts").input_value() == "", "the skill's own sites are not in the editable list"
        detail.get_by_text("Laut SKILL.md: api.wetter.example").wait_for()
        detail.locator("input[data-secret=token]").fill("geheim-123")
        detail.get_by_role("button", name="Schlüssel speichern").click()
        detail.get_by_text("gespeichert", exact=True).wait_for()
        assert detail.locator("input[data-secret=token]").input_value() == ""
        assert "geheim-123" not in page.content()

        detail.locator("#skScripts").check()
        box.locator("#skConsent").get_by_text("Darf Skripte auf diesem PC ausführen", exact=False).wait_for()
        box.locator("#skConsent").get_by_role("button", name="Erlauben").click()
        detail.get_by_text("Gespeichert.").wait_for()
        assert api("/api/skills/wetter-api")[1]["perms"]["scripts"] is True

        row = box.locator("#skList li", has_text="wetter-api")
        row.locator("input[type=checkbox]").uncheck()
        page.wait_for_function("fetch('/api/skills/wetter-api').then(r=>r.json()).then(d=>window.__off=!d.enabled) && window.__off")

        box.get_by_role("button", name="Neuer Skill").click()
        form = box.locator("#skNew")
        form.locator("#skNewName").fill("Mein Skill")
        form.locator("#skNewDesc").fill("Fasst Texte kurz zusammen.")
        form.locator("#skNewText").fill("Fass in drei Sätzen zusammen.")
        form.get_by_role("button", name="Speichern").click()
        form.get_by_text("Der Name: nur kleine Buchstaben", exact=False).wait_for()
        form.locator("#skNewName").fill("kurz")
        form.get_by_role("button", name="Speichern").click()
        box.locator("#skList li", has_text="kurz").wait_for()

        with page.expect_download() as download:
            box.locator("#skList li", has_text="kurz").get_by_role("button", name="Teilen").click()
        assert download.value.suggested_filename == "kurz.zip"

        for theme in ("light", "dark"):
            page.evaluate(f"document.documentElement.dataset.theme='{theme}'")
            shoot(page, box, tmp_path / f"skills-{theme}.png")
        page.evaluate("document.documentElement.dataset.theme='light'")

        row = box.locator("#skList li", has_text="kurz")
        row.get_by_role("button", name="Entfernen").click()
        row.get_by_role("button", name="Wirklich entfernen?").click()
        page.wait_for_function("![...document.querySelectorAll('#skList li')].some(li=>li.textContent.includes('kurz'))")

        orbit.fake({"skill": {"skill": "wetter-api"}})
        api("/api/skills/wetter-api", {"enabled": True})
        bubble = say(page, "Was meldet der Dienst für morgen?")
        bubble.locator(".skill-used").get_by_text("wetter-api").wait_for()
        assert not bubble.inner_text().rstrip().endswith("Skill: wetter-api"), "the line is a label, not raw text"
        page.reload()
        page.locator(".nav[data-id='sprechen']").first.click(force=True)
        page.locator("#orbitChatLog .skill-used").first.wait_for()
        assert not errors, errors


def test_untis_setup_and_termine(orbit, tmp_path, world):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = pc_page(pw, api)
        # Hold the first status answers back: the buttons must work before the data is in.
        held = []
        page.route("**/api/untis", lambda route: held.append(route))
        page.route("**/api/skills", lambda route: held.append(route))
        box = open_skills(page)
        addon = box.locator(".sk-addon")
        addon.get_by_role("button", name="Einrichten").click()
        box.get_by_role("button", name="Neuer Skill").click()
        for route in held:
            route.continue_()
        page.unroute("**/api/untis")
        page.unroute("**/api/skills")
        box.locator("#skNew #skNewName").wait_for()
        addon.get_by_text("Verbindet sich mit dem WebUntis-Server deiner Schule.").wait_for()
        addon.locator("#untisQr").fill("kein QR-Code")
        addon.get_by_role("button", name="Verbinden").click()
        addon.locator("#untisInfo").filter(has_text="QR").wait_for()
        addon.locator("#untisQr").fill(QR)
        addon.get_by_role("button", name="Verbinden").click()
        addon.locator("#untisState").filter(has_text="Muneeb Khan").wait_for()
        assert "JBSWY3DPEHPK3PXP" not in page.content()
        addon.get_by_role("button", name="Jetzt abrufen").click()
        addon.locator("#untisInfo").filter(has_text="Abgerufen").wait_for()

        page.keyboard.press("Alt+2")
        tile = page.locator(".tile[data-id=kalender]")
        lesson = tile.locator(".ap", has_text="Mathematik").first
        lesson.wait_for()
        assert "Raum 112" in lesson.inner_text()
        lesson.scroll_into_view_if_needed()
        page.screenshot(path=str(tmp_path / "termine-untis.png"))

        box = open_skills(page)
        addon = box.locator(".sk-addon")
        addon.get_by_role("button", name="Trennen").click()
        addon.get_by_role("button", name="Wirklich trennen?").click()
        addon.get_by_role("button", name="Einrichten").wait_for()
        assert api("/api/untis")[1]["set_up"] is False
        assert not errors, errors


def test_untis_manual_fields_and_child(orbit, tmp_path, world):
    orbit.fake({"untis": {**orbit.fake()["untis"], "parent": True,
                          "children": [{"id": 501, "firstName": "Ali", "lastName": "Khan"}, {"id": 502, "firstName": "Sara", "lastName": "Khan"}]}})
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = pc_page(pw, api)
        page.evaluate("document.documentElement.dataset.mode='experte'")
        box = open_skills(page)
        addon = box.locator(".sk-addon")
        addon.get_by_role("button", name="Einrichten").click()
        addon.locator("#untisServer").fill("nessa.webuntis.com")
        addon.locator("#untisSchool").fill("gym-muster")
        addon.locator("#untisUser").fill("muneeb.khan")
        addon.locator("#untisKey").fill("JBSW Y3DP EHPK 3PXP")
        addon.get_by_role("button", name="Verbinden").click()
        addon.locator("#untisState").filter(has_text="Ali Khan").wait_for()
        addon.locator("#untisChild").select_option("502")
        addon.locator("#untisInfo").filter(has_text="Sara Khan").wait_for()
        assert api("/api/untis")[1]["child"] == 502
        assert not errors, errors


def test_skills_on_the_phone(orbit, tmp_path, world):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        install_zip(api, BRIEFE, top="briefe")
        page, origin, errors = paired_page(pw, api)
        box = open_skills(page)
        row = box.locator("#skList li", has_text="briefe")
        row.wait_for()
        assert row.locator("input[type=checkbox]").is_disabled()
        assert box.get_by_role("button", name="Von diesem PC übernehmen").is_hidden()
        assert row.get_by_role("button", name="Entfernen").count() == 0
        row.get_by_role("button", name="Öffnen").click()
        box.locator("#skDetail").get_by_text("Unterschreib mit Muneeb.").wait_for()
        assert box.locator("#skDetail #skScripts").is_disabled()
        box.get_by_text("Installieren und ändern geht am PC.").wait_for()
        assert box.locator(".sk-addon").get_by_role("button", name="Einrichten").count() == 0
        shoot(page, box, tmp_path / "skills-phone.png")
        assert not errors, errors
