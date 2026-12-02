#!/usr/bin/env python3
"""Launch the game with the Ren'Py SDK.

Resolution order for the Ren'Py executable:

1. ``--renpy``
2. ``RENPY_SDK`` (a directory or the executable)
3. ``renpy`` / ``renpy.exe`` on ``PATH``
4. a sibling ``../renpy-8.6.2-sdk/renpy.exe``

Examples:
    python start.py
    python start.py --screen 0
    python start.py --screen 1
    python start.py --lint
    python start.py --renpy D:/tools/renpy-sdk/renpy.exe
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _monitor_work_areas() -> list[tuple[int, int, int, int]]:
    """Return monitor work areas, primary first, then left-to-right (Windows)."""
    if os.name != "nt":
        return []

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    monitors: list[tuple[int, int, int, int, bool]] = []
    MonitorEnumProc = ctypes.WINFUNCTYPE(
        ctypes.c_int,
        wintypes.HANDLE,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    def callback(hmonitor, hdc, rect, data):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            r = info.rcWork
            monitors.append(
                (r.left, r.top, r.right, r.bottom, bool(info.dwFlags & 1))
            )
        return 1

    user32.EnumDisplayMonitors(0, 0, MonitorEnumProc(callback), 0)

    primary = [m for m in monitors if m[4]]
    others = sorted((m for m in monitors if not m[4]), key=lambda m: (m[0], m[1]))
    ordered = (primary[:1] + others) or sorted(monitors, key=lambda m: (m[0], m[1]))
    return [(left, top, right, bottom) for left, top, right, bottom, _ in ordered]


def _move_window(pid: int, screen: int = 1) -> None:
    """Move the Ren'Py window to the centre of the requested monitor."""
    areas = _monitor_work_areas()
    if not areas:
        return
    index = screen if 0 <= screen < len(areas) else 0
    left, top, right, bottom = areas[index]

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32

    EnumWindowsProc = ctypes.WINFUNCTYPE(
        ctypes.c_int, wintypes.HWND, wintypes.LPARAM
    )

    def find_window() -> int | None:
        found: list[int] = []

        def callback(hwnd, data):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if (
                owner.value == pid
                and user32.IsWindowVisible(hwnd)
                and user32.GetWindowTextLengthW(hwnd)
            ):
                found.append(hwnd)
            return 1

        user32.EnumWindows(EnumWindowsProc(callback), 0)
        return found[0] if found else None

    hwnd = None
    for _ in range(200):  # up to 10 s
        hwnd = find_window()
        if hwnd is not None:
            break
        time.sleep(0.05)
    if hwnd is None:
        return

    # Let Ren'Py finish its own initial placement before overriding it.
    time.sleep(0.25)

    rect = wintypes.RECT()
    for _ in range(10):
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            width = rect.right - rect.left
            height = rect.bottom - rect.top
            x = left + max(0, (right - left - width) // 2)
            y = top + max(0, (bottom - top - height) // 2)
            user32.SetWindowPos(
                hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0040
            )
        time.sleep(0.1)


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
        "or run: python start.py --renpy <path to renpy.exe>"
    )


def launch(
    exe: Path,
    base: Path,
    extra: list[str] | None = None,
    screen: int = 1,
) -> int:
    """Run Ren'Py and, on Windows, centre its window on ``screen``.

    ``screen`` indexes the monitors in the order returned by
    :func:`_monitor_work_areas`: 0 is the primary display, then the others
    from left to right. An out-of-range value falls back to the primary.
    """
    cmd = [str(exe), str(base.resolve()), *(extra or [])]
    print("+", " ".join(cmd))
    proc = subprocess.Popen(
        cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    if os.name == "nt":
        threading.Thread(
            target=_move_window, args=(proc.pid, screen), daemon=True
        ).start()
    output, _ = proc.communicate()
    if output:
        print(output, end="")
    return proc.returncode


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--renpy", type=Path, help="Ren'Py executable")
    parser.add_argument("--base", type=Path, default=ROOT, help="project base directory (contains game/)")
    parser.add_argument("--lint", action="store_true", help="run lint instead of launching")
    parser.add_argument(
        "--screen",
        type=int,
        default=1,
        metavar="N",
        help="monitor to open on: 0 = primary, 1 = second, ... (default: 1)",
    )
    args, extra = parser.parse_known_args()

    exe = find_renpy(args.renpy)
    if args.lint:
        cmd = [str(exe), str(args.base.resolve()), "lint", *extra]
        print("+", " ".join(cmd))
        result = subprocess.run(
            cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        if result.stdout:
            print(result.stdout, end="")
        raise SystemExit(result.returncode)

    raise SystemExit(launch(exe, args.base, extra, args.screen))


if __name__ == "__main__":
    main()
