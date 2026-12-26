"""Checks for the repository and the install package (these do not ship to users)."""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import build_release  # noqa: E402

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


def test_installer_writes_the_same_version():
    assert f"app_version = '{VERSION}'" in read("Install_ORBIT.ps1")


def test_update_script_matches_version():
    script = f"Update_ORBIT_to_{VERSION}.ps1"
    assert (REPO / script).exists()
    assert script in read("UPDATE-ORBIT.bat")
    assert len(list(REPO.glob("Update_ORBIT_to_*.ps1"))) == 1
    assert f"to {VERSION}" in read(script)


def test_user_docs_name_the_same_version():
    assert read("payload/README_ORBIT.txt").startswith(f"ORBIT {VERSION}")
    assert f"ORBIT_{VERSION}" in read("README_INSTALLATION.txt")


def test_batch_files_call_scripts_that_exist():
    for bat in REPO.rglob("*.bat"):
        for name in re.findall(r"%~dp0([^\"\s]+\.(?:ps1|bat))", bat.read_text(encoding="utf-8", errors="replace")):
            assert (bat.parent / name.replace("\\", "/")).exists(), f"{bat.name} calls missing file {name}"


@pytest.mark.parametrize("path", sorted(REPO.rglob("*.ps1")), ids=lambda p: p.name)
def test_powershell_with_umlauts_has_bom(path):
    # Windows PowerShell 5.1 reads UTF-8 without a BOM as ANSI: umlauts break,
    # and a dash can even turn into a quote character.
    data = path.read_bytes()
    if any(b > 127 for b in data):
        assert data.startswith(b"\xef\xbb\xbf"), f"{path.name} needs UTF-8 with BOM"


def test_release_zip_contents(tmp_path):
    zip_path = build_release.build(tmp_path)
    assert zip_path.name == f"ORBIT_{VERSION}.zip"
    top = f"ORBIT_{VERSION}/"
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        assert all(n.startswith(top) for n in names)
        rel = {n[len(top):] for n in names}
        for needed in ("INSTALL-ORBIT.bat", "Install_ORBIT.ps1", "UPDATE-ORBIT.bat", "LICENSE",
                       "payload/Anwendung/backend/main.py", "payload/Anwendung/frontend/index.html",
                       "payload/Anwendung/requirements.txt", "payload/Start_ORBIT.bat"):
            assert needed in rel
        for unwanted in ("README.md", "VERSION", ".gitattributes", "ruff.toml", "requirements-dev.txt"):
            assert unwanted not in rel
        assert not any(r.startswith(("tests/", "tools/", "desktop/")) or "__pycache__" in r for r in rel)
        assert not any(part.startswith(".") for r in rel for part in r.split("/")[:-1]), "hidden folder in package"
        update_script = read(f"Update_ORBIT_to_{VERSION}.ps1")
        listed_files = re.findall(r"'([^'\s]+\.(?:py|bat|txt|html|md|js|webmanifest|png|woff2|css|bin))'", update_script)
        assert len(listed_files) >= 10
        listed_set = {"payload/" + f.replace("\\", "/") for f in listed_files}
        # Every backend module and shipped test must be updated, or an updated install fails to start.
        for needed in rel:
            code = needed.startswith(("payload/Anwendung/backend/", "payload/Anwendung/tests/")) and needed.endswith(".py") \
                and "/extensions/" not in needed
            # The original template never changes, so the installer's copy stays good.
            docs = needed.startswith(("payload/Anwendung/docs/", "payload/Anwendung/frontend/")) \
                and not needed.endswith("ORBIT_Originalvorlage.html")
            launcher = re.fullmatch(r"payload/[^/]+\.bat", needed)
            if code or docs or launcher:
                assert needed in listed_set, f"update script misses {needed}"
        for listed in listed_files:
            assert "payload/" + listed.replace("\\", "/") in rel, f"update needs {listed}"
        for n in names:
            if n.endswith((".bat", ".ps1", ".txt")):
                data = zf.read(n)
                assert b"\n" not in data.replace(b"\r\n", b""), f"{n} lacks Windows line endings"


def test_bundled_python_finds_its_libraries():
    sys.path.insert(0, str(REPO / "tools"))
    import prepare_runtime

    assert prepare_runtime.pth_text("3.12.10") == "python312.zip\n.\nLib\\site-packages\nimport site\n"
    assert prepare_runtime.embed_url("3.12.10").endswith("/3.12.10/python-3.12.10-embed-amd64.zip")


def test_update_notes_come_from_the_readme():
    import make_latest_json

    readme = read("payload/README_ORBIT.txt")
    text = make_latest_json.notes(readme, VERSION)
    assert text.startswith("- ") and "NEW IN" not in text
    assert make_latest_json.notes("NEW IN 0.6.1 (bug fix)\n- a\n- b\n\nNEW IN 0.6.0\n- c\n", "0.6.1") == "- a\n- b"
    with pytest.raises(SystemExit):
        make_latest_json.notes(readme, "99.0.0")
    entry = make_latest_json.latest("0.6.1", "ORBIT_0.6.1_x64-setup.exe", "c2ln\n", "NEW IN 0.6.1\n- a\n")
    assert entry["platforms"]["windows-x86_64"] == {
        "signature": "c2ln", "url": "https://github.com/M7neeb/Orbit/releases/download/v0.6.1/ORBIT_0.6.1_x64-setup.exe"}


def test_app_looks_for_updates_where_releases_put_them():
    import json
    updater = json.loads(read("desktop/src-tauri/tauri.conf.json"))["plugins"]["updater"]
    assert updater["endpoints"] == ["https://github.com/M7neeb/Orbit/releases/latest/download/latest.json"]
    assert updater["pubkey"]
    release = read(".github/workflows/release.yml")
    assert "latest.json" in release and "--config src-tauri/tauri.updater.conf.json" in release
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
    assert len(paths) >= 5
    # As a program sees them: Windows PowerShell reads a file without a mark at its start in the old Windows alphabet.
    script = ("$bad = 0; foreach ($f in $args) { $e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$null, [ref]$e);"
              " foreach ($x in $e) { $bad = 1; Write-Output ($f + ':' + $x.Extent.StartLineNumber + ' ' + $x.Message) } }; exit $bad")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", "& {" + script + "} " + " ".join(f"'{p}'" for p in paths)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
