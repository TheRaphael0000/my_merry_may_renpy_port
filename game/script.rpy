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

# Route ending: the script VM's Eos with a non-zero operand.  The original
# plays the CD-XA ending song over the staff roll; the staff text is not in the
# ISO, so the port shows the KID logo over the song and waits for a click.
label mmm_ending:
    stop sound
    stop music fadeout 1.0
    scene black with Dissolve(1.2)
    $ renpy.pause(0.5, hard=True)
    play music "assets/bgm/ed_song.ogg" fadein 1.0
    show kid_logo at truecenter with Dissolve(2.0)
    $ persistent.game_cleared = True
    $ renpy.save_persistent()
    $ renpy.pause()
    hide kid_logo with Dissolve(1.0)
    stop music fadeout 3.0
    return

label start:
    # Drop the main-menu theme; the scene plays its own BGM.
    stop music fadeout 0.5
    jump o0p0b00
