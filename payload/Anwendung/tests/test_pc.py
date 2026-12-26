"""PC actions: which ones ORBIT accepts, and which have to ask first."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import pc  # noqa: E402

WIN_ENV = {"SystemRoot": r"C:\Windows", "ProgramFiles": r"C:\Program Files", "ProgramFiles(x86)": r"C:\Program Files (x86)",
           "ProgramData": r"C:\ProgramData", "SystemDrive": "C:"}


def act(action, **args):
    return {"action": action, **args}


class Values(unittest.TestCase):
    def test_only_fitting_values_pass(self):
        for action, name, good, bad in (
                ("open_site", "url", ["https://example.com/a?b=1"], ["javascript:alert(1)", "file:///C:/x", "https://a b", 5]),
                ("open_app", "name", ["Paint"], ["a\nb", "", "x" * 400, None]),
                ("volume", "value", [0, 100], [-1, 150, True, "30"]),
                ("volume", "mode", ["set", "mute"], ["loud"]),
                ("power", "mode", ["sleep"], ["format"])):
            fits = pc.ACTIONS[action][name]
            for value in good:
                self.assertTrue(fits(value), (action, value))
            for value in bad:
                self.assertFalse(fits(value), (action, value))

    def test_there_is_no_action_that_runs_a_command(self):
        self.assertNotIn("run", pc.ACTIONS)


class Risk(unittest.TestCase):
    def test_orbit_area(self):
        self.assertEqual(pc.orbit_area(PureWindowsPath(r"E:\ORBIT"), "C:"), PureWindowsPath("E:\\"))
        self.assertEqual(pc.orbit_area(PureWindowsPath(r"C:\ORBIT"), "C:"), PureWindowsPath(r"C:\ORBIT"),
                         "ORBIT on the system drive: only its own folder")
        self.assertEqual(pc.orbit_area(PureWindowsPath(r"c:\ORBIT"), "C:"), PureWindowsPath(r"c:\ORBIT"))
        self.assertEqual(pc.orbit_area(PurePosixPath("/tmp/o"), ""), PurePosixPath("/tmp/o"))

    def test_system_folders_are_never_touched(self):
        for path in (r"C:\Windows\x.dll", r"c:\program files\y", r"C:\Program Files (x86)\z", r"C:\ProgramData\a", "D:\\", "C:\\"):
            self.assertTrue(pc.forbidden(PureWindowsPath(path), WIN_ENV), path)
        self.assertTrue(pc.forbidden(PureWindowsPath(r"C:\Users\..\Windows\x.dll"), WIN_ENV), "no way around it with ..")
        for path in (r"C:\Users\M\a.txt", r"C:\Windowsfan\a.txt", r"E:\ORBIT\x"):
            self.assertFalse(pc.forbidden(PureWindowsPath(path), WIN_ENV), path)

    def test_what_asks(self):
        area = PureWindowsPath("E:\\")
        self.assertFalse(pc.is_risky(act("delete_path", path=r"E:\Tmp\a.txt"), area))
        self.assertTrue(pc.is_risky(act("delete_path", path=r"C:\Users\M\a.txt"), area))
        self.assertTrue(pc.is_risky(act("move_path", path=r"E:\a.txt", to=r"C:\Users\M"), area), "moving out of the area asks")
        self.assertTrue(pc.is_risky(act("delete_path", path=r"a.txt"), area), "a path without a drive asks")
        for action in (act("power", mode="sleep"), act("close_app", name="x"), act("install", name="x")):
            self.assertTrue(pc.is_risky(action, area))
        for action in (act("open_app", name="x"), act("volume", mode="up"), act("screenshot"), act("cancel_power")):
            self.assertFalse(pc.is_risky(action, area))

    def test_split_path(self):
        self.assertEqual(pc.split_path(r"C:\Users\M\Referat.docx"), (r"C:\Users\M", "Referat.docx"))
        self.assertEqual(pc.split_path("/home/m/a b.txt"), ("/home/m", "a b.txt"))
        self.assertEqual(pc.split_path("D:\\Alt"), ("D:\\", "Alt"))

    def test_questions(self):
        self.assertEqual(pc.describe(act("power", mode="shutdown")), "Shut the PC down in 30 seconds?")
        self.assertEqual(pc.describe(act("power", mode="restart")), "Restart the PC in 30 seconds?")
        self.assertEqual(pc.describe(act("delete_path", path=r"C:\Users\M\a.txt")), "Put “C:\\Users\\M\\a.txt” in the recycle bin?")
        self.assertEqual(pc.describe(act("install", name="VLC")), "Install “VLC” with winget?")
        self.assertEqual(pc.describe(act("close_app", name="Chrome")), "Close “Chrome”? Anything not saved is lost.")


if __name__ == "__main__":
    unittest.main()
