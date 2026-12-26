"""Mail and Web: read, answer, check before sending, search, read pages, weather."""
from __future__ import annotations

import pytest
from mail_world import world  # noqa: F401
from test_calendar_api import dav  # noqa: F401
from test_mail_api import box, connect  # noqa: F401
from test_memory_api import server, wait
from test_app_e2e import nav, no_overflow, open_page, size  # noqa: F401
from test_web_api import ARTICLE, SECOND

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def pages(orbit, monkeypatch):
    port = orbit.ollama.rsplit(":", 1)[1]
    for name, path in (("ORBIT_SEARCH_API", ""), ("ORBIT_WEATHER_API", "/weather"), ("ORBIT_GEO_API", "/geo")):
        monkeypatch.setenv(name, orbit.ollama + path)
    monkeypatch.setenv("ORBIT_WEB_ALLOW_HOSTS", f"127.0.0.1:{port}")
    orbit.fake({"reset": True, "loaded": []})
    orbit.fake({"pages": {"mond": {"html": ARTICLE.replace('href="/live"', 'href="/pages/zwei"')}, "zwei": {"html": SECOND}},
                "search_results": [{"title": "Mond-Mission gestartet", "href": f"{orbit.ollama}/pages/mond", "body": "Die Rakete ist gestartet."}]})
    yield lambda name: f"{orbit.ollama}/pages/{name}"
    orbit.fake({"reset": True, "loaded": []})


def test_read_answer_and_send(orbit, tmp_path, world, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        connect(api, world)
        wait(lambda: len(api("/api/mail")[1]["mails"]) == 2)
        page, errors = open_page(pw, api.url, size)
        nav(page, "Mail")
        rows = page.locator(".list li button")
        rows.filter(has_text="Treffen").wait_for()
        assert rows.count() == 2 and page.locator(".unread").count() == 2
        page.get_by_label("Search mails").fill("Noten")
        rows.filter(has_text="Treffen").wait_for(state="detached")
        page.get_by_label("Search mails").fill("")
        rows.filter(has_text="Treffen").click()
        page.get_by_role("heading", name="Treffen").wait_for()
        assert page.locator(".paper .text a").inner_text() == "https://example.org/plan", "the full stop is not part of the link"
        assert page.locator(".paper .text").locator("script, img, iframe").count() == 0
        no_overflow(page)
        page.reload()
        page.get_by_role("heading", name="Treffen").wait_for()

        page.get_by_role("button", name="Reply").click()
        assert page.get_by_label("Subject").input_value() == "Re: Treffen" and "lisa@example.org" in page.get_by_label("To", exact=True).input_value()
        page.get_by_label("Text", exact=True).fill("Suits me.")
        page.reload()
        assert page.get_by_label("Text", exact=True).input_value() == "Suits me.", "a half-written mail survives a reload"
        page.get_by_role("button", name="Check and send").click()
        page.get_by_role("heading", name="Send this mail?").wait_for()
        assert world.box.sent == [], "nothing goes out before the tap"
        page.get_by_role("button", name="Change", exact=True).click()
        page.get_by_label("Text", exact=True).fill("Suits me well.")
        page.get_by_role("button", name="Check and send").click()
        world.box.down = True
        page.get_by_role("button", name="Send", exact=True).click()
        page.locator(".bad").wait_for()
        world.box.down = False
        page.get_by_role("button", name="Send", exact=True).click()
        page.get_by_role("heading", name="Send this mail?").wait_for(state="detached")
        wait(lambda: len(world.box.sent) == 1)
        raw = world.box.sent[0]["raw"]
        assert b"In-Reply-To: <treffen-1@example.org>" in raw and b"Suits me well." in raw
        assert page.evaluate("localStorage.getItem('orbit.mail.draft')") is None
        assert not errors, errors


def test_no_account_and_a_thrown_away_draft(orbit, tmp_path, world):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        nav(page, "Mail")
        page.get_by_text("No mail account yet.").wait_for()
        connect(api, world)
        page.reload()
        page.get_by_role("button", name="New mail", exact=True).click()
        page.get_by_label("To", exact=True).fill("not an address")
        page.get_by_label("Text", exact=True).fill("Hi")
        page.get_by_role("button", name="Check and send").click()
        page.locator(".bad").wait_for()
        nav(page, "Mail")
        page.get_by_role("button", name="Go on writing").click()
        assert page.get_by_label("Text", exact=True).input_value() == "Hi"
        page.get_by_role("button", name="Throw away this draft").click()
        page.get_by_role("button", name="Throw away", exact=True).click()
        page.get_by_role("button", name="New mail", exact=True).click()
        assert page.get_by_label("Text", exact=True).input_value() == ""
        assert world.box.sent == [] and not errors, errors


def test_search_read_and_follow_links(orbit, tmp_path, pages, size):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url, size)
        nav(page, "Web")
        page.get_by_text("Pages you open here").wait_for()
        page.get_by_label("Search or address").fill("Mond")
        page.get_by_label("Search or address").press("Enter")
        page.locator(".hits button", has_text="Mond-Mission gestartet").click()
        page.get_by_role("heading", name="Mond-Mission gestartet").wait_for()
        assert page.locator("article script").count() == 0 and "evil" not in page.locator("article").inner_text()
        no_overflow(page)
        page.get_by_role("link", name="Liveblog").click()
        page.get_by_role("heading", name="Zweiter Bericht zur Mission").wait_for()
        page.get_by_role("button", name="Back", exact=True).click()
        page.get_by_role("heading", name="Mond-Mission gestartet").wait_for()
        page.go_forward()
        page.get_by_role("heading", name="Zweiter Bericht zur Mission").wait_for()
        assert page.get_by_role("link", name="Original page").get_attribute("href") == pages("zwei")
        page.reload()
        page.get_by_role("heading", name="Zweiter Bericht zur Mission").wait_for()

        nav(page, "Web")
        page.locator(".hits button", has_text="Zweiter Bericht").wait_for()
        page.get_by_label("Search or address").fill(pages("fehlt"))
        page.get_by_label("Search or address").press("Enter")
        page.locator(".bad").wait_for()
        assert not [e for e in errors if "127.0.0.1" not in e], errors


