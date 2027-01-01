"""Capture the Dogpoop preset selector and its quarter-resolution gameplay."""
import os, sys, threading
from pathlib import Path
os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import pygame
import record_footage as rf
import record_gameplay as rg
OUT = ROOT.parent / "footage_04"

def drive():
    try:
        from game.app import SETTINGS
        from game.settings import DOGPOOP, MENU_3D
        from game.world.sandbox import MAP_CITY
        rg.wait(lambda: rg.game.state == "intro", 30, "intro")
        rg.game.settings.level = DOGPOOP
        rg.game.settings.menu_style = MENU_3D
        rg.game.settings.save()
        rg.hold(.4); rg.post_click((640,360))
        rg.wait(lambda: rg.game.state == "menu" and rg.game.menu3d and rg.game.menu3d.ok, 30, "menu")
        rg.wait(lambda: rg.game.menu3d.t > 3.2, 30, "menu settled")
        rg.game.state = SETTINGS
        rg.hold(1.0); rg.rec.still_req = "dogpoop_preset_selected"; rg.hold(.4)
        # Context changes must happen on the game thread: switch to map select
        # and post the same click a player would make.
        from game.app import MAPSELECT
        rg.game.state = MAPSELECT
        rg.hold(.3)
        rect = [r for n, r in rg.game._map_cards() if n == MAP_CITY][0]
        rg.post_click(rect.center)
        rg.wait(lambda: rg.game.state == "sandbox" and rg.game.sandbox, 25, "city")
        rg.hold(2.0)
        sb = rg.game.sandbox
        sb.notify("Graphics: DOGPOOP — 25% render scale")
        rg.rec.still_req = "dogpoop_gameplay_city"; rg.hold(.6)
        rg.game.pause_sandbox(); rg.hold(.4)
        rg.game.pause.page = "settings"
        rg.rec.still_req = "dogpoop_in_game_toggled"; rg.hold(.5)
    except Exception:
        import traceback; traceback.print_exc()
    finally:
        rg.game.running = False

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    from game.app import Game
    rg.game=Game(); rg.rec=rf.Recorder(OUT/'dogpoop_proof.mp4'); rf.game=rg.game; rf.rec=rg.rec
    pygame.key.get_pressed=lambda: rg.KEYS; pygame.key.get_mods=lambda:0
    pygame.mouse.get_pressed=lambda:(0,0,0); pygame.event.get_grab=lambda:True
    real=pygame.display.flip
    def flip():
        rg.rec.grab(); real()
    pygame.display.flip=flip; pygame.mouse.get_pos=lambda:rg.rec.mouse
    t=threading.Thread(target=drive,daemon=True); t.start(); rg.game.run(); t.join(5)
    rg.rec.close(); rg.rec.stills.pop('_probe',None); rf.write_stills(rg.rec.stills,OUT)
if __name__=='__main__': main()
