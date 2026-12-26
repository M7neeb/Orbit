"""Long-term memory: fact parsing, similarity and backups."""
from __future__ import annotations

import contextlib
import datetime
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import memory  # noqa: E402


class Facts(unittest.TestCase):
    def test_facts_from_the_model(self):
        self.assertEqual(memory.parse_facts('{"facts": ["Der Nutzer heißt Muneeb.", "Der Nutzer heißt Muneeb.", 3, ""]}'),
                         ["Der Nutzer heißt Muneeb."])
        self.assertEqual(memory.parse_facts("kein json"), [])
        self.assertEqual(memory.parse_facts('{"facts": "x"}'), [])
        self.assertEqual(len(memory.parse_facts('{"facts": ' + str([f"Fakt {i}" for i in range(9)]).replace("'", '"') + "}")), 5)


class Similarity(unittest.TestCase):
    def test_vectors_round_trip_and_compare(self):
        a, b, c = [1.0, 0.0, 0.0], [0.9, 0.1, 0.0], [0.0, 1.0, 0.0]
        scores = memory.similarities(a, [memory.pack(b), memory.pack(c), memory.pack([0.0, 0.0, 0.0])])
        self.assertGreater(scores[0], 0.99)
        self.assertAlmostEqual(scores[1], 0.0, places=5)
        self.assertEqual(scores[2], 0.0)

    def test_without_numpy_gives_the_same_answer(self):
        query, blobs = [0.3, 0.5, 0.1], [memory.pack([0.2, 0.4, 0.9]), memory.pack([1.0, 0.0, 0.0])]
        fast = memory.similarities(query, blobs)
        saved, memory.np = memory.np, None
        try:
            slow = memory.similarities(query, blobs)
        finally:
            memory.np = saved
        for x, y in zip(fast, slow):
            self.assertAlmostEqual(x, y, places=5)

    def test_word_match(self):
        self.assertEqual(memory.word_score("Klausur Mathe", "Der Nutzer schreibt drei Klausuren in Mathe."), 1.0)
        self.assertEqual(memory.word_score("Kaffee", "Der Nutzer mag Tee."), 0.0)
        self.assertEqual(memory.word_score("der die das", "egal"), 0.0)


class BeforeAnUpdate(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.db, self.settings, self.copies = self.dir / "orbit.db", self.dir / "settings.json", self.dir / "copies"

    def use(self, version, text=None):
        with contextlib.closing(sqlite3.connect(self.db)) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS notes(text TEXT)")
            if text:
                con.execute("INSERT INTO notes VALUES(?)", (text,))
            if version:
                memory.note_version(con, version)

    def copy(self, version, day=1):
        return memory.copy_before_update(self.db, self.settings, self.copies, version, datetime.datetime(2027, 1, day, 9, 30))

    def test_another_version_gets_a_copy_and_the_same_one_does_not(self):
        self.assertIsNone(self.copy("1.0.0"), "nothing to copy on the very first start")
        self.use(None, "from long ago")
        self.settings.write_text('{"a": 1}', encoding="utf-8")
        first = self.copy("1.0.0")
        self.assertEqual(first.name, "2027-01-01_09-30-00 older")
        self.use("1.0.0", "written with 1.0.0")
        self.assertIsNone(self.copy("1.0.0", 2))
        second = self.copy("1.1.0", 3)
        self.assertEqual(second.name, "2027-01-03_09-30-00 1.0.0")
        for folder, texts in ((first, ["from long ago"]), (second, ["from long ago", "written with 1.0.0"])):
            with contextlib.closing(sqlite3.connect(folder / "orbit.db")) as con:
                self.assertEqual([r[0] for r in con.execute("SELECT text FROM notes")], texts)
            self.assertEqual((folder / "settings.json").read_text(encoding="utf-8"), '{"a": 1}')

    def test_three_copies_stay_and_nothing_else_is_touched(self):
        self.use("1.0.0", "x")
        mine = self.copies / "my own copy"
        mine.mkdir(parents=True)
        for day in range(1, 6):
            self.copy("2.0.0", day)
        self.assertEqual([p.name[:10] for p in memory.update_copies(self.copies)], ["2027-01-05", "2027-01-04", "2027-01-03"])
        self.assertTrue(mine.is_dir())

    def test_a_scanner_holding_the_fresh_file_only_delays_the_copy(self):
        self.use("1.0.0", "x")
        real, held = Path.replace, []

        def scanned(path, target):
            if len(held) < 3:
                held.append(path)
                raise PermissionError(5, "Access is denied")
            return real(path, target)
        with mock.patch.object(Path, "replace", scanned), mock.patch.object(memory.time, "sleep"):
            made = self.copy("2.0.0")
        self.assertEqual([p.name for p in made.iterdir()], ["orbit.db"])
        self.assertEqual(memory.update_copies(self.copies), [made])

    def test_a_copy_that_fails_leaves_no_half_one(self):
        self.use("1.0.0", "x")
        with mock.patch.object(memory, "_copy_database", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.copy("2.0.0")
        self.assertEqual(list(self.copies.iterdir()), [])


class Backups(unittest.TestCase):
    def test_backup_copies_the_database_and_keeps_two_weeks(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "orbit.db"
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE t (x TEXT)")
            con.execute("INSERT INTO t VALUES ('hallo')")
            con.commit()
            folder = Path(tmp) / "Sicherung"
            start = datetime.date(2026, 12, 1)
            for day in range(20):
                memory.backup(db, folder, start + datetime.timedelta(days=day))
            con.close()
            names = [b["name"] for b in memory.backups(folder)]
            self.assertEqual(len(names), memory.KEEP_BACKUPS)
            self.assertEqual(names[0], "ORBIT_Sicherung_2026-12-20.db")
            self.assertEqual(names[-1], "ORBIT_Sicherung_2026-12-07.db")
            copy = sqlite3.connect(folder / names[0])
            self.assertEqual(copy.execute("SELECT x FROM t").fetchone()[0], "hallo")
            copy.close()
            self.assertFalse(list(folder.glob("*.teil")))

    def test_same_day_backup_is_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "orbit.db"
            sqlite3.connect(db).close()
            folder = Path(tmp) / "S"
            memory.backup(db, folder, datetime.date(2026, 12, 3))
            memory.backup(db, folder, datetime.date(2026, 12, 3))
            self.assertEqual(len(memory.backups(folder)), 1)


class Schema(unittest.TestCase):
    def test_init_adds_tables_and_column_once(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, content TEXT)")
        memory.init(con)
        memory.init(con)
        self.assertIn("forgotten", {r[1] for r in con.execute("PRAGMA table_info(messages)")})
        self.assertTrue(con.execute("SELECT name FROM sqlite_master WHERE name='memories'").fetchone())


if __name__ == "__main__":
    unittest.main()