@pytest.mark.parametrize("allowed", [True, False])
def test_weather(orbit, tmp_path, pages, allowed):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        place = {"permissions": ["geolocation"], "geolocation": {"latitude": 53.551086, "longitude": 9.993682}} if allowed else {}
        page, errors = open_page(pw, api.url, **place)
        if not allowed:
            page.evaluate("() => { navigator.geolocation.getCurrentPosition = (ok, fail) => fail({code: 1}); }")
        nav(page, "Web")
        page.get_by_role("button", name="Use my place").click()
        if allowed:
            page.locator(".now", has_text="°C").wait_for()
            assert page.locator(".days li").count() == 5
            assert orbit.fake()["weather_asks"][-1] == [53.55, 9.99], "only the rounded place leaves the browser"
        else:
            page.get_by_text("This device does not share its place.").wait_for()
            # Allowed in the browser after all: the same page goes on without a reload.
            page.evaluate("() => { navigator.geolocation.getCurrentPosition = (ok) => ok({coords: {latitude: 53.551086, longitude: 9.993682}}); }")
            page.get_by_role("button", name="Try again").click()
            page.locator(".now", has_text="°C").wait_for()
        assert not errors, errors


def start_reply(page, subject, text):
    page.locator(".list li button").filter(has_text=subject).click()
    page.get_by_role("button", name="Reply").click()
    page.get_by_label("Text", exact=True).fill(text)


