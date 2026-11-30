# Simple custom menus for the My Merry May port.
#
# Deliberately not a recreation of the original game's menu system: just a
# title screen and a load/save menu using an ISO backdrop (A000\A013, the
# engine's pastel menu art) and Ren'Py's file-slot actions.

define config.thumbnail_width = 160
define config.thumbnail_height = 120

init 999 python:
    # Enter the save screen on right-click / Escape.
    _game_menu_screen = "custom_save"

image menu_bg = "assets/images/menu/menu_bg.png"

style menu_label is text:
    size 26
    color "#ffffff"
    outlines [(2, "#000000", 0, 0)]

style menu_button is button:
    padding (10, 3)

style menu_button_text is button_text:
    size 20
    color "#ffffff"
    hover_color "#ffdd88"
    outlines [(2, "#000000", 0, 0)]


screen main_menu():
    tag menu
    add "menu_bg"
    frame:
        background "#00000099"
        xalign 0.5
        yalign 0.72
        padding (28, 18)
        vbox:
            spacing 6
            textbutton "New Game" action Start() style "menu_button"
            textbutton "Chapter Select" action ShowMenu("chapter_select") style "menu_button"
            textbutton "Load" action ShowMenu("custom_load") style "menu_button"
            textbutton "Quit" action Quit(confirm=False) style "menu_button"


screen chapter_select():
    tag menu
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
            viewport:
                ysize 350
                scrollbars "vertical"
                mousewheel True
                vbox:
                    spacing 2
                    for label, title in CHAPTERS:
                        textbutton f"{label}  {title}" action Start(label) style "menu_button"
            textbutton "Return" action Return() style "menu_button"


screen custom_save():
    tag menu
    use custom_file_slots("Save")

screen custom_load():
    tag menu
    use custom_file_slots("Load")


screen custom_file_slots(title):
    tag menu
    add "menu_bg"
    frame:
        background "#000000cc"
        xalign 0.5
        yalign 0.5
        xsize 600
        ysize 420
        padding (16, 12)
        vbox:
            spacing 8
            hbox:
                spacing 12
                text title style "menu_label"
                textbutton "Prev" action FilePagePrevious() style "menu_button"
                textbutton "Next" action FilePageNext() style "menu_button"
            grid 3 3:
                spacing 8
                for i in range(1, 10):
                    button:
                        action FileAction(i)
                        vbox:
                            add FileScreenshot(i) xysize (160, 120)
                            text FileTime(i, format="%m-%d %H:%M", empty="empty"):
                                style "menu_button_text"
                                size 12
            textbutton "Return" action Return() style "menu_button"


# Full-screen text mode (the original game hides the ADV window for narration).
screen nvl(dialogue, items=None):
    window:
        background "#000000cc"
        xfill True
        yfill True
        vbox:
            xalign 0.5
            yalign 0.5
            xsize 600
            spacing 10
            for d in dialogue:
                window:
                    id d.window_id
                    if d.who is not None:
                        text d.who:
                            id d.who_id
                            style "menu_label"
                    text d.what:
                        id d.what_id
                        style "menu_button_text"
                        size 22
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
                textbutton "No" action no_action style "menu_button"
    key "game_menu" action no_action
