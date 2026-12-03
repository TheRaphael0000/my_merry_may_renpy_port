# Entry point for the My Merry May core-gameplay port.

# The script VM's 16-bit variables (HensuuSet/Jnequ/...), shared across scenes.
default gv = {}

# Show the custom main menu (screen defined in screens.rpy) before the game.
label main_menu:
    call screen main_menu
    return

# KID publisher logo, shown once at boot.  Ren'Py runs this before the main
# menu and before config.main_menu_music starts, so the splash is silent; the
# 3 s pause ends early on any click/key press.
label splashscreen:
    scene black
    show kid_logo at splash_in
    $ renpy.pause(3.0)
    hide kid_logo
    return

label start:
    # Drop the main-menu theme; the scene plays its own BGM.
    stop music fadeout 0.5
    jump o0p0b00
