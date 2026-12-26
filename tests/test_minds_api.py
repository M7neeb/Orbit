"""Several brains: what is in each, how it is drawn, and moving around in it."""
from __future__ import annotations

import json
import sqlite3
import time

from talk import say
from test_app_e2e import open_page, playwright, scene, size  # noqa: F401
from test_brains_api import connect, data, repo, vault  # noqa: F401
from test_app_pc_skills_e2e import phone_page
from test_memory_api import clean, server  # noqa: F401
from test_phone_api import PHONE, pair
from test_phone_api import ask as raw


def make(api, name):
    status, found = api("/api/minds", {"name": name})
    assert status == 200, found
    return found["minds"][-1]["id"]


def settled(api):
    """Adding a folder answers after 3 seconds. On a busy PC the files are still being read then."""
    end = time.monotonic() + 60
    while any(b["reading"] or not b["files"] for b in api("/api/brains")[1]["brains"]):
        assert time.monotonic() < end, "the folders were never read"
        time.sleep(0.2)


def database(data):  # noqa: F811
    return next(data.rglob("orbit.db"))


def picture(api):
    found = api("/api/brain")[1]
    return found, {b["id"]: b for b in found["bodies"]}


def test_folders_connected_before_become_a_brain_each(orbit, data, vault, repo):  # noqa: F811
    with server(orbit, data) as api:
        connect(api, vault, offline=False)
        connect(api, repo, auto=True)
    with sqlite3.connect(database(data)) as con:
        con.execute("DROP TABLE minds")
        con.execute("ALTER TABLE brains DROP COLUMN mind")
    for _ in range(2):
        with server(orbit, data) as api:
            found = api("/api/brains")[1]
            assert sorted((m["name"], m["auto"], m["offline"]) for m in found["minds"]) == [("Mind", True, False), ("game", True, True)]
            assert sorted(b["mind"] for b in found["brains"]) == sorted(m["id"] for m in found["minds"])


def test_a_brain_holds_repos_and_notes(orbit, data, vault, repo, tmp_path):  # noqa: F811
    (repo / "main.py").write_text("from player import jump\njump()\n", encoding="utf-8")
    other = tmp_path / "site"
    (other / ".git").mkdir(parents=True)
    for folder in (repo, other):
        (folder / "tests").mkdir()
        for n in range(4):
            (folder / "tests" / f"check_{n}.py").write_text(f"assert {n} >= 0\n", encoding="utf-8")
    with server(orbit, data) as api:
        work = make(api, "Work")
        assert picture(api)[1][f"m{work}"]["totals"]["notes"] == 0, "an empty brain is drawn too"
        for folder in (repo, other, vault):
            assert api("/api/brains", {"path": str(folder), "mind": work})[0] == 200
        settled(api)
        found, bodies = picture(api)
        assert list(bodies) == ["own", f"m{work}"] and bodies[f"m{work}"]["totals"]["notes"] == 12
        names = [g["name"] for g in found["groups"] if g["body"] == f"m{work}" and g["count"]]
        assert len(names) == len(set(names)), f"no two regions have the same name: {names}"
        titles = {n["id"]: n["title"] for n in found["nodes"]}
        linked = {frozenset((titles[a], titles[b])) for a, b in found["links"]}
        assert {frozenset(("main.py", "player.py")), frozenset(("Garden", "Tools"))} <= linked
        assert api("/api/brains", {"path": str(tmp_path), "mind": 999})[0] == 404
        ids = [b["id"] for b in api("/api/brains")[1]["brains"]]
        assert api(f"/api/minds/{work}", method="DELETE")[0] == 200
        left = api("/api/brains")[1]
        assert (left["brains"], left["minds"], len(ids)) == ([], [], 3)
        assert (vault / "Garden.md").exists() and (repo / "main.py").exists()


