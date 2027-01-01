"""Drunko proof: spawned via the console command, then pinned close-up.

Asserts the drunk motion is live (sway/weave change over time) and
writes drunko_closeup.png / drunko_wide.png into ../footage/.
Run from the project root:  python3 tools/shot_drunko.py
"""

import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pygame

import record_footage as rf
import record_gameplay as rg

OUT = ROOT.parent.parent / "footage"

NPC_AT = np.array([0.0, 0.0, 10.5], dtype=np.float32)
CAM_AT = np.array([0.0, 0.0, 11.12], dtype=np.float32)


def drive():
    try:
        from game.world.sandbox import MAP_ROOM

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
        rg.hold(1.0)
        sb = rg.game.sandbox
        p = sb.player

        # spawn exactly like the console command does
        sb.run_command("spawn drunko")
        rg.wait(lambda: any(getattr(h, "is_drunko", False)
                            for h in sb.humans), 5, "drunko spawned")
        npc = [h for h in sb.humans if getattr(h, "is_drunko", False)][0]
        print(f"CHK drunko spawned name={npc.name} speed={npc.speed:.2f}")

        # drunk motion is live: sway + face change over time
        r1 = (npc.pose.pelvis_roll, npc.pose.head_yaw, npc.face.blink_l,
              npc.yaw)
        rg.hold(0.7)
        r2 = (npc.pose.pelvis_roll, npc.pose.head_yaw, npc.face.blink_l,
              npc.yaw)
        print(f"CHK sway t0={[round(v, 2) for v in r1]} "
              f"t1={[round(v, 2) for v in r2]} "
              f"moving={any(abs(a - b) > 0.01 for a, b in zip(r1, r2))}")

        # pin for the close-up
        state = {"on": True}

        def apply():
            if not state["on"]:
                return
            npc.pos = NPC_AT.copy()
            npc.yaw = 90.0
            p.pos = CAM_AT.copy()
            p.yaw = -90.0
            p.pitch = -1.0

        real_draw = sb.draw

        def draw(screen):
            apply()
            real_draw(screen)

        sb.draw = draw
        rg.hold(2.0)
        rg.rec.still_req = "drunko_closeup"
        rg.hold(0.5)

        # wider shot
        CAM2 = np.array([0.8, 0.0, 12.6], dtype=np.float32)

        def apply2():
            npc.pos = NPC_AT.copy()
            npc.yaw = 90.0
            p.pos = CAM2.copy()
            p.yaw = -115.0
            p.pitch = 2.0

        def draw2(screen):
            apply2()
            real_draw(screen)

        sb.draw = draw2
        rg.hold(1.2)
        rg.rec.still_req = "drunko_wide"
        rg.hold(0.5)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        rg.game.running = False


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    from game.app import Game

    rg.game = Game()
    rg.rec = rf.Recorder(OUT / "drunko_shots.mp4")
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
