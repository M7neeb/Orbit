"""Long-term memory: commands, fact parsing, similarity and backups."""
from __future__ import annotations

import datetime
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import memory  # noqa: E402


class Commands(unittest.TestCase):
    def test_remember(self):
        self.assertEqual(memory.remember_command("Merk dir, dass meine Mathe-Klausur am 12.12. ist."), "meine Mathe-Klausur am 12.12. ist")
        self.assertEqual(memory.remember_command("orbit, merke dir bitte: Ich trinke keinen Kaffee"), "Ich trinke keinen Kaffee")
        self.assertIsNone(memory.remember_command("Kannst du dir das merken?"))
        self.assertIsNone(memory.remember_command("merk dir"))

    def test_forget(self):
        self.assertEqual(memory.forget_command("Vergiss, dass ich Kaffee mag!"), "ich Kaffee mag")
        self.assertEqual(memory.forget_command("vergiss bitte alles über Lisa"), "Lisa")
        self.assertIsNone(memory.forget_command("Ich vergesse immer meine Schlüssel"))

    def test_facts_from_the_model(self):
        self.assertEqual(memory.parse_facts('{"fakten": ["Der Nutzer heißt Muneeb.", "Der Nutzer heißt Muneeb.", 3, ""]}'),
                         ["Der Nutzer heißt Muneeb."])
        self.assertEqual(memory.parse_facts("kein json"), [])
        self.assertEqual(memory.parse_facts('{"fakten": "x"}'), [])
        self.assertEqual(len(memory.parse_facts('{"fakten": ' + str([f"Fakt {i}" for i in range(9)]).replace("'", '"') + "}")), 5)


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
