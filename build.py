#!/usr/bin/env python3
"""One-shot build for the My Merry May Ren'Py port.

Extracts the minimum data from the user's ISO, decodes backgrounds, character
sprites, voices and menu art, generates the Ren'Py scenes, and copies the
generated assets into ``game/``.

Examples:
    python build.py --iso MyMerryMay_EN.iso
    python build.py --iso MyMerryMay_EN.iso --run --renpy renpy
    python build.py --iso MyMerryMay_EN.iso --programs 0,1,2
    python build.py --iso MyMerryMay_EN.iso --reuse-assets --build

Requires Python 3.13, Pillow, and ``ffmpeg`` on PATH (for OGG voice encoding).
The Ren'Py SDK is only needed for ``--run``/``--lint``/``--build``.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

from iso9660 import ISO9660  # noqa: E402
from cg_extract import decode_entry  # noqa: E402
from start import find_renpy, launch  # noqa: E402

# Programme 0 is the O0 prologue; its scene labels are named o0p0bNN.
PROGRAM_PREFIX = {0: "o0p"}


def parse_programs(spec: str) -> list[int]:
    """Parse ``"0-7"`` / ``"0,1,2"`` into a sorted programme list."""
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a, 0), int(b, 0) + 1))
        else:
            out.append(int(part, 0))
    return sorted(set(out))


def run_script(*args: object) -> None:
    """Run a Python tool with the current interpreter."""
    cmd = [sys.executable, *map(str, args)]
    print("+", " ".join(str(a) for a in args))
    subprocess.run(cmd, check=True, cwd=ROOT)


def run_exe(exe: Path | str, *args: object) -> None:
    cmd = [str(exe), *map(str, args)]
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)


def find_launcher(renpy_exe: Path) -> Path:
    """Find the SDK's launcher project, which provides ``distribute``.

    The game itself does not register the packaging command; it lives in the
    launcher project shipped next to ``renpy.exe``.
    """
    exe = renpy_exe.resolve()
    for base in (exe.parent, exe.parent.parent):
        candidate = base / "launcher"
        if (candidate / "game").is_dir():
            return candidate
    raise SystemExit(
        f"Ren'Py launcher not found next to {exe}; --build needs a full SDK "
        "(the launcher project must contain game/)."
    )


def distribute(
    renpy_exe: Path,
    project: Path,
    destination: Path,
    packages: list[str] | None,
) -> None:
    """Package the project with Ren'Py's ``distribute`` command."""
    launcher = find_launcher(renpy_exe)
    destination.mkdir(parents=True, exist_ok=True)
    cmd: list[object] = [
        renpy_exe,
        launcher,
        "distribute",
        project,
        "--destination",
        destination,
    ]
    for package in packages or []:
        cmd += ["--package", package]
    run_exe(*cmd)


def extract_files(iso_path: Path, out_dir: Path, names: list[str]) -> None:
    with ISO9660(iso_path) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        for name in names:
            entry = entries.get(name.upper())
            if entry is None:
                raise SystemExit(f"not found on ISO: {name}")
            dest = out_dir / name.rstrip(".").replace("\\", "/")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(iso.read_file(entry))
            print(f"extracted {name} ({entry.size:,} bytes)")


def extract_menu_backdrop(iso_path: Path, out_png: Path) -> None:
    """Decode A000\\A013 (the engine's menu art) to the game's menu backdrop."""
    with ISO9660(iso_path) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        entry = entries.get("A000\\A013.")
        if entry is None:
            print("menu backdrop A000\\A013. not found; skipping")
            return
        blob = iso.read_file(entry)
    frames = decode_entry(blob)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out_png)
    print(f"menu backdrop -> {out_png}")


# The large My Merry May logo is the first element of the A000\A007 sheet.
TITLE_LOGO_BOX = (0, 0, 256, 124)


def extract_title_logo(iso_path: Path, out_png: Path) -> None:
    """Crop the title logo out of A000\\A007."""
    with ISO9660(iso_path) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        entry = entries.get("A000\\A007.")
        if entry is None:
            print("title logo A000\\A007. not found; skipping")
            return
        blob = iso.read_file(entry)
    image = decode_entry(blob)[0].convert("RGBA")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    image.crop(TITLE_LOGO_BOX).save(out_png)
    print(f"title logo -> {out_png}")


def extract_title_movies(iso_path: Path, out_dir: Path) -> None:
    """Copy the original title/opening movies A240 and A241."""
    with ISO9660(iso_path) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        out_dir.mkdir(parents=True, exist_ok=True)
        for number in (0x240, 0x241):
            name = f"A240\\A{number:03X}."
            entry = entries.get(name.upper())
            if entry is None:
                print(f"title movie {name} not found; skipping")
                continue
            dest = out_dir / f"title_{number:03x}.mpg"
            dest.write_bytes(iso.read_file(entry))
            print(f"title movie -> {dest}")


# The four message-window colours of the original game (OptWinColMsg:
# Green/Blue/Red/Black).  ``objSerihuWindow`` picks one of these RGB triples
# from ``game_system[0] & 0xf`` and scales them x2 when drawing, so the
# on-screen accent is the doubled value and the body is roughly half of it.
TEXTBOX_PALETTE = {
    "green": (0, 105, 95),
    "blue": (78, 70, 128),
    "red": (128, 40, 85),
    "black": (100, 100, 100),
}


def write_textbox_frames(out_dir: Path) -> None:
    """Generate 9-slice ADV-window frames for each original colour.

    The window is a dark body with a bright 2 px accent border and rounded
    corners.  Each frame is 48x48 so Ren'Py's ``Frame(..., 12, 12)`` can
    stretch it to any size.
    """
    from PIL import Image, ImageDraw

    out_dir.mkdir(parents=True, exist_ok=True)
    radius, border = 10, 2
    for name, (r, g, b) in TEXTBOX_PALETTE.items():
        body = (r // 2, g // 2, b // 2, 255)
        edge = (min(255, r * 2), min(255, g * 2), min(255, b * 2), 255)
        image = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(
            (0, 0, 47, 47), radius=radius, fill=body, outline=edge, width=border
        )
        image.save(out_dir / f"textbox_{name}.png")
    print(f"textbox frames -> {out_dir}")


# The selection marker used by the choice list lives in the UI sprite sheet
# A000\A001.  This box is the middle star/diamond of that sheet.
GEM_BOX = (63, 10, 94, 31)

# The long horizontal flash at the bottom of the same sheet, used to highlight
# the focused item in menus.
GLOW_BOX = (32, 96, 176, 128)


def write_choice_frames(iso_path: Path, out_dir: Path) -> None:
    """Build the choice window background from the original A000\\A001 frame.

    The sheet has a cyan beveled frame with a transparent interior.  The port
    fills the interior with the window body colour, keeps the frame shape and
    tints the border per window colour, then uses it as a 9-slice background.
    """
    import colorsys
    from collections import deque

    from PIL import Image

    with ISO9660(iso_path) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        entry = entries.get("A000\\A001.")
        if entry is None:
            print("choice frame A000\\A001. not found; skipping")
            return
        blob = iso.read_file(entry)
    sheet = decode_entry(blob)[0].convert("RGBA")
    frame = sheet.crop((96, 0, 162, 72))
    width, height = frame.size
    alpha = frame.getchannel("A")
    pixels = alpha.load()

    # Mark transparent pixels reachable from the outside; the remaining
    # transparent pixels are the window interior.
    exterior = [[False] * width for _ in range(height)]
    queue: deque[tuple[int, int]] = deque()
    for x in range(width):
        for y in (0, height - 1):
            if pixels[x, y] == 0 and not exterior[y][x]:
                exterior[y][x] = True
                queue.append((x, y))
    for y in range(height):
        for x in (0, width - 1):
            if pixels[x, y] == 0 and not exterior[y][x]:
                exterior[y][x] = True
                queue.append((x, y))
    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < width and 0 <= ny < height:
                if pixels[nx, ny] == 0 and not exterior[ny][nx]:
                    exterior[ny][nx] = True
                    queue.append((nx, ny))

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, (r, g, b) in TEXTBOX_PALETTE.items():
        # Interior body, slightly translucent like the dialogue window.
        image = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        body = image.load()
        for y in range(height):
            for x in range(width):
                if pixels[x, y] == 0 and not exterior[y][x]:
                    body[x, y] = (r // 2, g // 2, b // 2, 190)

        # Recolour the cyan border towards the palette colour, preserving the
        # bright highlight and the dark inner line.
        hue, sat, _value = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        h, s, v = frame.convert("RGB").convert("HSV").split()
        h = Image.new("L", frame.size, round(hue * 255))
        s = s.point(lambda x: min(255, round(x * min(1.0, sat * 2.2))))
        border = Image.merge("HSV", (h, s, v)).convert("RGBA")
        border.putalpha(alpha)
        image.alpha_composite(border)
        image.save(out_dir / f"choice_frame_{name}.png")
    print(f"choice frames -> {out_dir}")


def write_save_menu_assets(iso_path: Path, out_dir: Path) -> None:
    """Crop the save/load menu pieces out of the pink A000\\A00C sheet."""
    from PIL import Image

    with ISO9660(iso_path) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        entry = entries.get("A000\\A00C.")
        if entry is None:
            print("save menu A000\\A00C. not found; skipping")
            return
        blob = iso.read_file(entry)
    sheet = decode_entry(blob)[0].convert("RGBA")

    out_dir.mkdir(parents=True, exist_ok=True)
    crops = {
        "save_pattern.png": (0, 0, 150, 200),
        "save_title_save.png": (0, 128, 148, 149),
        "save_title_load.png": (0, 150, 148, 171),
        "save_title_quick.png": (0, 172, 148, 193),
        "save_thumb.png": (130, 0, 192, 50),
        "save_glow.png": (8, 194, 244, 226),
        "save_label_file.png": (146, 128, 260, 146),
        "save_label_play.png": (146, 146, 260, 166),
        "save_label_date.png": (146, 166, 260, 184),
        "save_shortcut.png": (4, 226, 148, 252),
    }
    for name, box in crops.items():
        sheet.crop(box).save(out_dir / name)
    print(f"save menu assets -> {out_dir}")


def write_choice_gems(iso_path: Path, out_dir: Path) -> None:
    """Crop the choice marker from A000\\A001 and tint it per window colour."""
    import colorsys

    from PIL import Image

    with ISO9660(iso_path) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        entry = entries.get("A000\\A001.")
        if entry is None:
            print("choice gem A000\\A001. not found; skipping")
            return
        blob = iso.read_file(entry)
    sheet = decode_entry(blob)[0].convert("RGBA")
    gem = sheet.crop(GEM_BOX)
    alpha = gem.getchannel("A")

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, (r, g, b) in TEXTBOX_PALETTE.items():
        hue, sat, _value = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        h, s, v = gem.convert("RGB").convert("HSV").split()
        h = Image.new("L", gem.size, round(hue * 255))
        # The marker is already saturated; push it towards the accent colour
        # without touching the white sparkle (low saturation).
        s = s.point(lambda x: min(255, round(x * min(1.0, sat * 2.2))))
        tinted = Image.merge("HSV", (h, s, v)).convert("RGBA")
        tinted.putalpha(alpha)
        tinted.save(out_dir / f"choice_gem_{name}.png")
    print(f"choice gems -> {out_dir}")

    # The horizontal selection flash used behind the focused menu item.  Soften
    # both ends so it reads as a glow rather than a cut-off strip.
    from PIL import ImageChops

    glow = sheet.crop(GLOW_BOX).convert("RGBA")
    width, height = glow.size
    ramp = Image.new("L", (width, 1))
    for x in range(width):
        edge = min(1.0, x / 18.0, (width - 1 - x) / 18.0)
        ramp.putpixel((x, 0), round(255 * edge))
    ramp = ramp.resize((width, height))
    glow.putalpha(ImageChops.multiply(glow.getchannel("A"), ramp))
    glow.save(out_dir / "choice_glow.png")
    print(f"choice glow -> {out_dir / 'choice_glow.png'}")


def write_file_menu_patterns(out_dir: Path) -> None:
    """Generate the pink/blue diamond-lattice backdrops for Save/Load."""
    from PIL import Image, ImageDraw

    out_dir.mkdir(parents=True, exist_ok=True)
    themes = {
        "save": ((247, 219, 231), (206, 92, 140)),
        "load": ((220, 231, 247), (86, 128, 200)),
    }
    for name, (bg, fg) in themes.items():
        image = Image.new("RGBA", (64, 64), bg + (255,))
        draw = ImageDraw.Draw(image)
        for y in range(-64, 128, 32):
            for x in range(-64, 128, 32):
                draw.polygon(
                    [(x + 16, y), (x + 24, y + 8), (x + 16, y + 16), (x + 8, y + 8)],
                    fill=fg + (255,),
                )
        image.save(out_dir / f"{name}_pattern.png")

    # Right-pointing submenu triangle: pink fill with a white border.
    arrow = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    draw = ImageDraw.Draw(arrow)
    draw.polygon([(2, 1), (14, 8), (2, 15)], fill=(255, 255, 255, 255))
    draw.polygon([(4, 4), (11, 8), (4, 12)], fill=(255, 159, 206, 255))
    arrow.save(out_dir / "menu_arrow.png")
    print(f"file menu patterns/arrow -> {out_dir}")


def copy_assets(src: Path, dst: Path, pattern: str) -> int:
    dst.mkdir(parents=True, exist_ok=True)
    files = sorted(src.glob(pattern))
    for path in files:
        shutil.copy2(path, dst / path.name)
    print(f"copied {len(files)} {pattern} -> {dst}")
    return len(files)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--iso", type=Path, required=True, help="path to the user's ISO")
    parser.add_argument("--game", type=Path, default=ROOT / "game", help="Ren'Py project directory")
    parser.add_argument("--work", type=Path, default=ROOT / "work", help="scratch/output directory")
    parser.add_argument("--programs", default="0-7", help="programme numbers to build (default 0-7 = O0..O7)")
    parser.add_argument("--skip-voices", action="store_true", help="skip voice extraction")
    parser.add_argument("--skip-bgm", action="store_true", help="skip BGM rendering")
    parser.add_argument("--reuse-assets", action="store_true", help="skip extraction if manifests already exist")
    parser.add_argument("--renpy", type=Path, help="Ren'Py executable (for --run/--lint/--build)")
    parser.add_argument("--lint", action="store_true", help="run Ren'Py lint after building")
    parser.add_argument("--run", action="store_true", help="launch the game after building")
    parser.add_argument(
        "--screen",
        type=int,
        default=1,
        metavar="N",
        help="monitor for --run: 0 = primary, 1 = second, ... (default: 1)",
    )
    parser.add_argument(
        "--build",
        "--distribute",
        dest="build",
        action="store_true",
        help="package the game with Ren'Py's distribute command after building",
    )
    parser.add_argument(
        "--build-dest",
        type=Path,
        default=ROOT / "dist",
        help="output directory for --build (default: dist/)",
    )
    parser.add_argument(
        "--build-package",
        action="append",
        metavar="PACKAGE",
        help="package(s) for --build: pc, win, linux, mac or market "
        "(repeatable; default: all non-hidden packages)",
    )
    args = parser.parse_args()

    iso = args.iso.resolve()
    if not iso.is_file():
        raise SystemExit(f"ISO not found: {iso}")
    game = args.game.resolve()
    work = args.work.resolve()
    scenes_dir = work / "scenes"
    elf_dir = work / "iso"
    elf = elf_dir / "SLPS_251.92"
    programs = parse_programs(args.programs)
    if not programs:
        raise SystemExit("--programs is empty")

    # 1. minimum extraction: ELF tables + script overlays
    print("\n[1/6] extracting ELF and script overlays")
    extract_files(iso, elf_dir, ["SLPS_251.92"] + [f"OLM\\O{p}." for p in programs])

    # 2. first pass: decode scenes so we know which sprites/voices are used
    print("\n[2/6] decoding scenes")
    for p in programs:
        run_script(
            TOOLS / "build_game.py",
            "--overlay", work / "iso" / "OLM" / f"O{p}",
            "--elf", elf,
            "--program", p,
            "--blocks", "0-17",
            "--scene-prefix", PROGRAM_PREFIX.get(int(p), "p"),
            "--scenes-dir", scenes_dir,
            "--game", game,
            "--decode-only",
        )

    # 3. decode assets
    print("\n[3/6] decoding backgrounds, sprites, characters, voices and SEs")
    have_assets = (
        (work / "converted" / "cg" / "manifest.json").exists()
        and (work / "converted" / "characters" / "manifest.json").exists()
        and (args.skip_voices or (work / "converted" / "voice" / "manifest.json").exists())
        and (args.skip_bgm or (work / "converted" / "bgm" / "manifest.json").exists())
    )
    if args.reuse_assets and have_assets:
        print("reusing existing converted assets")
    else:
        run_script(TOOLS / "cg_extract.py", "--iso", iso, "--elf", elf, "--out", work / "converted" / "cg")
        run_script(
            TOOLS / "sprite_extract.py",
            "--iso", iso, "--elf", elf,
            "--scenes-dir", scenes_dir,
            "--out", work / "converted" / "sprites",
        )
        run_script(
            TOOLS / "sprite_compose.py",
            "--sprites", work / "converted" / "sprites",
            "--out", work / "converted" / "characters",
        )
        if not args.skip_voices:
            run_script(
                TOOLS / "voice_extract.py",
                "--iso", iso, "--elf", elf,
                "--scenes-dir", scenes_dir,
                "--out", work / "converted" / "voice",
                "--format", "ogg",
            )
        if not args.skip_bgm:
            run_script(
                TOOLS / "render_bgm.py",
                "--iso", iso, "--elf", elf,
                "--scenes-dir", scenes_dir,
                "--out", work / "converted" / "bgm",
                "--format", "ogg",
            )

    # The common SE bank is small; always (re)extract it so the menus have
    # their cursor/confirm sounds even with --reuse-assets.
    run_script(TOOLS / "se_extract.py", "--iso", iso, "--out", work / "converted" / "se")

    # Rebuild the lip-sync envelopes from the voice manifest (cheap, and old
    # work dirs may predate them).
    voice_manifest = work / "converted" / "voice" / "manifest.json"
    voice_sync = work / "converted" / "voice" / "voice_sync.json"
    if not args.skip_voices and voice_manifest.exists():
        run_script(
            TOOLS / "rsync_extract.py",
            "--iso", iso, "--elf", elf,
            "--voice-manifest", voice_manifest,
            "--out", voice_sync,
        )

    # 4. final scene build with all manifests
    print("\n[4/6] generating scenes")
    manifests = [
        ("--cg-manifest", work / "converted" / "cg" / "manifest.json"),
        ("--char-manifest", work / "converted" / "characters" / "manifest.json"),
    ]
    if not args.skip_voices:
        manifests.append(("--voice-manifest", work / "converted" / "voice" / "manifest.json"))
    if not args.skip_bgm:
        manifests.append(("--bgm-manifest", work / "converted" / "bgm" / "manifest.json"))
    for p in programs:
        cmd: list[object] = [
            TOOLS / "build_game.py",
            "--overlay", work / "iso" / "OLM" / f"O{p}",
            "--elf", elf,
            "--program", p,
            "--blocks", "0-17",
            "--scene-prefix", PROGRAM_PREFIX.get(int(p), "p"),
            "--scenes-dir", scenes_dir,
            "--game", game,
        ]
        for flag, path in manifests:
            if path.exists():
                cmd += [flag, path]
        run_script(*cmd)

    # 5. copy generated assets into the (gitignored) game folder
    print("\n[5/6] copying assets into game/")
    n_bg = copy_assets(work / "converted" / "cg", game / "assets" / "images" / "cg", "*.png")
    n_ch = copy_assets(work / "converted" / "characters", game / "assets" / "images" / "characters", "*.png")
    n_vo = 0
    if not args.skip_voices:
        n_vo = copy_assets(work / "converted" / "voice", game / "assets" / "voice", "*.ogg")
        sync_src = work / "converted" / "voice" / "voice_sync.json"
        if sync_src.exists():
            (game / "assets" / "voice").mkdir(parents=True, exist_ok=True)
            shutil.copy2(sync_src, game / "assets" / "voice" / "voice_sync.json")
    n_bgm = 0
    if not args.skip_bgm:
        n_bgm = copy_assets(work / "converted" / "bgm", game / "assets" / "bgm", "*.ogg")
    n_se = copy_assets(work / "converted" / "se", game / "assets" / "se", "*.ogg")
    extract_menu_backdrop(iso, game / "assets" / "images" / "menu" / "menu_bg.png")
    extract_title_logo(iso, game / "assets" / "images" / "title" / "title_logo.png")
    extract_title_movies(iso, game / "assets" / "video")
    write_textbox_frames(game / "assets" / "images" / "menu")
    write_save_menu_assets(iso, game / "assets" / "images" / "menu")
    write_choice_frames(iso, game / "assets" / "images" / "menu")
    write_choice_gems(iso, game / "assets" / "images" / "menu")
    write_file_menu_patterns(game / "assets" / "images" / "menu")

    # 6. optional Ren'Py check / launch
    print("\n[6/6] done")
    print(
        f"  backgrounds: {n_bg}   character frames: {n_ch}   voices: {n_vo}   "
        f"bgm tracks: {n_bgm}   sound effects: {n_se}"
    )
    if args.lint or args.run or args.build:
        renpy_exe = find_renpy(args.renpy)
        if args.lint:
            run_exe(renpy_exe, game.parent, "lint")
        if args.build:
            print(f"\n[build] packaging the game into {args.build_dest}")
            distribute(renpy_exe, game.parent, args.build_dest.resolve(), args.build_package)
        if args.run:
            raise SystemExit(launch(renpy_exe, game.parent, screen=args.screen))


if __name__ == "__main__":
    main()
