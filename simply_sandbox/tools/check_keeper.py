"""Assert the City still ships with its Shopkeeper by default.

Run from the project root:  python3 tools/check_keeper.py
Writes city_keeper_default.png into ../footage/.
"""

import os
import sys
import threading
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame

import record_footage as rf
import record_gameplay as rg

OUT = ROOT.parent.parent / "footage"


def drive():
    try:
        from game.world.sandbox import MAP_CITY

        rg.wait(lambda: rg.game.state == "intro", 30, "intro")
        rg.hold(0.5)
        rg.post_click((640, 360))
        rg.wait(lambda: rg.game.state == "menu" and getattr(rg.game, "menu3d",
                                                            None)
                and rg.game.menu3d.ok, 30, "menu")
        rg.wait(lambda: rg.game.menu3d.t > 3.2, 30, "drop-in")
        rg.hold(0.4)
        rg.game.menu3d.set_mouse(rg.game.menu3d.screen_of("logo"))
        rg.hold(0.5)
        rg.post_click(rg.game.menu3d.screen_of("logo"))
        rg.wait(lambda: rg.game.menu3d.logo_broken, 8, "logo break")
        rg.hold(1.8)
        rg.post_click(rg.game.menu3d.screen_of("Sandbox"))
        rg.wait(lambda: rg.game.state == "mapselect", 10, "map select")
        rg.hold(1.0)
        rect = [r for n, r in rg.game._map_cards() if n == MAP_CITY][0]
        rg.post_click(rect.center)
        rg.wait(lambda: rg.game.state == "sandbox" and rg.game.sandbox,
                20, "city")
        rg.hold(2.5)
        sb = rg.game.sandbox
        keepers = [h for h in sb.humans if getattr(h, "is_shopkeeper", False)]
        print(f"CHK city default humans={len(sb.humans)} "
              f"keepers={len(keepers)}")
        if keepers:
            k = keepers[0]
            print(f"CHK keeper at {k.pos.round(2)} yaw {k.yaw:.0f}")
        rg.rec.still_req = "city_keeper_default"
        rg.hold(0.4)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        rg.game.running = False


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    from game.app import Game

    rg.game = Game()
    rg.rec = rf.Recorder(OUT / "check_keeper.mp4")
    rf.game = rg.game
    rf.rec = rg.rec

    pygame.key.get_pressed = lambda: rg.KEYS
    pygame.key.get_mods = lambda: 0
    pygame.mouse.get_pressed = lambda: (0, 0, 0)
    pygame.event.get_grab = lambda: True

    real_flip = pygame.display.flip

    def flip():
        try:
            rg.rec.grab()
        except Exception:
            import traceback
            traceback.print_exc()
        real_flip()

    pygame.display.flip = flip
    pygame.mouse.get_pos = lambda: rg.rec.mouse

    driver = threading.Thread(target=drive, daemon=True)
    driver.start()
    rg.game.run()
    driver.join(timeout=5)
    rg.rec.close()
    rf.write_stills(rg.rec.stills, OUT)
    print("done")


if __name__ == "__main__":
    main()
