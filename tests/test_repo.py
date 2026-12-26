"""Checks for the repository and what the setup is made of (these do not ship)."""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

VERSION = (REPO / "VERSION").read_text(encoding="utf-8").strip()


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8-sig")


def test_version_file_format():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)


def test_backend_reports_the_same_version():
    assert f'VERSION = "{VERSION}"' in read("payload/Anwendung/backend/main.py")


def test_desktop_app_has_the_same_version():
    import json
    assert json.loads(read("desktop/src-tauri/tauri.conf.json"))["version"] == VERSION
    assert f'\nversion = "{VERSION}"' in read("desktop/src-tauri/Cargo.toml")


def test_the_changes_name_the_same_version():
    assert re.search(r"^## (\S+)$", read("CHANGES.md"), re.M)[1] == VERSION


@pytest.mark.parametrize("path", sorted(REPO.rglob("*.ps1")), ids=lambda p: p.name)
def test_powershell_with_umlauts_has_bom(path):
    # Windows PowerShell 5.1 reads UTF-8 without a BOM as ANSI: umlauts break,
    # and a dash can even turn into a quote character.
    data = path.read_bytes()
    if any(b > 127 for b in data):
        assert data.startswith(b"\xef\xbb\xbf"), f"{path.name} needs UTF-8 with BOM"


def test_bundled_python_finds_its_libraries():
    sys.path.insert(0, str(REPO / "tools"))
    import prepare_runtime

    assert prepare_runtime.pth_text("3.12.10") == "python312.zip\n.\nLib\\site-packages\nimport site\n"
    assert prepare_runtime.embed_url("3.12.10").endswith("/3.12.10/python-3.12.10-embed-amd64.zip")


def test_update_notes_come_from_the_list_of_changes():
    import make_update_json

    text = make_update_json.notes(read("CHANGES.md"), VERSION)
    assert text.startswith("- ") and "##" not in text
    assert make_update_json.notes("# Changes\n\n## 1.0.1\n\n- a\n- b\n\n## 1.0.0\n\n- c\n", "1.0.1") == "- a\n- b"
    with pytest.raises(SystemExit):
        make_update_json.notes(read("CHANGES.md"), "99.0.0")
    entry = make_update_json.latest("0.6.1", "ORBIT_0.6.1_x64-setup.exe", "c2ln\n", "## 0.6.1\n\n- a\n")
    assert entry["platforms"]["windows-x86_64"] == {
        "signature": "c2ln", "url": "https://github.com/M7neeb/Orbit/releases/download/v0.6.1/ORBIT_0.6.1_x64-setup.exe"}


def test_app_looks_for_updates_where_releases_put_them():
    import json
    updater = json.loads(read("desktop/src-tauri/tauri.conf.json"))["plugins"]["updater"]
    assert updater["endpoints"] == ["https://github.com/M7neeb/Orbit/releases/latest/download/update.json"], "versions before 1.0 look for latest.json and must not find it"
    assert updater["pubkey"]
    release = read(".github/workflows/release.yml")
    assert "out/update.json" in release and "latest.json" not in release and "--config src-tauri/tauri.updater.conf.json" in release
    assert json.loads(read("desktop/src-tauri/tauri.updater.conf.json")) == {"bundle": {"createUpdaterArtifacts": True}}


def test_shipped_tests_run_without_pytest():
    """ORBIT checks its own changes on the PC with unittest; a shipped test that needs pytest would fail every time."""
    for path in sorted((REPO / "payload" / "Anwendung" / "tests").glob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(import pytest|from pytest)", text, re.M), path.name
        assert "fake_ollama" not in text, path.name


def test_opentelemetry_stays_below_the_release_that_breaks_fastapi():
    # opentelemetry-api 1.46.0 changed get_logger, and FastAPI's built-in telemetry then fails every request.
    text = (REPO / "payload" / "Anwendung" / "requirements.txt").read_text(encoding="utf-8")
    pins = [line.replace(" ", "") for line in text.splitlines() if line.startswith("opentelemetry-api")]
    assert pins and pins[0].endswith("<1.46")


def test_the_package_holds_nobodys_settings_or_data():
    """The setup writes all its files over an installed ORBIT."""
    files = subprocess.run(["git", "ls-files", "payload"], cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    assert len(files) > 50
    assert not [f for f in files if "/config/" in f or f.endswith((".db", ".log", ".json"))]


def test_built_files_match_the_checksums_in_the_page():
    """With other line endings the phone refuses them, and ORBIT does not open there while the PC is off."""
    front = REPO / "payload" / "Anwendung" / "frontend"
    marks = re.findall(r'"/static/(next/[^"?]+)\?v=(\w+)"', (front / "index.html").read_text(encoding="utf-8"))
    assert len(marks) >= 2
    for path, mark in marks:
        assert hashlib.sha256((front / path).read_bytes()).hexdigest().startswith(mark), path
        said = subprocess.run(["git", "check-attr", "text", f"payload/Anwendung/frontend/{path}"], cwd=REPO, capture_output=True, text=True).stdout
        assert said.strip().endswith("unset"), f"git may change the line endings of {path}"


GERMAN = re.compile(r"[äöüß]|\b(?:der|das|den|dem|eine|einen|kein|keine|nicht|und|oder|ist|sind|wird|wurde|werden|haben|bitte|ohne|nach|beim|vom|zum|noch|schon|auch|"
                    r"wieder|gibt|kann|kannst|Einstellungen|Datei|Dateien|Fehler|bestanden|fehlgeschlagen|gespeichert|gestartet|abgebrochen|Aufgaben?|Termine?|"
                    r"Heute|Uhr|Nutzer|Quellen|Betreff|Stundenplan|Raum|Raumwechsel|für|du|dein|ich)\b", re.I)
# Files that read German words a person may type or that older versions of ORBIT saved.
READS_GERMAN = {"payload/Anwendung/backend/planner.py", "payload/Anwendung/backend/brains.py", "payload/Anwendung/backend/memory.py", "app/src/lib/old.ts"}
GERMAN_LINES = ('_TITLES = {"herrn"', 'for a, b in (("ä", "ae")', '"Müller, Hans"', '"Ubung"', "_BY_NAME = re.compile", "SOURCES_TEXT", "SOURCE_LINE", "Datei: 'From a file'")


def test_everything_orbit_says_is_english():
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    shipped = [f for f in files if (REPO / f).is_file() and f not in READS_GERMAN and Path(f).suffix in {".py", ".ts", ".svelte", ".rs", ".ps1", ".bat", ".md", ".txt", ".html", ".yml"}
               and not re.search(r"(^|/)(tests|next|extensions)/|Originalvorlage|frontend/index\.html$", f)]
    assert len(shipped) > 100
    found = [f"{f}:{n}: {line.strip()[:120]}" for f in shipped for n, line in enumerate(read(f).splitlines(), 1)
             if GERMAN.search(line) and not any(allowed in line for allowed in GERMAN_LINES)]
    assert not found, "\n".join(found)


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows PowerShell")
def test_powershell_scripts_have_no_syntax_errors():
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "*.ps1"], cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    paths = [str(REPO / f) for f in files if (REPO / f).is_file()]
    assert len(paths) >= 3
    # As a program sees them: Windows PowerShell reads a file without a mark at its start in the old Windows alphabet.
    script = ("$bad = 0; foreach ($f in $args) { $e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$null, [ref]$e);"
              " foreach ($x in $e) { $bad = 1; Write-Output ($f + ':' + $x.Extent.StartLineNumber + ' ' + $x.Message) } }; exit $bad")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", "& {" + script + "} " + " ".join(f"'{p}'" for p in paths)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