def test_a_chat_that_sees_a_brain_also_sees_what_comes_into_it(orbit, data, llama, vault, repo):  # noqa: F811
    with server(orbit, data) as api:
        llama.use(api)
        work = make(api, "Work")
        first = api("/api/brains", {"path": str(vault), "mind": work})[1]["brains"][0]["id"]
        say(orbit, api, "Hello")
        with sqlite3.connect(database(data)) as con:
            con.execute("UPDATE conversations SET sees=?", (json.dumps({"own": True, "brains": [first]}),))
        both = {b["id"] for b in api("/api/brains", {"path": str(repo), "mind": work})[1]["brains"]}
        with sqlite3.connect(database(data)) as con:
            assert set(json.loads(con.execute("SELECT sees FROM conversations").fetchone()[0])["brains"]) == both


def test_private_notes_stay_private_in_another_brain(orbit, data, vault, repo):  # noqa: F811
    with server(orbit, data) as api:
        private = connect(api, vault)
        public = connect(api, repo, offline=False)
        def offline():
            return {b["name"]: b["offline"] for b in api("/api/brains")[1]["brains"]}
        assert offline() == {"Mind": True, "game": False}
        api(f"/api/brains/{private['id']}", {"mind": public["mind"]}, "PUT")
        assert offline()["Mind"] is True
        api(f"/api/brains/{private['id']}", {"mind": private["mind"]}, "PUT")
        api(f"/api/brains/{public['id']}", {"mind": private["mind"]}, "PUT")
        assert offline() == {"Mind": True, "game": True}


def test_names_limits_and_the_phone(orbit, data, vault):  # noqa: F811
    with server(orbit, data) as api:
        assert api("/api/minds", {"name": "  "})[0] == 400
        one, two = make(api, "Work"), make(api, "work")
        assert [m["name"] for m in api("/api/brains")[1]["minds"]] == ["Work", "work 2"]
        for n in range(13):
            make(api, f"Brain {n}")
        assert api("/api/minds", {"name": "One more"})[0] == 400
        assert api("/api/brains", {"path": str(vault)})[0] == 400
        assert api(f"/api/minds/{one}", {"color": "purple"}, "PUT")[0] == 400
        assert api("/api/folders?path=nowhere")[0] == 404 and api(f"/api/folders?path={vault.parent}")[1]["folders"][-1]["kind"] == "vault"
        cookie = pair(api)
        def phone(path, body=None, method=None):
            return raw(api, path, body, host=PHONE, cookie=cookie, method=method)[0]
        assert phone(f"/api/minds/{two}", {"color": "pink", "shape": "galaxy"}, "PUT") == 200
        assert [phone(f"/api/minds/{two}", {"offline": False}, "PUT"), phone(f"/api/minds/{two}", {"edit": True}, "PUT")] == [403] * 2, "a lost phone opens nothing"
        assert raw(api, "/api/minds", {"name": "X"}, host=PHONE)[0] == 401 and raw(api, "/api/folders", host=PHONE)[0] == 401, "only a phone that is connected"
    with server(orbit, data) as api:
        body = picture(api)[1][f"m{two}"]
        assert (body["color"], body["shape"]) == ("pink", "galaxy")


def test_a_brain_is_made_from_the_phone(orbit, data, vault, repo):  # noqa: F811
    with server(orbit, data) as api:
        cookie = pair(api)
        def phone(path, body=None, method=None):
            return raw(api, path, body, host=PHONE, cookie=cookie, method=method)[:2]
        status, found = phone("/api/minds", {"name": "Phone"})
        made = found["minds"][-1]
        assert status == 200 and (made["name"], made["offline"], made["edit"]) == ("Phone", True, False)
        there = phone(f"/api/folders?path={vault.parent}")[1]
        place = next(f for f in there["folders"] if f["name"] == "Mind")
        assert phone("/api/brains", {"path": place["path"], "mind": made["id"]})[0] == 200
        # Where changing files is on, a folder from the phone is read only all the same.
        api(f"/api/minds/{made['id']}", {"edit": True}, "PUT")
        found = phone("/api/brains", {"path": str(repo), "mind": made["id"]})[1]
        assert {b["name"]: b["edit"] for b in found["brains"]} == {"Mind": True, "game": False}
        assert (found["minds"][0]["edit"], found["minds"][0]["partly"]) == (False, True)
        assert phone(f"/api/minds/{made['id']}", {"edit": False, "offline": True, "auto": False, "name": "Notes"}, "PUT")[0] == 200
        assert phone(f"/api/brains/{found['brains'][0]['id']}", method="DELETE")[0] == 200
        assert phone(f"/api/minds/{made['id']}", method="DELETE")[1]["minds"] == []
        assert (vault / "Garden.md").exists() and (repo / "player.py").exists()


