"""Skills: reading a skill folder, its rights, and what the owner is told before installing it."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import skills  # noqa: E402


def make(tmp_path: Path, front: str, body: str = "Tu X.", files: dict | None = None, name: str = "skill") -> Path:
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\n{front}\n---\n{body}", encoding="utf-8")
    for rel, text in (files or {}).items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            path.write_bytes(text)
        else:
            path.write_text(text, encoding="utf-8")
    return folder


PDF = "name: pdf\ndescription: Arbeitet mit PDF-Dateien."


def test_reads_a_claude_skill(tmp_path):
    folder = make(tmp_path, PDF, files={"scripts/fill.py": "print(1)", "references/forms.md": "# Formulare"})
    found = skills.read_skill(folder)
    assert found["name"] == "pdf"
    assert found["description"] == "Arbeitet mit PDF-Dateien."
    assert found["instructions"] == "Tu X."
    assert found["files"] == ["references/forms.md"]
    assert found["scripts"] == ["scripts/fill.py"]
    assert found["perms"] == {"hosts": [], "secrets": [], "scripts": False}


def test_folded_description_bom_crlf(tmp_path):
    folder = tmp_path / "s"
    folder.mkdir()
    text = "﻿---\r\nname: brief\r\ndescription: >\r\n  Zwei\r\n  Zeilen\r\n---\r\nSchreib Briefe.\r\n"
    (folder / "SKILL.md").write_bytes(text.encode("utf-8"))
    found = skills.read_skill(folder)
    assert found["description"] == "Zwei Zeilen"
    assert found["instructions"] == "Schreib Briefe."


def test_no_front_matter(tmp_path):
    folder = tmp_path / "s"
    folder.mkdir()
    (folder / "SKILL.md").write_text("Nur Text", encoding="utf-8")
    with pytest.raises(skills.SkillError, match="keine Kopfzeilen"):
        skills.read_skill(folder)


def test_unclosed_front_matter(tmp_path):
    folder = tmp_path / "s"
    folder.mkdir()
    (folder / "SKILL.md").write_text("---\nname: a\ndescription: b\nText", encoding="utf-8")
    with pytest.raises(skills.SkillError, match="keine Kopfzeilen"):
        skills.read_skill(folder)


def test_missing_description(tmp_path):
    with pytest.raises(skills.SkillError, match="Beschreibung fehlt"):
        skills.read_skill(make(tmp_path, "name: a"))


@pytest.mark.parametrize("front", ["name: PDF Tool\ndescription: x", "name: 12\ndescription: x", "name: [a]\ndescription: x", "description: x"])
def test_bad_name(tmp_path, front):
    with pytest.raises(skills.SkillError, match="Name"):
        skills.read_skill(make(tmp_path, front))


def test_broken_yaml(tmp_path):
    with pytest.raises(skills.SkillError, match="Kopfzeilen"):
        skills.read_skill(make(tmp_path, "name: a\ndescription: [x"))


def test_skill_md_too_big(tmp_path):
    with pytest.raises(skills.SkillError, match="zu groß"):
        skills.read_skill(make(tmp_path, PDF, body="x" * skills.MAX_SKILL_MD))


def test_too_many_files(tmp_path):
    files = {f"assets/{n}.txt": "x" for n in range(skills.MAX_FILES)}
    with pytest.raises(skills.SkillError, match="zu viele Dateien"):
        skills.read_skill(make(tmp_path, PDF, files=files))


def test_folder_too_big(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "MAX_FOLDER", 1000)
    with pytest.raises(skills.SkillError, match="zu groß"):
        skills.read_skill(make(tmp_path, PDF, files={"assets/big.bin": b"x" * 2000}))


def test_symlink_refused(tmp_path):
    folder = make(tmp_path, PDF)
    try:
        (folder / "link").symlink_to(tmp_path)
    except OSError:
        pytest.skip("no symlinks here")
    with pytest.raises(skills.SkillError, match="Verknüpfungen"):
        skills.read_skill(folder)


def test_orbit_permissions(tmp_path):
    front = (PDF + "\nmetadata:\n  orbit-hosts: \"api.example.org, Example.org\"\n"
             "  orbit-secrets: \"api_key@api.example.org:X-Api-Key, other@else.org:X-Key, bad@example.org:Bad Header\"\n"
             "  orbit-scripts: \"yes\"")
    perms = skills.read_skill(make(tmp_path, front))["perms"]
    assert perms == {"hosts": ["api.example.org", "example.org"],
                     "secrets": [{"name": "api_key", "host": "api.example.org", "header": "X-Api-Key"}], "scripts": True}


def test_secret_host_with_port():
    perms = skills.parse_perms({"orbit-hosts": "127.0.0.1:8123", "orbit-secrets": "api_key@127.0.0.1:8123:X-Api-Key"})
    assert perms["secrets"] == [{"name": "api_key", "host": "127.0.0.1:8123", "header": "X-Api-Key"}]


def test_odd_metadata_is_ignored():
    assert skills.parse_perms(None) == {"hosts": [], "secrets": [], "scripts": False}
    assert skills.parse_perms({"orbit-hosts": ["a.org"], "orbit-scripts": "nein"}) == {"hosts": [], "secrets": [], "scripts": False}
    assert skills.parse_perms("text") == {"hosts": [], "secrets": [], "scripts": False}


def test_merge_and_grew():
    none = {"hosts": [], "secrets": [], "scripts": False}
    host = {"hosts": ["a.org"], "secrets": [], "scripts": False}
    script = {"hosts": [], "secrets": [], "scripts": True}
    assert skills.grew(none, host) and skills.grew(none, script)
    assert not skills.grew(host, host) and not skills.grew(host, none)
    assert skills.merge_perms(host, script) == {"hosts": ["a.org"], "secrets": [], "scripts": True}
    secret = {"hosts": ["a.org"], "secrets": [{"name": "k", "host": "a.org", "header": "X"}], "scripts": False}
    assert skills.grew(host, secret)


def test_consent_lines():
    perms = {"hosts": ["a.org"], "secrets": [{"name": "api_key", "host": "a.org", "header": "X"}], "scripts": True}
    assert skills.consent_lines(perms) == [
        "Darf diese Websites abrufen: a.org",
        "Nutzt diese geheimen Schlüssel: api_key (nur für a.org)",
        "Darf Skripte auf diesem PC ausführen. ORBIT fragt jedes Mal vorher, am PC. "
        "Ein bestätigtes Skript kann alles, was ein Programm auf dem PC kann."]
    assert skills.consent_lines({"hosts": [], "secrets": [], "scripts": False}) == ["Nur Anleitung und eigene Dateien, keine Websites, keine Skripte."]


def test_safe_ref(tmp_path):
    folder = make(tmp_path, PDF, files={"references/forms.md": "Formulare", "scripts/fill.py": "x", "assets/logo.png": b"\x89PNG\x00\xff\xfe",
                                        "references/big.md": "x" * (skills.MAX_REF + 1)})
    assert skills.safe_ref(folder, "references/forms.md") == folder / "references" / "forms.md"
    for rel in ("../SKILL.md", "SKILL.md", "scripts/fill.py", "/etc/passwd", "references/missing.md", "references/big.md",
                "assets/logo.png", "references/../SKILL.md", "references\\..\\SKILL.md"):
        assert skills.safe_ref(folder, rel) is None, rel
