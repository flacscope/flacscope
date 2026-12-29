"""Build a standalone FLACScope executable for the current operating system."""

from __future__ import annotations

import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    system = platform.system()
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onefile",
        "--name",
        "FLACScope",
        "--paths",
        str(ROOT / "src"),
        "--collect-all",
        "soundfile",
    ]

    icon = ROOT / "assets" / ("icon.ico" if system == "Windows" else "icon.png")
    if icon.exists() and system in {"Windows", "Darwin"}:
        command.extend(["--icon", str(icon)])

    command.append(str(ROOT / "scripts" / "flacscope_entry.py"))
    print(" ".join(command))
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
