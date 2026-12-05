# Simple custom menus for the My Merry May port.
#
# Deliberately not a recreation of the original game's menu system: just a
# title screen and a load/save menu using an ISO backdrop (A000\A013, the
# engine's pastel menu art) and Ren'Py's file-slot actions.

define config.thumbnail_width = 160
define config.thumbnail_height = 120

# NVL paragraphs are shown with very fast text and a pause tag between them;
# a single say per page keeps the NVL screen from blinking.
style nvl_dialogue:
    slow_cps 1000

init 999 python:
    # Enter the pause menu on right-click / Escape.
    _game_menu_screen = "custom_pause"

image menu_bg = "assets/images/menu/menu_bg.png"
image kid_logo = "assets/images/title/kid_logo.png"
# Black overlay used by the scripted FadeOut/FadeIn (op 0x43/0x44) so the
# scene underneath is preserved while the screen fades to black.
image fade_overlay = Solid("#000")
# Semi-transparent filter used by FiltIn/FiltOut (0x34/0x35) around NVL
# flashback/profile scenes; it dims the live scene without hiding it.
image filter_overlay = Solid("#000")
# Ambient effect overlays used by PlusEffect (0x15/0x16/0x70) and
# EffectMMM0 (0x5A).  The ISO generates these as particles rather than
# textures: a warm sunlight haze with drifting motes, and rain streaks.
image effect_sunlight = Fixed(
    Solid("#ffcf7a18"),
    SnowBlossom(
        Transform(Solid("#ffe9b0"), xysize=(3, 3), alpha=0.35),
        count=35, border=40, xspeed=(-8, 8), yspeed=(-25, -8),
        start=0, fast=True,
    ),
    xysize=(640, 480),
)
image effect_rain = Fixed(
    Solid("#6f9fdf14"),
    SnowBlossom(
        Transform(Solid("#bcd6ff"), xysize=(2, 14), alpha=0.45),
        count=120, border=60, xspeed=(-40, 40), yspeed=(600, 900),
        start=0, fast=True,
    ),
    xysize=(640, 480),
)
image effect_hanei = Solid("#ffffff1c")

# Runtime manager for the ambient overlays.  Keeping the active effect in the
# save state means a weather/light effect survives page and block changes until
# the script explicitly stops it (0x70 or the negative/stop form of 0x15).
default mmm_effect_active = None

transform effect_fade_in:
    alpha 0.0
    linear 0.5 alpha 1.0

init python:
    def mmm_set_effect(name):
        if name == store.mmm_effect_active:
            if name is None or renpy.showing(name, layer="overlay"):
                return
        old = store.mmm_effect_active
        store.mmm_effect_active = name
        if old is not None and old != name:
            renpy.hide(old, layer="overlay")
        if name is not None:
            renpy.show(name, layer="overlay", at_list=[effect_fade_in])
# White flash used by the scripted PlusEffect (op 0x15); Ren'Py does not ship
# a `flash` transition in 8.6, so define it here.
define flash = Fade(0.08, 0.0, 0.42, color="#fff")

# ADV click-to-continue cursor.  The ISO's message window bobs a small diamond
# after the last character while the line waits for input (objSerihuWaitFunc
# moves it on both axes); reuse the A000\A001 diamond that marks choices.
init -1:
    transform adv_cursor_bob:
        xoffset 0
        yoffset 0
        ease 0.30 xoffset 2 yoffset 3
        ease 0.30 xoffset 0 yoffset 0
        repeat

    transform cursor_flipped:
        xzoom -1

init -1 python:
    def _cursor_animation(stem, colour):
        base = "assets/images/menu/%s_%s_" % (stem, colour)
        return Animation(
            base + "0.png", 0.15,
            base + "1.png", 0.15,
            base + "2.png", 0.15,
        )

    def _cursor_displayable(stem):
        return ConditionSwitch(
            "persistent.textbox_color == 'green'", At(_cursor_animation(stem, "green"), adv_cursor_bob),
            "persistent.textbox_color == 'red'", At(_cursor_animation(stem, "red"), adv_cursor_bob),
            "persistent.textbox_color == 'black'", At(_cursor_animation(stem, "black"), adv_cursor_bob),
            True, At(_cursor_animation(stem, "blue"), adv_cursor_bob),
        )

    adv_cursor_ctc = _cursor_displayable("adv_cursor")
    choice_cursor = _cursor_displayable("choice_cursor")

style menu_label is text:
    size 26
    color "#ffffff"
    outlines [(2, "#000000", 0, 0)]

# Original menu SEs, matching the game's own assignments:
#   title start = 00, cursor move = 04, button press = 05, pause open = 06,
#   menu close = 08.
# Defined on the base button style so every menu/choice/confirm button gets the
# move and press sounds automatically.
style button:
    hover_sound "assets/se/menu_move.ogg"
    activate_sound "assets/se/menu_press.ogg"

style menu_button is button:
    padding (10, 3)

style menu_button_text is button_text:
    size 20
    color "#ffffff"
    hover_color "#ffdd88"
    selected_color "#ffdd88"
    outlines [(2, "#000000", 0, 0)]

style title_menu_text is text:
    size 22
    color "#000000"
    outlines [(2, "#ffffff", 0, 0)]

style title_menu_arrow is text:
    size 14
    color "#000000"
    outlines [(2, "#ffffff", 0, 0)]

# The original pause menu uses a smaller, tighter list than the regular menus.
style pause_button is menu_button:
    padding (6, 2)

style pause_button_text is menu_button_text:
    size 16

style choice_button is menu_button:
    padding (5, 1)

style choice_button_text is menu_button_text:
    size 16


default persistent.textbox_alpha = 0.75
default persistent.textbox_color = "blue"
default persistent.textbox_theme = 2
default persistent.game_cleared = False
default persistent.use_cd_music = False
default persistent.cd_folder = ""
default nvl_active = False
default persistent.seen_cgs = set()

# Row under the mouse in the load/save file list (0 = none), used for the
# file detail panel above the list.
default file_hover = -1

# Last music descriptor set by mmm_play_bgm / mmm_play_song, so the source can
# be switched even when the playing path cannot be matched back to an id.
default mmm_last_music = None

