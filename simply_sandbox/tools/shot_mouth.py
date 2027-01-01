"""Face close-ups of an NPC: closed mouth, half open, wide open.

Proves the new mouth interior (cavity + teeth + tongue) reads correctly
behind the lips, and that a closed mouth looks unchanged. Drives the
game headlessly (same recipe as shot_punch.py), spawns a Normal Person
via the game's own spawn_human(), pins NPC and camera to fixed world
spots and overrides the NPC's FacePose right before each draw.

Framing notes learned the hard way:
- The fixed light L=(0.45,0.85,0.32) lights a +Z-facing face; the NPC
  must therefore stand SOUTH of the camera and look north (yaw 90).
- Adults spawn with random stature, so the mouth line's screen height
  varies: a probe still is taken first, the mouth cavity is located in
  it, and the camera pitch is corrected before the real shots.
- At this range the player/NPC capsules overlap and the physics pushes
  the player away, so BOTH are re-pinned after every update, inside a
  wrapper around sandbox.draw.

Run from the project root:  python3 tools/shot_mouth.py
Writes npc_mouth_closed / _half / _open .png into ../footage/.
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

import numpy as np
import pygame

import record_footage as rf
import record_gameplay as rg

OUT = ROOT.parent.parent / "footage"

DIST = 0.62                      # camera-to-NPC distance, metres
NPC_AT = np.array([0.0, 0.0, 10.5], dtype=np.float32)
CAM_AT = np.array([0.0, 0.0, 11.12], dtype=np.float32)
PX_PER_DEG = 8.0                 # vertical, at this distance (measured)
TARGET = {"open": 0.0}           # live mouth_open for the current shot
PITCH = {"v": 0.0}


def drive():
    try:
        from game.world.sandbox import MAP_ROOM
        from game.world.face import FacePose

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
        rg.hold(1.0)

        sb = rg.game.sandbox
        p = sb.player
        # the map comes pre-populated - sweep the wanderers out of frame
        sb.humans.clear()
        # NPC south of the camera, facing north (+Z) into the key light.
        npc = sb.spawn_human(NPC_AT.copy())
        rg.wait(lambda: npc in sb.humans, 5, "npc spawned")
        rg.hold(3.0)              # let the spawn-in play out

        def apply():
            """Pin NPC and camera; neutral face, one knob: mouth_open."""
            npc.pos = NPC_AT.copy()
            npc.yaw = 90.0               # face +Z: at the camera, lit
            fp = FacePose()
            fp.mouth_open = TARGET["open"]
            npc.face = fp
            p.pos = CAM_AT.copy()
            p.yaw = -90.0                # look toward -Z, at the face
            p.pitch = PITCH["v"]

        real_draw = sb.draw

        def draw(screen):
            apply()
            real_draw(screen)

        sb.draw = draw

        # ---- auto-framing probe: find the open mouth, centre it ---------
        TARGET["open"] = 1.0
        rg.hold(1.2)
        rg.rec.still_req = "probe"
        rg.hold(0.6)
        probe = rg.rec.stills.get("probe")
        if probe is not None:
            img = probe.astype(np.int32)
            b, g, r = img[..., 0], img[..., 1], img[..., 2]
            cavity = ((np.maximum(np.maximum(r, g), b) < 70)
                      & (r - g > 6))
            if cavity.sum() > 40:
                cy = float(np.nonzero(cavity)[0].mean())
                PITCH["v"] -= (cy - 380.0) / PX_PER_DEG
                print(f"DBG probe: cavity cy={cy:.0f} -> pitch "
                      f"{PITCH['v']:.2f}")
            else:
                print("DBG probe: cavity not found, keeping pitch 0")
        rg.hold(0.8)

        # ---- three expressions -------------------------------------------
        for name, op in (("npc_mouth_closed", 0.0),
                         ("npc_mouth_half", 0.5),
                         ("npc_mouth_open", 1.0)):
            TARGET["open"] = op
            rg.hold(1.0)
            rg.rec.still_req = name
            rg.hold(0.5)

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
    rg.rec = rf.Recorder(OUT / "npc_mouth_shots.mp4")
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
    stills = {k: v for k, v in rg.rec.stills.items() if k != "probe"}
    rf.write_stills(stills, OUT)
    print("done")


if __name__ == "__main__":
    main()
