import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import desk  # noqa: E402


class DeskTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.tmp.name))
        self.box = self.root / "box"
        self.own = self.root / "box" / "orbit"
        self.own.mkdir(parents=True)
        self.store = self.root / "before"
        self.desk = desk.Desk([str(self.box)], [self.own], {})
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        self.con.execute("CREATE TABLE pc_log (id INTEGER PRIMARY KEY)")
        desk.init(self.con)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def write(self, name, raw):
        return desk.write(self.con, self.store, self.desk.path(name), raw, "main")

    def undo(self, number=None, chat="main"):
        return desk.undo(self.con, self.store, self.desk, number, chat)

    def test_only_allowed_places(self):
        self.assertEqual(self.desk.path("a.txt"), self.box / "a.txt")
        for path in (r"\\stranger\share\a.txt", "//stranger/share/a.txt", self.box / "a.txt:hidden", f"{self.box}\\.git.\\hooks\\x", f"{self.box}\\.git \\x", self.box / "WindowsPowerShell" / "profile.ps1", self.root / "other.txt", self.box / ".." / "x.txt", self.own / "orbit.db", self.box / ".git" / "hooks" / "x", self.box / "AppData" / "k"):
            with self.assertRaises(desk.DeskError, msg=str(path)):
                self.desk.path(str(path))
        self.assertFalse(self.desk.allows(str(self.root / "boxes")))
        with self.assertRaises(desk.DeskError):
            desk.Desk([], [], {}).path("a.txt")

    def test_a_link_out_of_the_folder_is_outside(self):
        (self.root / "secret").mkdir()
        try:
            os.symlink(self.root / "secret", self.box / "way", target_is_directory=True)
        except OSError:
            self.skipTest("links need a right this user does not have")
        with self.assertRaises(desk.DeskError):
            self.desk.path(str(self.box / "way" / "a.txt"))

    def test_folders_to_allow(self):
        self.assertEqual(self.desk.new_folder(f'"{self.box}"'), str(self.box))
        for bad in ("box", str(self.box / "none"), self.box.anchor, str(self.own), str(Path.home()), str(Path.home().parent), r"\\stranger\share"):
            with self.assertRaises(desk.DeskError, msg=bad):
                self.desk.new_folder(bad)

    def test_write_and_undo_back_to_nothing(self):
        first = self.write("sub/a.txt", b"one")
        second = self.write("sub/a.txt", b"two")
        with self.assertRaises(desk.DeskError):
            self.write("sub/a.txt", b"two")
        self.undo()
        self.assertEqual((self.box / "sub/a.txt").read_bytes(), b"one")
        with self.assertRaises(desk.DeskError):
            self.undo(second)
        self.undo(first)
        self.assertFalse((self.box / "sub/a.txt").exists())
        with self.assertRaises(desk.DeskError):
            self.undo()
        self.assertEqual([p.name for p in (self.box / "sub").iterdir()], [])

    def test_undo_leaves_later_work_alone(self):
        number = self.write("a.txt", b"one")
        (self.box / "a.txt").write_bytes(b"mine")
        with self.assertRaises(desk.DeskError):
            self.undo(number)
        self.assertEqual((self.box / "a.txt").read_bytes(), b"mine")

    def test_undo_of_a_move(self):
        (self.box / "a.txt").write_bytes(b"one")
        os.rename(self.box / "a.txt", self.box / "b.txt")
        number = desk.moved(self.con, str(self.box / "a.txt"), str(self.box / "b.txt"), "main")
        (self.box / "a.txt").write_bytes(b"new")
        with self.assertRaises(desk.DeskError):
            self.undo(number)
        (self.box / "a.txt").unlink()
        self.undo(number)
        self.assertEqual((self.box / "a.txt").read_bytes(), b"one")

    def test_old_changes_are_cleared(self):
        self.addCleanup(setattr, desk, "KEEP_CHANGES", desk.KEEP_CHANGES)
        desk.KEEP_CHANGES = 2
        for n in range(5):
            self.write("a.txt", str(n).encode())
        self.assertEqual(sorted(p.name for p in self.store.iterdir()), ["4", "5"])

    def test_a_stuck_old_copy_does_not_cost_the_new_change_its_way_back(self):
        self.addCleanup(setattr, desk, "KEEP_CHANGES", desk.KEEP_CHANGES)
        desk.KEEP_CHANGES = 1
        self.write("a.txt", b"one")
        self.write("a.txt", b"two")
        with mock.patch.object(Path, "unlink", side_effect=PermissionError):
            desk.tidy(self.con, self.store)
            self.con.execute("INSERT INTO pc_changes(at,conversation_id,kind,path) VALUES(0,'main','move','x')")
            desk.tidy(self.con, self.store)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM pc_changes").fetchone()[0], 2)

    def test_a_path_may_begin_with_the_name_of_the_allowed_folder(self):
        desk_ = self.desk
        (self.box / "list.txt").write_text("milk", encoding="utf-8")
        name = self.box.name
        self.assertEqual(desk_.path(f"{name}/list.txt"), desk_.path("list.txt"))
        self.assertEqual(desk_.path(f"{name.upper()}/new.txt"), desk_.path("new.txt"))
        self.assertEqual(desk_.path(name), desk_.path("."))
        (self.box / name).mkdir()
        self.assertEqual(desk_.path(f"{name}/new.txt"), desk_.path(".") / name / "new.txt")
        with self.assertRaises(desk.DeskError):
            desk_.path(f"{name}/../../out.txt")

    def test_damaged_text_and_endless_lines(self):
        for raw in (b"\xff\xfea", b"\xef\xbb\xbf\xff\xfe"):
            with self.assertRaises(desk.DeskError):
                desk.decode(raw)
        (self.box / "one.json").write_text("x" * 30_000, encoding="utf-8")
        self.assertIn("18,000 more characters", desk.read(self.box / "one.json"))

    def test_edit_keeps_line_ends_and_encoding(self):
        self.assertEqual(desk.edited(b"a\r\nb\r\nc", "a\nb", "x\ny"), b"x\r\ny\r\nc")
        self.assertEqual(desk.edited("größe".encode("cp1252"), "gr", "Gr"), "Größe".encode("cp1252"))
        self.assertEqual(desk.edited(b"\xef\xbb\xbfab", "a", ""), b"\xef\xbb\xbfb")
        for old in ("z", "a", ""):
            with self.assertRaises(desk.DeskError):
                desk.edited(b"a a", old, "b")

    def test_read_in_pages_and_folders(self):
        (self.box / "long.txt").write_text("\n".join(f"line {n} " + "x" * 90 for n in range(1, 301)), encoding="utf-8")
        page = desk.read(self.box / "long.txt")
        self.assertIn("line 1 ", page)
        at = int(page.rsplit("from_line ", 1)[1].rstrip(")"))
        self.assertIn(f"line {at} ", desk.read(self.box / "long.txt", at))
        self.assertIn("long.txt", desk.read(self.box))
        (self.box / "empty.txt").touch()
        self.assertTrue(desk.read(self.box / "empty.txt"))
        (self.box / "p.png").write_bytes(b"\x89PNG\0\0")
        with self.assertRaises(desk.DeskError):
            desk.read(self.box / "p.png")

    def test_search_in_names_and_texts(self):
        (self.box / "Plan.md").write_text("one\nThe garden needs water", encoding="utf-8")
        (self.box / "node_modules").mkdir()
        (self.box / "node_modules" / "garden.js").touch()
        (self.own / "garden.txt").touch()
        found = desk.search(self.desk, "GARDEN", None)
        self.assertIn("Plan.md, line 2", found)
        self.assertNotIn("garden.js", found)
        self.assertNotIn("garden.txt", found)


if __name__ == "__main__":
    unittest.main()