init python:
    import os
    import re
    import time

    # Arrow-key focus wraps in every menu: Down on the last row focuses the
    # first, Up on the first focuses the last.  Ren'Py's focus_nearest does
    # nothing at the edges, so we take over the key handler for that case and
    # pick the nearest column on the opposite edge.
    import renpy.display.focus as _mmm_focus

    if not getattr(_mmm_focus, "_mmm_wrap_installed", False):
        _mmm_focus._mmm_wrap_installed = True
        _mmm_original_key_handler = _mmm_focus.key_handler

        def _mmm_edge_focus(direction):
            entries = [
                f for f in _mmm_focus.focus_list
                if f.x is not None and f.x is not False
                and f.widget.style.keyboard_focus
            ]
            if not entries:
                return None
            current = _mmm_focus.get_focused()
            current_entry = next((f for f in entries if f.widget is current), None)
            if direction > 0:
                edge = min(f.y for f in entries)
            else:
                edge = max(f.y for f in entries)
            row = [f for f in entries if abs(f.y - edge) <= 2]
            if current_entry is not None:
                cx = current_entry.x + current_entry.w / 2.0
                row.sort(key=lambda f: abs(f.x + f.w / 2.0 - cx))
            return _mmm_focus.change_focus(row[0]) if row else None

        def _mmm_wrapping_key_handler(ev):
            before = _mmm_focus.get_focused()
            handled = _mmm_original_key_handler(ev)
            after = _mmm_focus.get_focused()
            if handled or before is not after:
                return handled
            map_event = renpy.display.behavior.map_event
            if map_event(ev, "focus_down"):
                return _mmm_edge_focus(1)
            if map_event(ev, "focus_up"):
                return _mmm_edge_focus(-1)
            return handled

        _mmm_focus.key_handler = _mmm_wrapping_key_handler

    def _mmm_clear_focus():
        """Drop the keyboard focus (called when a menu screen is shown)."""
        _mmm_focus.change_focus(None)

    # The original game's default window colour is Blue.  One-time migration
    # for installs that already stored the old Black default.
    if (getattr(persistent, "textbox_theme", 0) or 0) < 2:
        persistent.textbox_color = "blue"
        persistent.textbox_theme = 2

    # The original game's message-window accent colours.  ``objSerihuWindow``
    # reads ``game_system[0] & 0xf`` and doubles the value when drawing, so
    # these are the half-scale palette entries behind OptWinColMsg's four
    # options (Green, Blue, Red, Black).  build.py turns each one into a
    # 9-slice frame whose body is the same hue at half value.
    TEXTBOX_COLORS = [
        ("Green", (0, 105, 95)),
        ("Blue", (78, 70, 128)),
        ("Red", (128, 40, 85)),
        ("Black", (100, 100, 100)),
    ]

    def textbox_background():
        wanted = (persistent.textbox_color or "blue").lower()
        if not any(label.lower() == wanted for label, _ in TEXTBOX_COLORS):
            wanted = "blue"
        alpha = persistent.textbox_alpha
        if alpha is None:
            alpha = 0.75
        return Transform(
            Frame("assets/images/menu/textbox_%s.png" % wanted, 12, 12),
            alpha=alpha,
        )

    def choice_background():
        wanted = (persistent.textbox_color or "blue").lower()
        if not any(label.lower() == wanted for label, _ in TEXTBOX_COLORS):
            wanted = "blue"
        alpha = persistent.textbox_alpha
        if alpha is None:
            alpha = 0.75
        return Transform(
            Frame("assets/images/menu/choice_frame_%s.png" % wanted, 12, 12),
            alpha=alpha,
        )

    def bgm_display_name():
        """Gallery title of the track on the music channel (never a file path)."""
        track = renpy.music.get_playing("music") or ""
        if not track:
            return "-"
        base = track.replace("\\", "/").rsplit("/", 1)[-1]
        for bgm_id, file_name in BGM_FILES.items():
            if file_name == base:
                return BGM_NAMES.get(bgm_id, "Track %d" % bgm_id)
        # Scene playback uses the intro/loop splits (bgm_003_intro.ogg, ...).
        for bgm_id in BGM_FILES:
            if base.startswith("bgm_%03d" % bgm_id):
                return BGM_NAMES.get(bgm_id, "Track %d" % bgm_id)
        # CD files are numbered; the release decides whether 01/32 are songs.
        match = re.match(r"\s*(\d+)", base)
        if match:
            number = int(match.group(1))
            _op, offset, _ed = mmm_cd_layout()
            if offset:
                if number == 1:
                    return BGM_NAMES.get(31, "OP")
                if number == 32:
                    return BGM_NAMES.get(32, "Ending")
                return BGM_NAMES.get(number - 1, base)
            return BGM_NAMES.get(number, base)
        return "-"

    # ------------------------------------------------------------------
    # Optional official-CD soundtrack.  The user points us at a folder of
    # numbered tracks (01 = OP, 02..31 = BGM 01..30, 32 = ED); when enabled we
    # play those files instead of the rendered IECS/CSL music.  Everything is
    # resolved at play time, so toggling the setting applies to the next track.
    # ------------------------------------------------------------------
    MMM_AUDIO_EXTS = (".flac", ".ogg", ".opus", ".mp3", ".mp2", ".wav")

    def mmm_scan_cd(folder):
        """Map CD track number -> absolute audio path (empty when unset)."""
        if not folder:
            return {}
        tracks = {}
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return {}
        for entry in names:
            if not entry.lower().endswith(MMM_AUDIO_EXTS):
                continue
            match = re.match(r"\s*(\d+)", entry)
            if not match:
                continue
            number = int(match.group(1))
            if 1 <= number <= 99 and number not in tracks:
                # Ren'Py's loader rejects backslashes (config.reject_backslash),
                # so give it a forward-slash absolute path.
                tracks[number] = os.path.join(folder, entry).replace("\\", "/")
        return tracks

    def mmm_cd_layout():
        """(op_track, bgm_offset, ed_track) for the folder's CD release.

        The Sound Collection exists in two editions: the 32-track one has the
        OP at 01 and the ED at 32 (BGM 02..31), while the BGM-only edition has
        01..30 = BGM 1..30.  The highest track number tells them apart.
        """
        tracks = mmm_scan_cd(persistent.cd_folder)
        if not tracks:
            return None, 0, None
        if max(tracks) >= 31:
            return 1, 1, 32
        return None, 0, None

    def mmm_cd_file_bgm(bgm_id):
        """CD file for a gallery id (31 = OP, 32 = ED) or None if absent."""
        tracks = mmm_scan_cd(persistent.cd_folder)
        op, offset, ed = mmm_cd_layout()
        if bgm_id == 31:
            return tracks.get(op) if op else None
        if bgm_id == 32:
            return tracks.get(ed) if ed else None
        return tracks.get(bgm_id + offset)

    def mmm_cd_bgm(bgm_id):
        if not persistent.use_cd_music:
            return None
        return mmm_cd_file_bgm(bgm_id)

    def mmm_cd_song(kind):
        if not persistent.use_cd_music:
            return None
        tracks = mmm_scan_cd(persistent.cd_folder)
        op, _offset, ed = mmm_cd_layout()
        number = op if kind == "op" else ed
        return tracks.get(number) if number else None

    def mmm_play_bgm_source(bgm_id, source):
        """Play a gallery track from an explicit source ('midi' or 'cd')."""
        store.mmm_last_music = ("bgm", bgm_id)
        if source == "cd":
            track = mmm_cd_file_bgm(bgm_id)
            if track:
                renpy.music.play(track, channel="music", loop=True, fadein=0.3)
                return
        name = BGM_FILES.get(bgm_id)
        if name:
            renpy.music.play("assets/bgm/" + name, channel="music", loop=True, fadein=0.3)

    def mmm_play_bgm(bgm_id, intro=None, loop=None):
        """Play a BGM id, from the CD folder when enabled (falls back to the render)."""
        store.mmm_last_music = ("bgm", bgm_id)
        track = mmm_cd_bgm(bgm_id)
        if track:
            renpy.music.play(track, channel="music", loop=True, fadeout=0.5, fadein=0.5)
            return
        if intro and loop:
            renpy.music.play("assets/bgm/" + intro, channel="music", fadeout=0.5, fadein=0.5)
            renpy.music.queue("assets/bgm/" + loop, channel="music", loop=True)
            return
        name = BGM_FILES.get(bgm_id)
        if name:
            renpy.music.play("assets/bgm/" + name, channel="music", loop=True,
                             fadeout=0.5, fadein=0.5)

    def mmm_play_song(kind):
        """Play the OP ('op') or the ED ('ed'), from the CD folder when enabled."""
        store.mmm_last_music = ("song", kind)
        track = mmm_cd_song(kind)
        if track:
            renpy.music.play(track, channel="music", loop=True, fadein=1.0)
            return
        name = "op_bug.ogg" if kind == "op" else "ed_song.ogg"
        renpy.music.play("assets/bgm/" + name, channel="music", loop=True, fadein=1.0)

    def mmm_list_dirs(path):
        try:
            return sorted(
                entry for entry in os.listdir(path)
                if not entry.startswith(".") and os.path.isdir(os.path.join(path, entry))
            )
        except OSError:
            return []

    def mmm_default_folder():
        home = os.path.expanduser("~")
        return home if os.path.isdir(home) else "."

    def mmm_pick_folder_modern():
        """Vista+ IFileOpenDialog in FOS_PICKFOLDERS mode.

        This is the standard "Select Folder" dialog (the same window as Open,
        but folder-only).  Returns the path, "" on cancel, or False when the
        call is not usable (the caller then tries the classic dialog).
        """
        if os.name != "nt":
            return False
        try:
            import ctypes
            from ctypes import wintypes

            ole32 = ctypes.windll.ole32
            shell32 = ctypes.windll.shell32
            user32 = ctypes.windll.user32

            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", wintypes.DWORD),
                    ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8),
                ]

            def make_guid(text):
                value = GUID()
                ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(value))
                return value

            def method(pointer, index, restype, *argtypes):
                table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(table[index])

            ole32.CLSIDFromString.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(GUID)]
            ole32.CLSIDFromString.restype = ctypes.c_long
            ole32.CoCreateInstance.argtypes = [
                ctypes.POINTER(GUID), ctypes.c_void_p, wintypes.DWORD,
                ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p),
            ]
            ole32.CoCreateInstance.restype = ctypes.c_long
            ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            ole32.CoInitializeEx.restype = ctypes.c_long
            shell32.SHCreateItemFromParsingName.argtypes = [
                wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(GUID),
                ctypes.POINTER(ctypes.c_void_p),
            ]
            shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
            user32.GetActiveWindow.restype = wintypes.HWND
            ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

            CLSCTX_INPROC_SERVER = 0x1
            FOS_PICKFOLDERS = 0x20
            FOS_FORCEFILESYSTEM = 0x40
            SIGDN_FILESYSPATH = 0x80058000

            clsid = make_guid("{DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7}")
            iid_dialog = make_guid("{d57c7288-d4ad-4768-be02-9d969532d960}")
            iid_item = make_guid("{43826d1e-e718-42ee-bc55-a1e261c37bfe}")

            hr_init = ole32.CoInitializeEx(None, 0x2)
            try:
                dialog = ctypes.c_void_p()
                if ole32.CoCreateInstance(
                    ctypes.byref(clsid), None, CLSCTX_INPROC_SERVER,
                    ctypes.byref(iid_dialog), ctypes.byref(dialog),
                ) != 0:
                    return False
                try:
                    method(dialog, 9, ctypes.c_long, ctypes.c_uint)(
                        dialog, FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM)
                    method(dialog, 17, ctypes.c_long, wintypes.LPCWSTR)(
                        dialog, "Select the My Merry May soundtrack folder")

                    initial = persistent.cd_folder or ""
                    if initial and os.path.isdir(initial):
                        item = ctypes.c_void_p()
                        if shell32.SHCreateItemFromParsingName(
                            ctypes.c_wchar_p(initial), None,
                            ctypes.byref(iid_item), ctypes.byref(item),
                        ) == 0:
                            method(dialog, 12, ctypes.c_long, ctypes.c_void_p)(dialog, item)
                            method(item, 2, ctypes.c_ulong)(item)

                    shown = method(dialog, 3, ctypes.c_long, wintypes.HWND)(
                        dialog, user32.GetActiveWindow())
                    if shown != 0:
                        return ""

                    item = ctypes.c_void_p()
                    if method(dialog, 20, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
                        dialog, ctypes.byref(item)) != 0:
                        return ""
                    try:
                        path = ctypes.c_wchar_p()
                        if method(item, 5, ctypes.c_long, ctypes.c_int,
                                  ctypes.POINTER(ctypes.c_wchar_p))(
                                item, SIGDN_FILESYSPATH, ctypes.byref(path)) != 0:
                            return ""
                        value = path.value or ""
                        ole32.CoTaskMemFree(ctypes.cast(path, ctypes.c_void_p))
                        return value
                    finally:
                        method(item, 2, ctypes.c_ulong)(item)
                finally:
                    method(dialog, 2, ctypes.c_ulong)(dialog)
            finally:
                if hr_init in (0, 1):
                    ole32.CoUninitialize()
        except Exception as exc:
            try:
                with open(os.path.join(config.basedir, "cd_picker_error.txt"), "w", encoding="utf-8") as handle:
                    handle.write("modern: " + repr(exc))
            except Exception:
                pass
            return False

    def mmm_pick_folder_classic():
        """Native Windows folder picker.

        Returns the chosen path, "" when cancelled, or False when the platform
        has no native dialog (the caller then opens the built-in browser).
        """
        if os.name != "nt":
            return False
        try:
            import ctypes
            from ctypes import wintypes

            BIF_RETURNONLYFSDIRS = 0x00000001
            BIF_NEWDIALOGSTYLE = 0x00000040
            BFFM_INITIALIZED = 1
            BFFM_SETSELECTIONW = 0x0467  # WM_USER + 103

            shell32 = ctypes.windll.shell32
            user32 = ctypes.windll.user32
            ole32 = ctypes.windll.ole32

            class BROWSEINFOW(ctypes.Structure):
                _fields_ = [
                    ("hwndOwner", wintypes.HWND),
                    ("pidlRoot", ctypes.c_void_p),
                    ("pszDisplayName", wintypes.LPWSTR),
                    ("lpszTitle", wintypes.LPCWSTR),
                    ("ulFlags", ctypes.c_uint),
                    ("lpfn", ctypes.c_void_p),
                    ("lParam", wintypes.LPARAM),
                    ("iImage", ctypes.c_int),
                ]

            shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
            shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
            shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
            shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
            ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            ole32.CoInitializeEx.restype = ctypes.c_long
            user32.GetActiveWindow.restype = wintypes.HWND
            user32.SendMessageW.argtypes = [wintypes.HWND, ctypes.c_uint,
                                            ctypes.c_void_p, ctypes.c_void_p]
            user32.SendMessageW.restype = ctypes.c_void_p

            initial = persistent.cd_folder or ""
            if not (initial and os.path.isdir(initial)):
                initial = mmm_default_folder()

            @ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, ctypes.c_uint,
                                wintypes.LPARAM, wintypes.LPARAM)
            def callback(hwnd, message, lparam, data):
                if message == BFFM_INITIALIZED and initial:
                    user32.SendMessageW(
                        hwnd, BFFM_SETSELECTIONW, 1,
                        ctypes.cast(ctypes.c_wchar_p(initial), ctypes.c_void_p),
                    )
                return 0

            # The shell dialog needs COM on this thread; ignore "already
            # initialised" results.
            hr = ole32.CoInitializeEx(None, 0x2)
            try:
                display = ctypes.create_unicode_buffer(1024)
                browse = BROWSEINFOW()
                browse.hwndOwner = user32.GetActiveWindow()
                browse.pszDisplayName = ctypes.cast(display, wintypes.LPWSTR)
                browse.lpszTitle = "Select the My Merry May soundtrack folder"
                browse.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE
                browse.lpfn = ctypes.cast(callback, ctypes.c_void_p)
                pidl = shell32.SHBrowseForFolderW(ctypes.byref(browse))
                if not pidl:
                    return ""
                try:
                    path = ctypes.create_unicode_buffer(32768)
                    if shell32.SHGetPathFromIDListW(pidl, ctypes.cast(path, wintypes.LPWSTR)):
                        return path.value
                    return ""
                finally:
                    ole32.CoTaskMemFree(pidl)
            finally:
                if hr in (0, 1):
                    ole32.CoUninitialize()
        except Exception as exc:
            # Keep a note next to the game so a failing shell call is visible.
            try:
                with open(os.path.join(config.basedir, "cd_picker_error.txt"), "w", encoding="utf-8") as handle:
                    handle.write(repr(exc))
            except Exception:
                pass
            return False

    def mmm_pick_folder():
        """Prefer the modern Select Folder dialog, then the classic one."""
        result = mmm_pick_folder_modern()
        if result is not False:
            return result
        return mmm_pick_folder_classic()

    def mmm_choose_folder():
        """Use the OS picker when possible, else the built-in browser."""
        result = mmm_pick_folder()
        if result is False:
            renpy.show_screen("cd_folder_browser")
        elif result:
            persistent.cd_folder = result
            mmm_reload_music()
            renpy.restart_interaction()

    def mmm_cd_number_track(number):
        """Map a CD track number to ('song', 'op'/'ed') or ('bgm', id)."""
        _op, offset, _ed = mmm_cd_layout()
        if offset:
            if number == 1:
                return ("song", "op")
            if number == 32:
                return ("song", "ed")
            return ("bgm", number - 1)
        return ("bgm", number)

    def mmm_current_track():
        """Describe whatever is playing on the music channel (None if silent)."""
        playing = (renpy.music.get_playing("music") or "").replace("\\", "/")
        if not playing:
            return None
        base = playing.rsplit("/", 1)[-1]
        if base == "op_bug.ogg":
            return ("song", "op")
        if base == "ed_song.ogg":
            return ("song", "ed")
        match = re.match(r"bgm_(\d{3})(?:_(?:intro|loop))?\.ogg$", base)
        if match:
            return ("bgm", int(match.group(1)))
        for number, path in mmm_scan_cd(persistent.cd_folder).items():
            if path == playing:
                return mmm_cd_number_track(number)
        return store.mmm_last_music

    def mmm_reload_music():
        """Re-start the current track from the newly selected source."""
        track = mmm_current_track()
        if not track:
            return
        if track[0] == "song":
            mmm_play_song(track[1])
        else:
            mmm_play_bgm(track[1])

    def mark_cg_seen(cg_id):
        seen = persistent.seen_cgs
        if seen is None:
            seen = persistent.seen_cgs = set()
        if cg_id not in seen:
            seen.add(cg_id)
            renpy.save_persistent()

