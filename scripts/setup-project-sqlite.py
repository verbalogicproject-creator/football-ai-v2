"""Install the pinned SQLite DLL into a project-local Windows research venv."""

import ctypes
import hashlib
import io
import os
from pathlib import Path
import platform
import subprocess
import sys
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / ".runtime/research-qa/Lib/site-packages"
VENV = ROOT / ".runtime/sqlite-qa"
URL = "https://www.sqlite.org/2026/sqlite-dll-win-x64-3540100.zip"
DIGEST = "c2d09c8babb9399277055c057c97a53f1ffd7c5f11d0c1f2118ffdfa39f2daa4"


def main():
    if (
        os.name != "nt"
        or platform.machine().upper() != "AMD64"
        or sys.version_info[:2] != (3, 14)
    ):
        raise SystemExit("Use the project's Windows x64 Python 3.14 interpreter.")
    if not QA.is_dir():
        raise SystemExit("Set up the Football-AI research-qa environment first.")
    with urlopen(URL, timeout=60) as response:
        package = response.read()
    if hashlib.sha3_256(package).hexdigest() != DIGEST:
        raise ValueError("SQLite download digest differs from the official release.")
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(VENV)], check=True
    )
    dll = VENV / "sqlite3.dll"
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        binary = archive.read("sqlite3.dll")
    if not dll.exists() or dll.read_bytes() != binary:
        dll.write_bytes(binary)
    bootstrap = VENV / "Lib/site-packages/00_project_sqlite.pth"
    bootstrap.write_text(
        f"import ctypes; ctypes.WinDLL({str(dll)!r})\nimport site; site.addsitedir({str(QA)!r})\n",
        encoding="utf8",
    )
    python = str(VENV / "Scripts/python.exe")
    subprocess.run(
        [
            python,
            "-c",
            "import sqlite3; assert sqlite3.sqlite_version == '3.54.1'; print(sqlite3.sqlite_version)",
        ],
        check=True,
    )
    subprocess.run(
        [sys.executable, "-m", "pip", "--python", python, "install", "numpy==2.5.5"],
        check=True,
    )


if __name__ == "__main__":
    main()
