"""PC commands: what ORBIT understands, and which actions have to ask first."""
from __future__ import annotations

import json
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


class Parse(unittest.TestCase):
    def check(self, cases):
        for text, expected in cases.items():
            self.assertEqual(pc.parse(text), expected, text)

    def test_apps_and_sites(self):
        self.check({
            "Öffne Steam": act("open_app", name="Steam"),
            "Starte Discord": act("open_app", name="Discord"),
            "Mach Spotify auf": act("open_app", name="Spotify"),
            "öffne bitte Microsoft Word": act("open_app", name="Microsoft Word"),
            "Öffne YouTube": act("open_site", url="https://www.youtube.com"),
            "Geh auf wikipedia.org": act("open_site", url="https://wikipedia.org"),
            "Öffne https://example.com/a?b=1": act("open_site", url="https://example.com/a?b=1"),
        })

    def test_files(self):
        self.check({
            "Such die Datei Referat": act("find_files", query="Referat"),
            "Suche Datei Mathe Hausaufgabe": act("find_files", query="Mathe Hausaufgabe"),
            "Wo ist Referat.docx": act("find_files", query="Referat.docx"),
            "Wo ist Referat.docx?": act("find_files", query="Referat.docx"),
            r"Lösch die Datei C:\Users\M\Desktop\a.txt": act("delete_path", path=r"C:\Users\M\Desktop\a.txt"),
            r"Loesche den Ordner D:\Alt": act("delete_path", path=r"D:\Alt"),
            r"Verschieb die Datei C:\a\b.txt nach D:\c": act("move_path", path=r"C:\a\b.txt", to=r"D:\c"),
            r"Benenn die Datei C:\a\b.txt um in c.txt": act("rename_path", path=r"C:\a\b.txt", to="c.txt"),
        })

    def test_sound_and_music(self):
        self.check({
            "Lauter": act("volume", mode="up"), "leiser": act("volume", mode="down"), "Mach lauter": act("volume", mode="up"),
            "Ton aus": act("volume", mode="mute"), "Ton an": act("volume", mode="unmute"),
            "Lautstärke auf 30": act("volume", mode="set", value=30), "Lautstaerke auf 0 %": act("volume", mode="set", value=0),
            "Pause": act("media", key="playpause"), "Musik weiter": act("media", key="playpause"),
            "Nächstes Lied": act("media", key="next"), "Vorheriges Lied": act("media", key="prev"),
        })
        self.assertIsNone(pc.parse("Lautstärke auf 130"))

    def test_screenshot_power_and_more(self):
        self.check({
            "Mach einen Screenshot": act("screenshot"), "Screenshot": act("screenshot"), "Mach ein Bildschirmfoto": act("screenshot"),
            "Fahr den PC herunter": act("power", mode="shutdown"), "PC runterfahren": act("power", mode="shutdown"),
            "Starte den PC neu": act("power", mode="restart"), "Neustart": act("power", mode="restart"),
            "Ruhezustand": act("power", mode="sleep"), "Leg den PC schlafen": act("power", mode="sleep"),
            "Melde mich ab": act("power", mode="signout"),
            "Brich das Herunterfahren ab": act("cancel_power"), "Nicht herunterfahren": act("cancel_power"),
            "Schließ Chrome": act("close_app", name="Chrome"), "Schliesse Steam": act("close_app", name="Steam"),
            "Installier VLC": act("install", name="VLC"), "Installiere bitte GIMP": act("install", name="GIMP"),
        })

    def test_planner_and_chat_stay_out(self):
        for text in ("Lösch die Aufgabe Referat", "Loesche den Termin Zahnarzt", "Neue Aufgabe: Datei aufräumen",
                     "Erinner mich, Steam zu öffnen", "Was steht heute an?", "Verschieb den Arzt auf Montag",
                     "Notiz: Screenshot vom Fehler machen", "Wie geht es dir?", "Wo ist Berlin auf der Karte?"):
            self.assertIsNone(pc.parse(text), text)
            self.assertFalse(pc.needs_model(text), text)

    def test_loose_wording_goes_to_the_model(self):
        self.assertTrue(pc.needs_model("mach mal die Musik leiser, ist zu laut"))
        self.assertTrue(pc.needs_model("kannst du das Programm für Bilder aufmachen"))


class ModelAnswer(unittest.TestCase):
    def test_listed_actions_with_valid_arguments(self):
        self.assertEqual(pc.parse_model_answer('{"action": "volume", "mode": "down"}'), act("volume", mode="down"))
        self.assertEqual(pc.parse_model_answer('{"action": "open_app", "name": "Paint"}'), act("open_app", name="Paint"))
        self.assertEqual(pc.parse_model_answer('{"action": "screenshot"}'), act("screenshot"))
        self.assertIn("open_app", pc.model_prompt())

    def test_anything_else_is_refused(self):
        for bad in ('{"action": "run", "command": "del C:\\\\"}', '{"action": "volume", "mode": "set", "value": 150}',
                    '{"action": "open_site", "url": "javascript:alert(1)"}', '{"action": "open_site", "url": "file:///C:/x"}',
                    '{"action": "open_app", "name": "Steam", "extra": "x"}', '{"action": "open_app", "name": "a\\nb"}',
                    '{"action": "keine"}', "kein json", "[]", json.dumps({"action": "open_app", "name": "x" * 400})):
            self.assertIsNone(pc.parse_model_answer(bad), bad)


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
        self.assertEqual(pc.describe(act("power", mode="shutdown")), "PC in 30 Sekunden herunterfahren?")
        self.assertEqual(pc.describe(act("power", mode="restart")), "PC in 30 Sekunden neu starten?")
        self.assertEqual(pc.describe(act("delete_path", path=r"C:\Users\M\a.txt")), "„C:\\Users\\M\\a.txt“ in den Papierkorb legen?")
        self.assertEqual(pc.describe(act("install", name="VLC")), "„VLC“ mit winget installieren?")
        self.assertEqual(pc.describe(act("close_app", name="Chrome")), "„Chrome“ schließen? Was nicht gespeichert ist, geht verloren.")


if __name__ == "__main__":
    unittest.main()