style pref_bar is bar:
    xsize 260
    ysize 14
    left_bar Solid("#ffdd88")
    right_bar Solid("#444444")
    thumb Solid("#ffffff", xsize=8)

# Themed scrollbar for the settings viewport (and the folder browser).
style vscrollbar:
    xsize 8
    base_bar Solid("#ffffff22")
    thumb Solid("#f0a0c8")
    unscrollable "hide"

# Music-room rows: the title (plays the current source) and the per-source
# buttons shown when a CD folder is configured.
style music_row_button is menu_button:
    xsize 372
    padding (8, 3)
    background None
    hover_background Solid("#f0a0c833")
    hover_sound None
    activate_sound None

style music_source_button is menu_button:
    xsize 96
    padding (6, 3)
    background None
    hover_background Solid("#f0a0c833")
    hover_sound None
    activate_sound None

# The gallery is for listening: no menu SE at all inside it.
style music_plain_button is menu_button:
    hover_sound None
    activate_sound None


transform title_blink:
    alpha 1.0
    pause 0.06
    linear 1.4 alpha 0.08
    linear 1.4 alpha 1.0
    pause 0.06
    repeat


transform splash_in:
    alpha 0.0
    linear 0.4 alpha 1.0


# Main-menu layout shared by the menu and its submenus.  Submenus are
# bottom-aligned with their parent label and sit SUBMENU_GAP pixels to the
# right of the column, so moving or reordering the menu only needs a change
# here.
define MAIN_MENU_XPOS = 44
define MAIN_MENU_YPOS = 290
define MAIN_MENU_WIDTH = 260
define MAIN_MENU_LABEL = 30        # label strip; the underline is below it
define MAIN_MENU_ROW = 34          # 30 px label + 4 px focus underline
define MAIN_MENU_GAP = 2
define SUBMENU_GAP = 5