def test_making_a_brain_and_moving_in_it(orbit, data, vault, repo, size):  # noqa: F811
    for n in range(30):
        (vault / f"Trip {n}.md").write_text(f"Day {n}. See [[Garden]].", encoding="utf-8")
    phone = size[0] < 700
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        api("/api/setup", {"finished": True})
        connect(api, vault)
        page, errors = open_page(pw, api.url, size, "/#/brain")
        page.wait_for_function("orbitScene.state().bodies === 2")
        brains = page.get_by_role("navigation", name="Brains")

        brains.get_by_role("button", name="New brain").click()
        page.get_by_label("Name of the new brain").fill("Work")
        page.get_by_role("button", name="Create").click()
        page.get_by_text("This brain is empty").wait_for()
        assert page.locator(".folders").count() == 1, "an empty brain starts with choosing a folder"
        api("/api/brains", {"path": str(repo), "mind": api("/api/brains")[1]["minds"][-1]["id"]})
        page.reload()
        page.wait_for_function("window.orbitScene?.state().bodies === 3")

        # Straight into a world, also an empty one, never ends inside of it.
        api("/api/minds", {"name": "Empty"})
        page.reload()
        page.wait_for_function("window.orbitScene?.state().bodies === 4")
        for name, shapes in (("Empty", ("planet", "ringed", "star", "hole")), ("Mind", ("ringed", "star", "hole", "planet"))):
            brains.get_by_role("button", name=name).click()
            page.wait_for_timeout(300)
            for kind in shapes:
                page.evaluate("s => { const d = orbitScene.data, open = orbitScene.state().open; orbitScene.setData({ ...d, bodies: d.bodies.map(b => b.id === open ? { ...b, shape: s } : b) }); }", kind)
                page.wait_for_function("orbitScene.state().morph === 1")
                page.evaluate("for (let i = 0; i < 40; i++) orbitScene.zoomAt(0.75, innerWidth / 2 + 40, innerHeight / 3)")
                page.wait_for_timeout(500)
                high = page.evaluate("orbitScene.above()")
                assert high > 0, (name, kind, high)
                page.evaluate("orbitScene.reset()")
        page.reload()
        page.wait_for_function("window.orbitScene?.state().bodies === 4")
        brains.get_by_role("button", name="Mind").click()
        page.wait_for_function("orbitScene.state().open !== null")
        shape = page.get_by_role("button", name="Shape: Galaxy")
        page.get_by_role("button", name="Shape: Planet").click()
        page.get_by_role("group", name="Shape").get_by_role("button", name="Galaxy").click()
        shape.wait_for()
        page.wait_for_function("orbitScene.state().shape === 'galaxy'")
        page.get_by_label("Search in Mind").fill("spade")
        page.get_by_role("status").get_by_text("1 note").wait_for()
        page.get_by_role("region", name="Brain Mind").get_by_role("button", name="Tools").click()
        page.get_by_text("The spade is in the shed").wait_for()
        page.get_by_text("Linked with 1").wait_for()
        page.get_by_role("region", name="Selected").get_by_role("button", name="Garden").click()
        page.get_by_role("heading", name="Garden").wait_for()
        page.get_by_text("Linked with 31").wait_for()
        page.get_by_role("button", name="Show all of it").click()
        page.get_by_role("button", name="Show all of it").wait_for(state="detached")
        page.wait_for_timeout(500)

        # What lies under the pointer comes closer and stays there, wherever in the picture it is.
        note = max((n["id"] for n in api("/api/brain")[1]["nodes"] if n["title"].startswith("Trip")), key=lambda i: page.evaluate("id => orbitScene.where(id)?.[1] ?? 0", i))
        x, y = page.evaluate("id => orbitScene.where(id)", note)
        page.mouse.move(x, y)
        for _ in range(5):
            page.mouse.wheel(0, -240)
            page.wait_for_timeout(40)
        page.wait_for_timeout(900)
        near = page.evaluate("id => orbitScene.where(id)", note)
        assert scene(page)["zoomed"] and abs(near[0] - x) < 90 and abs(near[1] - y) < 90, (x, y, near)
        # Everything that is lit can be tapped, also behind the middle of the brain.
        for back in page.evaluate("orbitScene.data.nodes.filter(n => n.title.startsWith('Trip')).map(n => n.id)")[:6]:
            page.evaluate("id => orbitScene.pick(id)", back)
            page.wait_for_timeout(700)
            page.mouse.click(*page.evaluate("id => orbitScene.where(id)", back))
            page.get_by_role("region", name="Selected").wait_for()
            page.get_by_role("button", name="Close").click()
            page.wait_for_timeout(100)
        page.get_by_role("button", name="Show all of it").wait_for(state="detached")
        page.wait_for_timeout(500)
        x, y = page.evaluate("id => orbitScene.where(id)", note)
        page.mouse.move(x, y)
        for _ in range(5):
            page.mouse.wheel(0, -240)
            page.wait_for_timeout(40)
        page.wait_for_timeout(900)
        near = page.evaluate("id => orbitScene.where(id)", note)
        page.mouse.down()
        page.mouse.move(x - 60, y - 80, steps=5)
        page.mouse.up()
        page.wait_for_timeout(900)
        moved = page.evaluate("id => orbitScene.where(id)", note)
        assert moved[0] < near[0] - 25 and moved[1] < near[1] - 35, (near, moved)
        page.get_by_role("button", name="Show all of it").click()

        brains.get_by_role("button", name="All").click()
        page.wait_for_function("orbitScene.state().open === null")
        page.reload()
        page.wait_for_function("window.orbitScene?.state().bodies === 4")
        brains.get_by_role("button", name="Mind").click()
        shape.wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert errors == [] and phone == (size[0] == 390)


