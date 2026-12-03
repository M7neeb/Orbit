"""Prüfungen für das Repository und das Installationspaket (laufen nicht beim Nutzer)."""
from __future__ import annotations

import re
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


def test_installer_writes_the_same_version():
    assert f"app_version = '{VERSION}'" in read("Install_ORBIT.ps1")


def test_update_script_matches_version():
    script = f"Update_ORBIT_auf_{VERSION}.ps1"
    assert (REPO / script).exists()
    assert script in read("UPDATE-ORBIT.bat")
    assert len(list(REPO.glob("Update_ORBIT_auf_*.ps1"))) == 1
    assert f"auf {VERSION}" in read(script)


def test_user_docs_name_the_same_version():
    assert (REPO / f"ERSTE_SCHRITTE_{VERSION}.txt").exists()
    assert len(list(REPO.glob("ERSTE_SCHRITTE_*.txt"))) == 1
    assert read("payload/README_ORBIT.txt").startswith(f"ORBIT {VERSION}")
    assert f"ORBIT_Selbstentwicklungs_Installer_{VERSION}" in read("README_INSTALLATION.txt")


def test_batch_files_call_scripts_that_exist():
    for bat in REPO.rglob("*.bat"):
        for name in re.findall(r"%~dp0([^\"\s]+\.(?:ps1|bat))", bat.read_text(encoding="utf-8", errors="replace")):
            assert (bat.parent / name.replace("\\", "/")).exists(), f"{bat.name} ruft fehlende Datei {name} auf"


@pytest.mark.parametrize("path", sorted(REPO.rglob("*.ps1")), ids=lambda p: p.name)
def test_powershell_with_umlauts_has_bom(path):
    # Windows PowerShell 5.1 liest UTF-8 ohne BOM als ANSI: Umlaute werden zerstört,
    # ein Gedankenstrich kann sogar wie ein Anführungszeichen wirken.
    data = path.read_bytes()
    if any(b > 127 for b in data):
        assert data.startswith(b"\xef\xbb\xbf"), f"{path.name} braucht UTF-8 mit BOM"


def test_release_zip_contents(tmp_path):
    zip_path = build_release.build(tmp_path)
    assert zip_path.name == f"ORBIT_{VERSION}.zip"
    top = f"ORBIT_Selbstentwicklungs_Installer_{VERSION}/"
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
        assert not any(r.startswith(("tests/", "tools/")) or "__pycache__" in r for r in rel)
        assert not any(part.startswith(".") for r in rel for part in r.split("/")[:-1]), "versteckter Ordner im Paket"
        update_script = read(f"Update_ORBIT_auf_{VERSION}.ps1")
        listed_files = re.findall(r"'([^'\s]+\.(?:py|bat|txt|html))'", update_script)
        assert len(listed_files) >= 10
        for listed in listed_files:
            assert "payload/" + listed.replace("\\", "/") in rel, f"Update braucht {listed}"
        for n in names:
            if n.endswith((".bat", ".ps1", ".txt")):
                data = zf.read(n)
                assert b"\n" not in data.replace(b"\r\n", b""), f"{n} hat keine Windows-Zeilenenden"
