"""The commands in the message box, on the PC and on a phone."""
from __future__ import annotations

from test_app_e2e import ask, clean, data, open_page, playwright, ready, size  # noqa: F401
from test_memory_api import server


def test_compact_from_the_box_and_after_a_reload(orbit, data, llama, size):  # noqa: F811
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        page, errors = open_page(pw, api.url, size, "/#/chat")
        box = page.get_by_label("Your message")
        box.fill("/compact")
        box.press("Enter")
        page.get_by_text("nothing new to sum up").wait_for()
        for text in ("My cat is Miro", "I live in Hagen"):
            ask(page, text)
            ready(page)
        assert page.get_by_text("nothing new to sum up").count() == 0
        llama.steer(pieces=["- Cat: Miro ", "- Lives in Hagen"], pause=0.4)
        box.fill("/")
        assert page.get_by_role("option").count() == 10
        page.get_by_role("option", name="/compact").click()
        page.get_by_text("Summing up").first.wait_for()
        line = page.get_by_text("ORBIT goes on from a summary")
        line.wait_for()
        assert page.get_by_text("My cat is Miro").first.is_visible() and box.input_value() == ""
        page.reload()
        line.click()
        page.get_by_text("Lives in Hagen").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors


def test_the_menu_by_keyboard_and_the_small_commands(orbit, data, llama):  # noqa: F811
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        llama.use(api)
        page, errors = open_page(pw, api.url, path="/#/chat")
        box = page.get_by_label("Your message")
        box.fill("/context")
        box.press("Enter")
        page.get_by_text("Ask something first").wait_for()
        ask(page, "Hello there")
        ready(page)
        box.fill("/context")
        box.press("Enter")
        page.get_by_text("The last answer took").wait_for()
        box.fill("/")
        box.press("ArrowUp")
        assert page.get_by_role("option", selected=True).inner_text().startswith("/rename")
        box.press("Escape")
        assert page.get_by_role("option").count() == 0 and box.input_value() == "/"
        box.fill("/ren")
        box.press("Tab")
        assert box.input_value() == "/rename "
        box.type("Holiday")
        box.press("Enter")
        page.get_by_role("heading", name="Holiday").wait_for()
        box.fill("/think")
        box.press("Enter")
        assert page.get_by_role("button", name="Think").get_attribute("aria-pressed") == "true"
        box.fill("/new")
        box.press("Enter")
        page.get_by_role("heading", name="New chat").wait_for()
        # A path is a message, not a command.
        ask(page, "/etc/hosts what is it?")
        ready(page)
        assert "/etc/hosts" in llama.asked()[-1]["messages"][-1]["content"]
        box.fill("/model")
        box.press("Enter")
        page.get_by_role("group", name="Model of this chat").get_by_role("button", name="Context and more").click()
        page.wait_for_url("**/settings/model")
        assert not errors, errors
