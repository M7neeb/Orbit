import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Loading the server makes its folders and settings. They must not land in the program folder.
HOME = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
with mock.patch.dict(os.environ, {"ORBIT_DATA_ROOT": HOME.name, "ORBIT_CONFIG": str(Path(HOME.name, "settings.json"))}):
    from backend import main as orbit  # noqa: E402

brains = orbit.brains


class BrainsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(os.path.realpath(self.tmp.name))
        self.vault = self.root / "vault"
        (self.vault / ".obsidian").mkdir(parents=True)
        (self.root / "db" / "base").mkdir(parents=True)
        self.patch = mock.patch.object(brains.orbit, "DB_PATH", self.root / "db" / "base" / "orbit.db")
        self.patch.start()
        brains.LOOKED.clear()
        self.brain = {"id": 1, "name": "Mind", "kind": "vault", "path": str(self.vault), "offline": 1, "auto": 1}

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def note(self, name, text):
        path = self.vault / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def scan(self):
        brains.LOOKED.clear()
        brains.scan(self.brain)

    def titles(self, question, **more):
        return [h["title"] for h in brains.search(question, [1], **more)]

    def test_finds_the_right_note_and_nothing_for_small_talk(self):
        self.note("Garden.md", "# Beds\nTomatoes stand on the south side.\n# Water\nThe pump broke in May.")
        self.note("sub/Bike.md", "The bike needs a new chain. See [[Garden]] and [shop](Shop.md).")
        for n in range(30):
            self.note(f"Day {n}.md", "Today I was at school and ate bread.")
        self.scan()
        hits = brains.search("Where do my tomatoes stand?", [1])
        self.assertEqual((hits[0]["title"], hits[0]["heading"], hits[0]["line"]), ("Garden", "Beds", 1))
        self.assertEqual(brains.search("chain for the bike", [1])[0]["links"], ["Garden", "sub/Shop.md"])
        for nothing in ("Hello, how are you?", "What is the capital of France?", "", "\"' OR * NEAR("):
            self.assertEqual(self.titles(nothing), [], nothing)
        self.assertEqual(self.titles("tomatoes", ), ["Garden"])
        self.assertEqual(brains.search("tomatoes", [2]), [])

    def test_changed_new_and_deleted_notes(self):
        self.note("a.md", "The code word is walrus.")
        self.scan()
        self.note("a.md", "The code word is penguin now.")
        self.note("b.md", "A zebra lives here.")
        self.scan()
        self.assertEqual((self.titles("walrus"), self.titles("penguin"), self.titles("zebra")), ([], ["a"], ["b"]))
        (self.vault / "a.md").unlink()
        self.scan()
        self.assertEqual(self.titles("penguin"), [])
        self.vault.rename(self.root / "away")
        self.scan()
        self.assertEqual(self.titles("zebra"), ["b"], "an unplugged drive does not empty the brain")

    def test_a_note_that_is_locked_or_damaged(self):
        self.note("a.md", "The code word is walrus.")
        self.note("z.md", "A zebra lives here.")
        self.scan()
        self.note("a.md", "The code word is penguin now.")
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError):
            self.scan()
        self.assertEqual(self.titles("walrus"), ["a"], "what was known stays")
        self.scan()
        self.assertEqual(self.titles("penguin"), ["a"], "and it is read as soon as that works")
        (self.vault / "b.md").write_bytes(b"\xff\xfea")
        self.note("z.md", "A lion lives here now.")
        self.scan()
        self.assertEqual(self.titles("lion"), ["z"], "one damaged file does not stop the others")

    def test_links_with_a_path_start_at_the_note(self):
        self.note("B.md", "wrong one")
        self.note("Projects/B.md", "right one")
        self.note("Reference/C.md", "far")
        self.note("Projects/A.md", "[b](B.md) [c](../Reference/C.md) [[C]]")
        self.scan()
        con = brains.index()
        self.assertEqual(brains.linked(con, 1, "Projects/A.md"), ["C", "Projects/B.md", "Reference/C.md"])
        con.close()

    def test_the_end_of_an_endless_line_is_found(self):
        self.note("data.md", "word " * 5000 + "walrus")
        self.scan()
        self.assertEqual(self.titles("walrus"), ["data"])

    def test_a_part_that_goes_away_during_the_search(self):
        self.note("a.md", "The code word is walrus.")
        self.scan()
        con = brains.index()
        con.execute("DELETE FROM files")
        con.commit()
        con.close()
        self.assertEqual(self.titles("walrus"), [])

    def test_what_is_left_out(self):
        for name in (".obsidian/x.md", ".trash/old.md", "node_modules/pkg/readme.md", "picture.png", ".git/note.md"):
            self.note(name, "walrus")
        self.assertEqual([n for n, _ in brains.files_of(self.vault, "vault")], [])
        for name in ("main.py", ".env", ".env.local", "client_secret.json", "server.pem", "package-lock.json", "app.min.js", "passwords.txt"):
            self.note(name, "walrus")
        with mock.patch.object(brains, "git_files", return_value=None):
            self.assertEqual([n for n, _ in brains.files_of(self.vault, "repo")], ["main.py"])

    def test_orbits_own_files_are_never_part_of_a_brain(self):
        self.note("db/orbit/Chats.md", "walrus")
        self.note("settings.json", "walrus")
        self.note("mine.md", "walrus")
        own = [self.vault / "db", self.vault / "settings.json"]
        with mock.patch.object(orbit, "pc_desk", return_value=brains.desk.Desk([], own, {})), mock.patch.object(brains, "git_files", return_value=None):
            self.assertEqual([n for n, _ in brains.files_of(self.vault, "repo")], ["mine.md"])

    def test_a_repo_leaves_out_what_git_ignores(self):
        self.note(".gitignore", "private/\n")
        self.note("private/diary.md", "walrus")
        self.note("src/größe.py", "walrus = 1")
        subprocess.run(["git", "init", "-q", str(self.vault)], check=True)
        self.assertEqual([n for n, _ in brains.files_of(self.vault, "repo")], ["src/größe.py"])

    def test_a_link_out_of_the_folder_is_not_followed(self):
        (self.root / "secret.md").write_text("walrus", encoding="utf-8")
        try:
            os.symlink(self.root / "secret.md", self.vault / "way.md")
        except OSError:
            self.skipTest("links need a right this user does not have")
        self.assertEqual(list(brains.files_of(self.vault, "vault")), [])

    def test_notes_by_name_and_folders(self):
        self.note("Plans/Trip.md", "Rome")
        self.note("Old/Trip.md", "Paris")
        self.note("Alone.md", "one\ntwo")
        self.scan()
        found = [self.brain]
        self.assertIn("two", brains.read(found, "[[alone]]")[2])
        self.assertIn("Rome", brains.read(found, "plans\\trip.md")[2])
        self.assertIn("Rome", brains.read(found, "Mind/Plans/Trip")[2])
        for bad in ("Trip", "../secret.md", str(self.root / "secret.md")):
            with self.assertRaises(brains.NotThere, msg=bad):
                brains.read(found, bad)
        self.assertIn("Alone.md\nOld/\nPlans/", brains.listing(found, "Mind"))
        self.assertIn("Trip.md", brains.listing(found, "Mind/Plans"))
        self.assertIsNone(brains.listing(found, "Nothing"))

    def test_parts_do_not_cut_at_a_comment_in_code(self):
        text = "# One\na\n```\n# not a heading\n```\n## Two\nb"
        self.assertEqual([(h, n) for h, n, _ in brains.pieces(text, False)], [("One", 1), ("Two", 6)])
        self.assertTrue(all(len(p) <= brains.PART + 200 for _, _, p in brains.pieces("x" * 100 + "\n" + "y y\n" * 5000, True)))

    def test_room_is_kept(self):
        for n in range(8):
            self.note(f"w{n}.md", "walrus " + "word " * 200)
        self.scan()
        text, used = brains.as_notes(brains.search("walrus", [1]), [self.brain], 2500)
        self.assertLess(len(text), 2900)
        self.assertEqual(len(used), 2)
        self.assertEqual(used[0]["id"].split(":")[:2], ["notes", "b1"])

    @unittest.skipIf(brains.mem.np is None, "needs numpy")
    def test_by_meaning(self):
        self.note("Pets.md", "Miro is a cat.")
        self.note("Car.md", "It is red.")
        self.scan()
        con = brains.index()
        for title, vector in (("Pets", [1.0, 0.0]), ("Car", [0.0, 1.0])):
            key = con.execute("SELECT p.id FROM parts p JOIN files f ON f.path=p.path WHERE f.title=?", (title,)).fetchone()[0]
            con.execute("INSERT INTO vectors VALUES(?,1,?,?)", (key, brains.mem.np.asarray(vector, dtype="float16").tobytes(), brains.orbit.embed_model()))
        con.commit()
        con.close()
        self.assertEqual(self.titles("animals at home", vector=[0.9, 0.1]), ["Pets"])
        self.assertEqual(self.titles("animals at home", vector=[1.0, 0.0, 0.0]), [], "vectors of another model do not fit")

    def test_a_model_on_the_internet_never_gets_what_is_kept_offline(self):
        self.note("Pin.md", "The locker code is walrus.")
        self.scan()
        orbit.init_db()
        stream = orbit.chat_stream
        with orbit.db() as con:
            con.execute("INSERT INTO brains(id,name,kind,path,created_at) VALUES(1,'Mind','vault',?,'2026-01-01')", (str(self.vault),))
        orbit.save_message("c", "user", "What is the locker code?", "m")
        with orbit.db() as con:
            con.execute("UPDATE messages SET brains=NULL")
        said = orbit.save_message("c", "assistant", "It is walrus.", "m")
        with orbit.db() as con:
            con.execute("UPDATE messages SET brains='[1]' WHERE id=?", (said,))
        asked = orbit.save_message("c", "user", "Say the locker code again", "m")

        async def prompt(away, chat="c", number=asked, question="Say the locker code again"):
            run = stream.Run(chat, question, number, number + 1, "m", False)
            run.turn = orbit.tools.Turn("pc", chat, question)
            with mock.patch.object(brains, "online", return_value=away), mock.patch.object(orbit, "embed_one", mock.AsyncMock(return_value=None)):
                return json.dumps(await stream.prepare(run, "")), run

        here, run = asyncio.run(prompt(False))
        self.assertIn("The locker code is walrus", here)
        self.assertIn("It is walrus", here)
        self.assertEqual((run.turn.read_from, run.turn.notes, run.used[0]["title"]), ({1}, True, "Mind > Pin"))
        there, run = asyncio.run(prompt(True))
        self.assertNotIn("walrus", there)
        self.assertIn("must stay on this PC", there)
        with orbit.db() as con:
            con.execute("DELETE FROM brains")
        self.assertNotIn("walrus", asyncio.run(prompt(True))[0], "also after the brain was removed")
        with orbit.db() as con:
            con.execute("INSERT INTO brains(id,name,kind,path,offline,created_at) VALUES(1,'Mind','vault',?,0,'2026-01-01')", (str(self.vault),))
        self.assertIn("The locker code is walrus", asyncio.run(prompt(True))[0], "the user has allowed it")

    def test_the_first_look_from_two_devices_at_once(self):
        for n in range(25):
            folder = self.root / "db" / str(n)
            folder.mkdir()
            together, failed = threading.Barrier(6), []

            def look():
                together.wait()
                try:
                    brains.index().close()
                except sqlite3.Error as exc:
                    failed.append(str(exc))
            with mock.patch.object(brains.orbit, "DB_PATH", folder / "orbit.db"):
                devices = [threading.Thread(target=look) for _ in range(6)]
                for d in devices:
                    d.start()
                for d in devices:
                    d.join()
            self.assertEqual(failed, [])

    def test_a_deleted_index_is_made_again(self):
        self.note("a.md", "walrus")
        self.scan()
        (self.root / "db" / "base" / "Gehirne.db").unlink()
        self.scan()
        self.assertEqual(self.titles("walrus"), ["a"])

    def test_says_that_it_reads_while_the_folder_is_still_listed(self):
        self.note("a.md", "walrus")
        seen, listed = [], brains.files_of
        with mock.patch.object(brains, "files_of", side_effect=lambda *a: (seen.append(dict(brains.BUSY)), listed(*a))[1]):
            self.scan()
        self.assertEqual((seen, brains.BUSY), ([{1: {"done": 0, "total": 0}}], {}))
        with mock.patch.object(brains, "files_of", side_effect=OSError), self.assertRaises(OSError):
            self.scan()
        self.assertEqual(brains.BUSY, {}, "after an error nothing is being read")

    def test_index_is_not_the_database(self):
        self.note("a.md", "walrus")
        self.scan()
        self.assertFalse((self.root / "db" / "base" / "orbit.db").exists())
        con = sqlite3.connect(self.root / "db" / "base" / "Gehirne.db")
        self.assertEqual(con.execute("SELECT COUNT(*) FROM files").fetchone()[0], 1)
        con.close()


class DatabaseTest(unittest.TestCase):
    def test_two_that_write_at_once_wait_for_each_other(self):
        """A transaction that only read at first was refused when somebody else wrote meanwhile, and the message was lost."""
        with orbit.db() as con:
            con.execute("CREATE TABLE IF NOT EXISTS waiting (n INTEGER)")

        def other():
            with orbit.db() as con:
                con.execute("INSERT INTO waiting VALUES(1)")
        writer = threading.Thread(target=other)
        with orbit.db() as con:
            con.executemany("INSERT INTO waiting VALUES(?)", [])
            con.execute("SELECT COUNT(*) FROM waiting").fetchone()
            writer.start()
            writer.join(0.5)
            con.execute("INSERT INTO waiting VALUES(2)")
        writer.join(10)
        with orbit.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM waiting").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
