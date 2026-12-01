# Entry point for the My Merry May core-gameplay port.

# The script VM's 16-bit variables (HensuuSet/Jnequ/...), shared across scenes.
default gv = {}

# Show the custom main menu (screen defined in screens.rpy) before the game.
label main_menu:
    call screen main_menu
    return

label start:
    # Drop the main-menu theme; the scene plays its own BGM.
    stop music fadeout 0.5
    jump o0p0b00
