#!/usr/bin/env python3
"""Launch the game with the Ren'Py SDK.

Resolution order for the Ren'Py executable:

1. ``--renpy``
2. ``RENPY_SDK`` (a directory or the executable)
3. ``renpy`` / ``renpy.exe`` on ``PATH``
4. a sibling ``../renpy-8.6.2-sdk/renpy.exe``

Examples:
    python run_game.py
    python run_game.py --lint
    python run_game.py --renpy D:/tools/renpy-sdk/renpy.exe
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def find_renpy(explicit: Path | None) -> Path:
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit)

    env = os.environ.get("RENPY_SDK")
    if env:
        path = Path(env)
        candidates.append(path / "renpy.exe" if path.is_dir() else path)

    for name in ("renpy", "renpy.exe"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))

    candidates.append(ROOT.parent / "renpy-8.6.2-sdk" / "renpy.exe")

    for path in candidates:
        if path.is_file():
            return path
    raise SystemExit(
        "Ren'Py was not found. Add the SDK directory to PATH, set RENPY_SDK, "
        "or run: python run_game.py --renpy <path to renpy.exe>"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--renpy", type=Path, help="Ren'Py executable")
    parser.add_argument("--base", type=Path, default=ROOT, help="project base directory (contains game/)")
    parser.add_argument("--lint", action="store_true", help="run lint instead of launching")
    args, extra = parser.parse_known_args()

    exe = find_renpy(args.renpy)
    cmd = [str(exe), str(args.base.resolve())]
    if args.lint:
        cmd.append("lint")
    cmd += extra
    print("+", " ".join(cmd))
    result = subprocess.run(
        cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    if result.stdout:
        print(result.stdout, end="")
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
