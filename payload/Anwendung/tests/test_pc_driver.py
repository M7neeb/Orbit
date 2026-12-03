"""The part of PC control that talks to Windows, and its stand-in for tests."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import pc_driver  # noqa: E402

WINDOWS = sys.platform == "win32"


class FileSearch(unittest.TestCase):
    def test_finds_by_name_and_stops_at_the_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Schule" / "Mathe").mkdir(parents=True)
            (root / ".git").mkdir()
            (root / ".git" / "referat.docx").write_text("x")
            (root / "Schule" / "Referat Biologie.docx").write_text("x")
            (root / "Schule" / "Mathe" / "übung 1.pdf").write_text("x")
            for i in range(30):
                (root / f"notiz{i}.txt").write_text("x")
            hits = pc_driver.search_files("referat", [root])
            self.assertEqual([Path(h).name for h in hits], ["Referat Biologie.docx"], "hidden folders are skipped")
            self.assertEqual([Path(h).name for h in pc_driver.search_files("Ubung", [root])], ["übung 1.pdf"])
            self.assertEqual(len(pc_driver.search_files("notiz", [root])), 20)
            self.assertEqual(pc_driver.search_files("referat", [root / "fehlt"]), [], "a missing folder is fine")


class WingetTable(unittest.TestCase):
    def test_reads_names_and_ids(self):
        text = ("Name               Id                   Version  Quelle\n"
                "-----------------------------------------------------\n"
                "VLC media player   VideoLAN.VLC         3.0.21   winget\n"
                "VLC UWP            XPDM1ZW6815MQM       Unknown  msstore\n")
        self.assertEqual(pc_driver.winget_rows(text), [{"name": "VLC media player", "id": "VideoLAN.VLC"},
                                                       {"name": "VLC UWP", "id": "XPDM1ZW6815MQM"}])
        self.assertEqual(pc_driver.winget_rows("Es wurde kein Paket gefunden."), [])


class Fake(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name) / "pc.json"
        self.state.write_text(json.dumps({"apps": [{"name": "Steam", "id": "steam"}],
                                          "files": [r"C:\Users\M\Desktop\Referat.docx", r"C:\Users\M\Bilder\Urlaub.jpg"],
                                          "packages": [{"name": "VLC media player", "id": "VideoLAN.VLC"}]}), encoding="utf-8")
        os.environ["ORBIT_PC_FAKE"] = str(self.state)

    def tearDown(self):
        os.environ.pop("ORBIT_PC_FAKE", None)
        self.tmp.cleanup()

    def test_records_what_it_was_asked(self):
        driver = pc_driver.get_driver()
        self.assertEqual(driver.list_apps(), [{"name": "Steam", "id": "steam"}])
        driver.open_app("steam")
        driver.volume("set", 30)
        self.assertEqual(driver.find_files("referat", []), [r"C:\Users\M\Desktop\Referat.docx"])
        self.assertEqual(driver.find_package("vlc"), {"name": "VLC media player", "id": "VideoLAN.VLC"})
        self.assertIsNone(driver.find_package("gibtsnicht"))
        shot = driver.screenshot(Path(self.tmp.name) / "a.png")
        self.assertTrue(shot.read_bytes().startswith(b"\x89PNG"))
        calls = json.loads(self.state.read_text(encoding="utf-8"))["calls"]
        self.assertEqual(calls[:3], [["list_apps", []], ["open_app", ["steam"]], ["volume", ["set", 30]]])
        self.assertIn(["screenshot", [str(Path(self.tmp.name) / "a.png")]], calls)


class Elsewhere(unittest.TestCase):
    @unittest.skipIf(WINDOWS, "only off Windows")
    def test_says_it_needs_windows(self):
        os.environ.pop("ORBIT_PC_FAKE", None)
        with self.assertRaisesRegex(RuntimeError, "nur unter Windows"):
            pc_driver.get_driver().open_url("https://example.com")


@unittest.skipUnless(WINDOWS, "needs Windows")
class RealWindows(unittest.TestCase):
    def test_values_reach_powershell_as_data(self):
        tricky = "a'; Remove-Item x; \"b\" $(1+1)"
        self.assertEqual(pc_driver.run_ps("Write-Output $env:ORBIT_ARG", arg=tricky).strip(), tricky)

    def test_lists_start_menu_apps(self):
        apps = pc_driver.get_driver().list_apps()
        self.assertTrue(apps and all(a["name"] and a["id"] for a in apps))


if __name__ == "__main__":
    unittest.main()
