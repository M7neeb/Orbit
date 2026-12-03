"""Builds the Python that ships inside the desktop app: python.org's embeddable package for Windows
plus ORBIT's libraries, in desktop/runtime/python.

Run it on Windows with the same Python minor version (3.12) so the wheels match.
"""
from __future__ import annotations

import io
import platform
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TARGET = REPO / "desktop" / "runtime" / "python"
REQUIREMENTS = REPO / "payload" / "Anwendung" / "requirements.txt"


def embed_url(version: str) -> str:
    return f"https://www.python.org/ftp/python/{version}/python-{version}-embed-amd64.zip"


def pth_text(version: str) -> str:
    major, minor = version.split(".")[:2]
    # The embeddable Python only searches what this file lists; "import site" turns on site-packages.
    return f"python{major}{minor}.zip\n.\nLib\\site-packages\nimport site\n"


def main() -> None:
    version = platform.python_version()
    if sys.platform != "win32":
        sys.exit("Run this on Windows: the packages must be the Windows builds.")
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)
    with urllib.request.urlopen(embed_url(version), timeout=120) as resp:
        zipfile.ZipFile(io.BytesIO(resp.read())).extractall(TARGET)
    for pth in TARGET.glob("python*._pth"):
        pth.write_text(pth_text(version), encoding="ascii")
    site_packages = TARGET / "Lib" / "site-packages"
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-compile", "--disable-pip-version-check",
                    "--target", str(site_packages), "-r", str(REQUIREMENTS)], check=True)
    for cache in TARGET.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    files = sum(1 for p in TARGET.rglob("*") if p.is_file())
    print(f"Python {version} for the desktop app ready: {files} files in {TARGET}")


if __name__ == "__main__":
    main()