init python:
    def main_menu_submenu_bottom(index):
        """Y of the parent label's bottom edge (submenus are anchored there)."""
        return (MAIN_MENU_YPOS + index * (MAIN_MENU_ROW + MAIN_MENU_GAP)
                + MAIN_MENU_LABEL)


screen main_menu():
    tag menu
    on "show" action Function(_mmm_clear_focus)
    default started = False
    default title_movie = False
    default menu_focus = -1

    if not started and title_movie:
        add Movie(play=("assets/video/title_241.mpg" if persistent.game_cleared else "assets/video/title_240.mpg"), size=(640, 480), loop=False)
        key "dismiss" action SetScreenVariable("title_movie", False)
        key "game_menu" action SetScreenVariable("title_movie", False)
        timer (104.6 if persistent.game_cleared else 110.2) action SetScreenVariable("title_movie", False)
    else:
        add ("cg_340_00" if persistent.game_cleared else "cg_339_00")
        add "assets/images/title/title_logo.png":
            xpos 291
            ypos 18
            xysize (333, 161)
        text "KID":
            xalign 0.5
            yalign 0.90
            size 22
            color "#c8c8c8"
            outlines [(2, "#555555", 0, 0)]

        if not started:
            text "PRESS START BUTTON":
                xalign 0.5
                yalign 0.70
                size 26
                color "#f6c8de"
                outlines [(3, "#ffffff", 0, 0)]
                at title_blink
            key "input_enter" action [Play("sound", "assets/se/title_start.ogg"), SetScreenVariable("started", True), Function(_mmm_clear_focus)]
            button:
                xfill True
                yfill True
                background None
                hover_sound None
                activate_sound "assets/se/title_start.ogg"
                action [SetScreenVariable("started", True), Function(_mmm_clear_focus)]
            timer 17.02 action SetScreenVariable("title_movie", True)
        else:
            key "game_menu" action [Play("sound", "assets/se/menu_close.ogg"), SetScreenVariable("started", False)]
            $ menu_items = [
                ("New Game", Start(), False),
                ("Continue", Show("continue_menu"), True),
                ("Extra", Show("extra_menu"), True),
                ("Settings", Show("preferences"), False),
            ]
            vbox:
                xpos MAIN_MENU_XPOS
                ypos MAIN_MENU_YPOS
                spacing MAIN_MENU_GAP
                for index, (label, act, has_sub) in enumerate(menu_items):
                    button:
                        action act
                        hovered SetScreenVariable("menu_focus", index)
                        xsize MAIN_MENU_WIDTH + 20
                        vbox:
                            spacing 0
                            fixed:
                                xsize MAIN_MENU_WIDTH
                                ysize MAIN_MENU_LABEL
                                text label style "title_menu_text" color ("#ff9fce" if menu_focus == index else "#000000") yalign 0.5
                                if has_sub:
                                    add "assets/images/menu/menu_arrow.png" xysize (14, 14) xalign 1.0 yalign 0.5 at Transform(alpha=(1.0 if menu_focus == index else 0.45))
                            # Always keep the underline slot, so focusing an item
                            # never shifts the rows the submenus are aligned to.
                            add Solid("#f0a0c8ff" if menu_focus == index else "#f0a0c800") xsize MAIN_MENU_WIDTH ysize 4