@pytest.mark.parametrize("reload", [True, False])
def test_a_mail_goes_out_once_when_the_answer_gets_lost(orbit, tmp_path, world, reload):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        connect(api, world)
        wait(lambda: len(api("/api/mail")[1]["mails"]) == 2)
        page, errors = open_page(pw, api.url)
        nav(page, "Mail")
        start_reply(page, "Treffen", "Only once")
        page.get_by_role("button", name="Check and send").click()
        lost = [False]

        def lose(route):
            route.fetch()
            lost[0] = True
            route.abort()

        page.route("**/api/ask", lose)
        if reload:
            page.route("**/api/mail/draft/*", lambda r: r.abort())
        page.get_by_role("button", name="Send", exact=True).click()
        page.wait_for_timeout(200)
        wait(lambda: (page.wait_for_timeout(50), lost[0])[1])
        if reload:
            page.locator(".bad").wait_for()
            page.unroute("**/api/mail/draft/*")
            page.reload()
        page.get_by_text("Sent to Lisa").wait_for()
        page.get_by_role("heading", name="Treffen").wait_for()
        assert len(world.box.sent) == 1 and page.evaluate("localStorage.getItem('orbit.mail.draft')") is None
        assert not errors, errors


def test_an_unfinished_mail_is_not_replaced_without_asking(orbit, tmp_path, world):  # noqa: F811
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        connect(api, world)
        wait(lambda: len(api("/api/mail")[1]["mails"]) == 2)
        page, errors = open_page(pw, api.url)
        nav(page, "Mail")
        start_reply(page, "Treffen", "Half a tex")
        page.locator(".list li button").filter(has_not_text="Treffen").first.click()
        page.get_by_role("button", name="Reply to this mail").click()
        page.get_by_text("You have an unfinished mail to Lisa").wait_for()
        page.get_by_role("button", name="Keep").click()
        page.get_by_role("button", name="Go on writing").click()
        assert page.get_by_label("Text", exact=True).input_value() == "Half a tex"

        page.route("**/api/mail/draft", lambda r: (page.wait_for_timeout(600), r.continue_()))
        page.get_by_role("button", name="Check and send").click(no_wait_after=True)
        assert page.get_by_label("Text", exact=True).is_disabled(), "the text that is being checked cannot change"
        page.get_by_role("heading", name="Send this mail?").wait_for()
        page.get_by_role("button", name="Change", exact=True).click()
        page.get_by_role("button", name="Throw away this draft").click()
        page.get_by_role("button", name="Throw away", exact=True).click()
        page.get_by_role("heading", name="Treffen").wait_for()
        assert world.box.sent == [] and not errors, errors


def test_summarise_leaves_the_typed_text_and_the_history_alone(orbit, tmp_path, pages):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        nav(page, "Chat")
        box = page.locator("textarea")
        box.fill("First question")
        box.press("Enter")
        page.get_by_role("button", name="Edit").first.wait_for()
        wait(lambda: not api("/api/conversations")[1]["conversations"][0]["running"])
        chat_id = api("/api/conversations")[1]["conversations"][0]["id"]
        page.get_by_role("button", name="Edit").first.click()
        box.fill("First question, chang")
        nav(page, "Web")
        page.get_by_label("Search or address").fill(pages("mond"))
        page.get_by_label("Search or address").press("Enter")
        page.get_by_role("button", name="Summarise").click()
        wait(lambda: len([m for m in api(f"/api/history?limit=50&conversation_id={chat_id}")[1]["messages"] if m["role"] == "user"]) == 2)
        assert box.input_value() == "First question, chang"
        assert not errors, errors


def test_back_from_an_address_that_was_opened_directly(orbit, tmp_path, pages):
    with server(orbit, tmp_path) as api, playwright.sync_playwright() as pw:
        page, errors = open_page(pw, api.url)
        fresh = page.context.new_page()
        fresh.goto(f"{api.url}/#/web/u%3A{pages('mond').replace(':', '%3A').replace('/', '%2F')}")
        fresh.get_by_role("heading", name="Mond-Mission gestartet").wait_for()
        fresh.get_by_role("button", name="Back", exact=True).click()
        fresh.get_by_text("Read before").wait_for()
        assert not errors, errors
