"""Grab the money shot: the player mid-punch, gloved fist extended.

Drives the game headlessly (same recipe as record_gameplay.py): menu ->
Gray Room -> spawn a Jerk from the Tab menu -> let it close in -> throw
punches with V and grab frames at four points through the swing.

Run from the project root:  python3 tools/shot_punch.py
Writes player_punch_1..4.png into ../footage/ (keep the best).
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
        from game.world.sandbox import MAP_ROOM

        # ---- to the sandbox ---------------------------------------------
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
        rect = [r for n, r in rg.game._map_cards() if n == MAP_ROOM][0]
        rg.post_click(rect.center)
        rg.wait(lambda: rg.game.state == "sandbox" and rg.game.sandbox,
                20, "sandbox")

        # the shoot needs a victim who walks right up to us and stays
        # there: a Jerk with violence on. Invincibility keeps us standing
        # through the session so the framing never changes.
        s = rg.game.settings
        s.invincibility = True
        s.save()
        rg.hold(0.8)
        rg.spawn_jerk_via_menu()
        rg.rec.still_req = None

        def victim_close():
            sb = rg.game.sandbox
            return any(h.alive and float(((h.pos - sb.player.pos) ** 2)
                                         .sum() ** 0.5) < 1.30
                       for h in sb.humans)

        rg.wait(victim_close, 15, "victim in reach")
        rg.hold(0.35)

        # ---- four swings, four grab points through the arc ---------------
        for i, delay in enumerate((0.08, 0.12, 0.16, 0.20), start=1):
            rg.wait(lambda: rg.game.sandbox.punch_t <= 0.0, 3, "ready")
            rg.hold(0.25)
            rg.post_key(pygame.K_v)
            rg.hold(delay)
            rg.rec.still_req = f"player_punch_{i}"
            rg.hold(0.6)
        rg.hold(0.8)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        rg.game.running = False


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    from game.app import Game

    rg.game = Game()
    rg.rec = rf.Recorder(OUT / "player_punch_shots.mp4")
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