screen continue_menu():
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action [Play("sound", "assets/se/menu_close.ogg"), Hide("continue_menu")]
    default focus = -1

    $ submenu = [
        ("Load", [Hide("continue_menu"), Show("custom_load")]),
        ("Quick Load", [Hide("continue_menu"), QuickLoad(confirm=False)]),
        ("Short Cut", [Hide("continue_menu"), Show("chapter_select")]),
    ]

    vbox:
        xpos MAIN_MENU_XPOS + MAIN_MENU_WIDTH + SUBMENU_GAP
        yanchor 1.0
        ypos main_menu_submenu_bottom(1)
        spacing 2
        for index, (label, act) in enumerate(submenu):
            button:
                action act
                hovered SetScreenVariable("focus", index)
                xsize 260
                vbox:
                    spacing 0
                    fixed:
                        xsize 240
                        ysize MAIN_MENU_LABEL
                        text label style "title_menu_text" color ("#ff9fce" if focus == index else "#000000") yalign 0.5
                    add Solid("#f0a0c8ff" if focus == index else "#f0a0c800") xsize 240 ysize 4


screen extra_menu():
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action [Play("sound", "assets/se/menu_close.ogg"), Hide("extra_menu")]
    default focus = -1

    $ submenu = [
        ("Gallery", [Hide("extra_menu"), Show("gallery")]),
        ("Music", [Hide("extra_menu"), Show("music_room")]),
    ]

    vbox:
        xpos MAIN_MENU_XPOS + MAIN_MENU_WIDTH + SUBMENU_GAP
        yanchor 1.0
        ypos main_menu_submenu_bottom(2)
        spacing 2
        for index, (label, act) in enumerate(submenu):
            button:
                action act
                hovered SetScreenVariable("focus", index)
                xsize 260
                vbox:
                    spacing 0
                    fixed:
                        xsize 240
                        ysize MAIN_MENU_LABEL
                        text label style "title_menu_text" color ("#ff9fce" if focus == index else "#000000") yalign 0.5
                    add Solid("#f0a0c8ff" if focus == index else "#f0a0c800") xsize 240 ysize 4