def test_a_brain_is_made_with_a_finger(orbit, data, vault):  # noqa: F811
    with server(orbit, data) as api, playwright.sync_playwright() as pw:
        api("/api/setup", {"finished": True})
        page, errors = phone_page(pw, api)
        # The folder of a test lies in none of the usual places.
        page.route("**/api/folders?path=", lambda r: r.fulfill(json={"path": "", "up": None, "folders": [], "found": [{"name": "Mind", "path": str(vault), "kind": "vault"}]}))
        page.get_by_role("navigation", name="Brains").get_by_role("button", name="New brain").tap()
        page.get_by_label("Name of the new brain").fill("Travel")
        page.get_by_role("button", name="Create").tap()
        page.get_by_text("This brain is empty").wait_for()
        page.get_by_role("button", name="Add Mind").tap()
        page.get_by_text("Obsidian vault, 2 files").wait_for()
        edit, offline = page.get_by_role("switch", name="ORBIT may change files"), page.get_by_role("switch", name="Keep offline")
        assert edit.is_disabled() and offline.is_disabled() and offline.get_attribute("aria-checked") == "true"
        assert page.get_by_text("This is switched on at the PC").is_visible()
        page.get_by_role("switch", name="Use in new chats").tap()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth") and errors == []
        page.get_by_role("switch", name="Use in new chats", checked=False).wait_for()
        found = api("/api/brains")[1]
        assert [(m["name"], m["edit"], m["offline"], m["auto"]) for m in found["minds"]] == [("Travel", False, True, False)] and found["brains"][0]["path"] == str(vault)