screen chapter_select():
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action [Play("sound", "assets/se/menu_close.ogg"), Hide("chapter_select")]
    add "menu_bg"
    frame:
        background "#000000cc"
        xalign 0.5
        yalign 0.5
        xsize 620
        ysize 440
        padding (16, 12)
        vbox:
            spacing 6
            text "Chapter Select" style "menu_label"
            vpgrid:
                cols 1
                ysize 340
                mousewheel True
                draggable True
                spacing 2
                for scene_label, title in CHAPTERS:
                    textbutton f"{scene_label}  {title}" action [Stop("music", fadeout=0.5), Start(scene_label)] style "menu_button"
            textbutton "Return" action Hide("chapter_select") style "menu_button" activate_sound "assets/se/menu_close.ogg"


screen gallery():
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action [Play("sound", "assets/se/menu_close.ogg"), Hide("gallery")]
    add ("cg_340_00" if persistent.game_cleared else "cg_339_00")
    frame:
        background "#000000cc"
        xalign 0.5
        yalign 0.5
        xsize 620
        ysize 460
        padding (16, 12)
        vbox:
            spacing 6
            text "Gallery" style "menu_label"
            vpgrid:
                cols 4
                ysize 360
                spacing 6
                mousewheel True
                draggable True
                for cg_id in CG_IDS:
                    if cg_id in persistent.seen_cgs:
                        button:
                            action Show("cg_view", cg_id=cg_id)
                            add ("cg_%03d_00" % cg_id) xysize (140, 105)
                    else:
                        frame:
                            background "#222222"
                            xysize (140, 105)
                            text "???" align (0.5, 0.5) style "menu_button_text"
            textbutton "Back" action Hide("gallery") style "menu_button" activate_sound "assets/se/menu_close.ogg"


screen cg_view(cg_id):
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action Hide("cg_view")
    zorder 200
    add Solid("#000000")
    add ("cg_%03d_00" % cg_id) align (0.5, 0.5)
    textbutton "Back" action Hide("cg_view") xalign 0.98 yalign 0.02 style "menu_button" activate_sound "assets/se/menu_close.ogg"


screen music_room():
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action Hide("music_room")
    add ("cg_340_00" if persistent.game_cleared else "cg_339_00")
    frame:
        background "#000000cc"
        xalign 0.5
        yalign 0.5
        xsize 620
        ysize 460
        padding (16, 12)
        vbox:
            spacing 6
            text "Music" style "menu_label"
            $ now_playing = bgm_display_name()
            text ("Playing: " + now_playing) size 15 xmaximum 588
            vpgrid:
                cols 1
                xsize 588
                ysize 330
                spacing 2
                mousewheel True
                draggable True
                for bgm_id in sorted(BGM_FILES):
                    $ cd_file = mmm_cd_file_bgm(bgm_id)
                    if persistent.cd_folder:
                        hbox:
                            spacing 4
                            textbutton BGM_NAMES.get(bgm_id, "Track %d" % bgm_id) action Function(mmm_play_bgm, bgm_id) style "music_row_button" text_size 16 text_color "#ffffff" text_hover_color "#f0a0c8"
                            textbutton "MIDI" action Function(mmm_play_bgm_source, bgm_id, "midi") style "music_source_button" text_size 14 text_color "#ffffff" text_hover_color "#f0a0c8"
                            textbutton "CD" action Function(mmm_play_bgm_source, bgm_id, "cd") sensitive bool(cd_file) style "music_source_button" text_size 14 text_color "#ffffff" text_hover_color "#f0a0c8"
                    else:
                        button:
                            action Function(mmm_play_bgm, bgm_id)
                            xsize 588
                            padding (8, 3)
                            background None
                            hover_background Solid("#f0a0c833")
                            hbox:
                                spacing 8
                                text BGM_NAMES.get(bgm_id, "Track %d" % bgm_id) size 16 color "#ffffff" hover_color "#f0a0c8" yalign 0.5
            hbox:
                spacing 12
                textbutton "Stop" action Stop("music") style "music_plain_button"
                textbutton "Back" action Hide("music_room") style "music_plain_button"


screen preferences():
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action [Play("sound", "assets/se/menu_close.ogg"), Hide("preferences")]
    add ("cg_340_00" if persistent.game_cleared else "cg_339_00")
    frame:
        background "#000000cc"
        xalign 0.5
        yalign 0.5
        xsize 620
        ysize 470
        padding (18, 14)
        vbox:
            spacing 6
            viewport:
                xsize 584
                ysize 392
                scrollbars "vertical"
                mousewheel True
                draggable True
                vbox:
                    spacing 5
                    xsize 556
                    text "Settings" style "menu_label"
                    grid 2 6:
                        xfill True
                        spacing 6
                        text "Music volume" style "menu_button_text" xsize 200
                        bar value Preference("music volume") style "pref_bar" yalign 0.5
                        text "Voice volume" style "menu_button_text" xsize 200
                        bar value Preference("voice volume") style "pref_bar" yalign 0.5
                        text "Sound volume" style "menu_button_text" xsize 200
                        bar value Preference("sound volume") style "pref_bar" yalign 0.5
                        text "Text speed" style "menu_button_text" xsize 200
                        bar value Preference("text speed") style "pref_bar" yalign 0.5
                        text "Auto-forward" style "menu_button_text" xsize 200
                        bar value Preference("auto-forward time") style "pref_bar" yalign 0.5
                        text "Textbox opacity" style "menu_button_text" xsize 200
                        bar value FieldValue(persistent, "textbox_alpha", range=1.0) style "pref_bar" yalign 0.5
                    hbox:
                        spacing 8
                        text "Textbox color" style "menu_button_text" xsize 200
                        for cname, rgb in TEXTBOX_COLORS:
                            button:
                                action SetField(persistent, "textbox_color", cname.lower())
                                padding (6, 2)
                                hbox:
                                    spacing 5
                                    add Solid(tuple(min(255, c * 2) for c in rgb)) xysize (14, 14) yalign 0.5
                                    if (persistent.textbox_color or "black").lower() == cname.lower():
                                        text cname style "menu_button_text" color "#ffdd88"
                                    else:
                                        text cname style "menu_button_text"
                    text "Fast-forward" style "menu_label" size 20
                    hbox:
                        spacing 14
                        textbutton "Skip unseen" action Preference("skip", "toggle") style "menu_button"
                        textbutton "Skip after choices" action Preference("after choices", "toggle") style "menu_button"
                        textbutton "Skip transitions" action InvertSelected(Preference("transitions", "toggle")) style "menu_button"
                    text "Music source" style "menu_label" size 20
                    hbox:
                        spacing 10
                        textbutton ("CD soundtrack: " + ("On" if persistent.use_cd_music else "Off")) action [SetField(persistent, "use_cd_music", not persistent.use_cd_music), Function(mmm_reload_music)] style "menu_button"
                        textbutton "Choose folder" action Function(mmm_choose_folder) style "menu_button"
                        if persistent.cd_folder:
                            textbutton "Clear" action [SetField(persistent, "cd_folder", ""), Function(mmm_reload_music)] style "menu_button"
                    $ cd_tracks = mmm_scan_cd(persistent.cd_folder)
                    $ cd_layout = mmm_cd_layout()
                    $ cd_edition = (" - OP/ED edition" if cd_layout[1] else (" - BGM-only edition" if cd_tracks else ""))
                    text ("CD folder: %s  (%d tracks%s)" % (persistent.cd_folder or "not set", len(cd_tracks), cd_edition)) size 12 xmaximum 556
            hbox:
                spacing 12
                textbutton "Fullscreen" action Preference("display", "toggle") style "menu_button"
                textbutton "Return" action Hide("preferences") style "menu_button" activate_sound "assets/se/menu_close.ogg"


screen cd_folder_browser():
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action Hide("cd_folder_browser")
    default path = persistent.cd_folder or mmm_default_folder()

    $ folders = mmm_list_dirs(path)
    $ found = len(mmm_scan_cd(path))

    frame:
        background "#000000cc"
        xalign 0.5
        yalign 0.5
        xsize 620
        ysize 430
        padding (16, 12)
        vbox:
            spacing 6
            text "Choose the soundtrack folder" style "menu_label" size 20
            text path size 13 xmaximum 584
            text ("%d audio track(s) in this folder" % found) size 13
            viewport:
                ysize 270
                scrollbars "vertical"
                mousewheel True
                vbox:
                    spacing 1
                    textbutton ".. (up)" action SetScreenVariable("path", os.path.dirname(path) or path) style "menu_button"
                    for folder in folders:
                        textbutton folder action SetScreenVariable("path", os.path.join(path, folder)) style "menu_button"
            hbox:
                spacing 12
                textbutton "Use this folder" action [SetField(persistent, "cd_folder", path), Function(mmm_reload_music), Hide("cd_folder_browser")] style "menu_button"
                textbutton "Cancel" action Hide("cd_folder_browser") style "menu_button" activate_sound "assets/se/menu_close.ogg"


screen say(who, what):
    window:
        id "window"
        background textbox_background()
        # Fixed ADV window: never grows or moves between lines.
        xpos 28
        ypos 308
        xanchor 0.0
        yanchor 0.0
        xsize 584
        ysize 139
        padding (18, 12)
        vbox:
            spacing 2
            if who is not None:
                text who id "who" style "menu_label"
            text what id "what" style "menu_button_text" size 20


screen custom_save():
    modal True
    on "show" action [SetVariable("file_hover", -1), Function(_mmm_clear_focus)]
    use custom_file_slots("Save", "custom_save")


screen custom_load():
    modal True
    on "show" action [SetVariable("file_hover", -1), Function(_mmm_clear_focus)]
    use custom_file_slots("Load", "custom_load")


screen custom_pause():
    tag menu
    on "show" action [Play("sound", "assets/se/pause_open.ogg"), Function(_mmm_clear_focus)]
    key "game_menu" action [Play("sound", "assets/se/menu_close.ogg"), Return()]
    if nvl_active:
        add Solid("#00000099")
    # The original pause menu sits on the live scene (no dimmed backdrop) and
    # uses the same rounded message-window frame as the dialogue box, with a
    # small, tight button list just above where the textbox sits.
    frame:
        background textbox_background()
        xalign 0.5
        yanchor 1.0
        ypos 290
        xsize 220
        padding (22, 14)
        vbox:
            spacing 3
            textbutton "Save" action Show("custom_save") style "pause_button"
            textbutton "Load" action Show("custom_load") style "pause_button"
            textbutton "Quick Save" action QuickSave() style "pause_button"
            textbutton "Quick Load" action Show("pause_confirm", message="Load the quick save?", yes_action=QuickLoad(confirm=False)) style "pause_button"
            textbutton "Options" action Show("preferences") style "pause_button"
            textbutton "Controls" action Show("controls") style "pause_button"
            textbutton "Quit Game" action Show("pause_confirm", message="Quit the game?", yes_action=MainMenu(confirm=False)) style "pause_button"
            textbutton "Back" action Return() style "pause_button" activate_sound "assets/se/menu_close.ogg"


screen pause_confirm(message, yes_action):
    # The original confirmation is a small window over the pause menu.  The
    # answers use the normal menu buttons so hover/focus uses the yellow colour.
    modal True
    on "show" action Function(_mmm_clear_focus)
    zorder 50
    key "game_menu" action Hide("pause_confirm")
    frame:
        background textbox_background()
        xalign 0.5
        yanchor 0.0
        ypos 96
        xsize 220
        padding (10, 8)
        vbox:
            spacing 2
            text message style "menu_button_text" size 15 color "#d0d0d0" xalign 0.5
            textbutton "Yes" action yes_action style "pause_button" xalign 0.5
            textbutton "No" action Hide("pause_confirm") style "pause_button" xalign 0.5 activate_sound "assets/se/menu_close.ogg"


screen controls():
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action [Play("sound", "assets/se/menu_close.ogg"), Hide("controls")]
    frame:
        background textbox_background()
        xalign 0.5
        yalign 0.5
        xsize 440
        padding (26, 20)
        vbox:
            spacing 6
            text "Controls" style "menu_label"
            text "Left click / Space / Enter — advance" style "menu_button_text"
            text "Right click / Esc — pause menu" style "menu_button_text"
            text "Arrow keys — move through menus" style "menu_button_text"
            text "Ctrl (hold) — skip" style "menu_button_text"
            text "Tab — toggle skipping" style "menu_button_text"
            text "H — hide the text window" style "menu_button_text"
            text "S — screenshot" style "menu_button_text"
            text "Alt + Enter — fullscreen" style "menu_button_text"
            textbutton "Back" action Hide("controls") style "menu_button" activate_sound "assets/se/menu_close.ogg"


screen choice(items):
    # The original shows the choice list in a compact message window near the
    # bottom of the screen (the same place as the dialogue box), not a large
    # box floating above it.
    on "show" action Function(_mmm_clear_focus)
    default focused = -1
    frame:
        background choice_background()
        xalign 0.5
        yanchor 1.0
        ypos 426
        xminimum 220
        xmaximum 320
        padding (8, 5)
        vbox:
            xalign 0.5
            spacing 1
            for index, i in enumerate(items):
                button:
                    action i.action
                    xalign 0.5
                    style "choice_button"
                    hovered SetScreenVariable("focused", index)
                    unhovered SetScreenVariable("focused", -1)
                    hbox:
                        spacing 4
                        if focused == index:
                            add choice_cursor yalign 0.5
                        else:
                            null width 22
                        text i.caption:
                            style "choice_button_text"
                            color ("#ffffff" if focused == index else "#c8cce0")
                            text_align 0.5
                            yalign 0.5
                        if focused == index:
                            add choice_cursor at cursor_flipped yalign 0.5
                        else:
                            null width 22


transform menu_pattern_scroll:
    xpos absolute(-128.0)
    ypos absolute(-128.0)
    linear 5.0 xpos absolute(0.0) ypos absolute(0.0)
    repeat


screen custom_file_slots(title, me):
    key "game_menu" action [Play("sound", "assets/se/menu_close.ogg"), Hide(me)]

    $ is_save = title == "Save"
    $ pattern = "assets/images/menu/save_pattern_big.png" if is_save else "assets/images/menu/load_pattern_big.png"
    $ accent = "#c85a8c" if is_save else "#5a7cc8"
    $ detail_row = file_hover if file_hover > 0 else 1
    $ detail_slot = FileSlotName(detail_row, 8)

    # The ISO slowly scrolls the diamond lattice behind the file list.
    add pattern at menu_pattern_scroll
    text (title.upper() + " MENU"):
        xpos 34
        ypos 6
        size 24
        color "#ffffff"
        outlines [(2, "#3c4c5c", 0, 0)]
    text time.strftime("%Y.%m.%d  %H:%M"):
        xalign 0.98
        ypos 8
        size 16
        color "#ffffff"
        outlines [(2, "#3c4c5c", 0, 0)]

    frame:
        background "#1e3a3ad8"
        xpos 30
        ypos 40
        xsize 580
        ysize 150
        padding (12, 8)
        hbox:
            spacing 14
            vbox:
                xsize 340
                spacing 2
                text ("File %s" % detail_slot) style "menu_label" size 20
                if FileLoadable(detail_slot):
                    text (FileSaveName(detail_slot) or "Saved game") style "menu_button_text" size 18
                    text FileTime(detail_slot, format="%Y.%m.%d  %H:%M") style "menu_button_text" size 16 color "#c8d8d8"
                else:
                    text "NO FILE" size 28 color "#d8e4e4" xalign 0.5 yalign 0.5
            add FileScreenshot(detail_slot) xysize (190, 134) xalign 1.0

    frame:
        background "#1e3a3ad8"
        xpos 30
        ypos 200
        xsize 580
        ysize 230
        padding (12, 8)
        vbox:
            spacing 1
            for i in range(1, 9):
                $ slot = FileSlotName(i, 8)
                $ slot_action = FileSave(slot) if is_save else FileLoad(slot, confirm=False)
                button:
                    action slot_action
                    # Keep every row focusable, even when the slot is empty: the
                    # original lets the cursor move over empty files, and an empty
                    # slot's FileLoad is a no-op when activated.
                    sensitive True
                    hovered SetVariable("file_hover", i)
                    unhovered SetVariable("file_hover", -1)
                    xfill True
                    background None
                    hover_background Solid(accent + "33")
                    hbox:
                        spacing 10
                        text slot style "menu_button_text" size 16 color "#ffffff" hover_color accent xsize 34
                        if FileLoadable(slot):
                            text (FileSaveName(slot) or "Saved game") style "menu_button_text" size 16 color "#ffffff" hover_color accent xsize 350
                            text FileTime(slot, format="%y.%m.%d  %H:%M") style "menu_button_text" size 14 color "#c8d8d8" hover_color accent xalign 1.0
                        else:
                            text "NO FILE" style "menu_button_text" size 16 color "#b8c8c8" hover_color accent

    hbox:
        xalign 0.5
        yalign 0.97
        spacing 10
        textbutton "Prev" action FilePagePrevious() style "menu_button"
        textbutton "Next" action FilePageNext() style "menu_button"
        textbutton "Back" action Hide(me) style "menu_button" activate_sound "assets/se/menu_close.ogg"


# Full-screen text mode (the original game hides the ADV window for narration).
# The original shows one page of text from the top of the screen, then flips
# the page; the renderer emits one `nvl_narrator` per page after `nvl clear`.
screen nvl(dialogue, items=None):
    window:
        # The original flashes the scene behind a dark but still visible layer.
        background "#00000099"
        xfill True
        yfill True
        vbox:
            xpos 30
            ypos 44
            xsize 580
            spacing 10
            for d in dialogue:
                window:
                    id d.window_id
                    if d.who is not None:
                        text d.who:
                            id d.who_id
                            style "menu_label"
                            size 22
                    text d.what:
                        id d.what_id
                        style "menu_button_text"
                        size 20
                        line_spacing 7
                        kerning 2
                        color "#f2f2f2"
                        outlines [(2, "#00000099", 0, 2)]
        # Advance marker (the original shows a small icon bottom-right).
        add adv_cursor_ctc:
            xalign 0.97
            yalign 0.94
        if items:
            vbox:
                xalign 0.5
                yalign 0.95
                spacing 4
                for i in items:
                    textbutton i.caption action i.action style "menu_button"


# Quit / overwrite / other confirmations (config.confirm_screen uses this).
screen confirm(message, yes_action, no_action):
    modal True
    on "show" action Function(_mmm_clear_focus)
    key "game_menu" action no_action
    zorder 200
    add "menu_bg"
    frame:
        background "#000000dd"
        xalign 0.5
        yalign 0.5
        xsize 420
        ysize 170
        padding (20, 16)
        vbox:
            spacing 12
            text message style "menu_label"
            hbox:
                spacing 20
                textbutton "Yes" action yes_action style "menu_button"
                textbutton "No" action no_action style "menu_button" activate_sound "assets/se/menu_close.ogg"
    key "game_menu" action no_action
