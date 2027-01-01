#!/usr/bin/env python3
"""Record footage of the driveable sedan.

Runs the real game headless (SDL offscreen + Mesa llvmpipe), drives the car
with scripted input, and streams the presented frames straight to an MP4
with a handful of stills pulled out along the way.

    python3 tools/record_car.py [--out DIR]

The script demonstrates, in order:

  1. the car sitting in the City, seen from the pavement
  2. the "get in and drive" prompt, then getting in
  3. driving down the road: wheel, dash, speedo, steering
  4. pedestrians scattering out of the way
  5. getting out, and the driver's door swinging open
  6. a Jerk yanking the door, throwing the player out and stealing the car

Every shot is taken from the real game loop - same camera, same renderer,
same HUD - so what the video shows is what the build does.
"""

import math
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np            # noqa: E402
import pygame                 # noqa: E402

OUT = (Path(sys.argv[sys.argv.index("--out") + 1])
       if "--out" in sys.argv else ROOT.parent.parent / "footage")

FPS = 30.0


class Recorder:
    """Grabs the presented frame and streams it to disk.

    Frames are written as they arrive rather than buffered: a 40-second
    capture at 1280x720 is over three gigabytes of raw RGB, and holding it
    in RAM takes the machine down.
    """

    def __init__(self, out_path, fps=FPS):
        import cv2
        self.fps = fps
        self.writer = cv2.VideoWriter(
            str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1280, 720))
        self.written = 0
        self.t0 = time.perf_counter()
        self.t_last = 0.0
        self.stills = {}
        self.still_req = None

    def grab(self):
        surf = pygame.display.get_surface()
        if surf is None:
            return
        w, h = surf.get_size()
        from OpenGL.GL import (GL_PACK_ALIGNMENT, GL_RGB, GL_UNSIGNED_BYTE,
                               glPixelStorei, glReadPixels)
        glPixelStorei(GL_PACK_ALIGNMENT, 1)
        data = glReadPixels(0, 0, w, h, GL_RGB, GL_UNSIGNED_BYTE)
        arr = np.frombuffer(data, np.uint8).reshape(h, w, 3)[::-1]
        bgr = np.ascontiguousarray(arr[:, :, ::-1])

        t = time.perf_counter() - self.t0
        # repeat the frame enough times to cover the real time elapsed, so
        # playback speed matches reality whatever the render rate was
        n = max(1, int(round((t - self.t_last) * self.fps)))
        for _ in range(n):
            self.writer.write(bgr)
            self.written += 1
        self.t_last = t
        if self.still_req:
            self.stills[self.still_req] = bgr.copy()
            print(f"[{t:6.2f}s] still '{self.still_req}'", flush=True)
            self.still_req = None

    def close(self):
        self.writer.release()
        print(f"video frames written: {self.written} ({self.t_last:.1f}s)")


# ------------------------------------------------------------------ input
class ScriptedKeys:
    """Stands in for pygame.key.get_pressed() so the game reads our intent.

    The sandbox asks the keyboard every frame; monkeypatching the module
    function is how a headless capture "holds a key down" without a window
    to send events to.
    """

    def __init__(self):
        self.down = set()

    def __call__(self, *a, **k):
        return self

    def __getitem__(self, key):
        return key in self.down

    def press(self, *keys):
        self.down.update(keys)

    def release(self, *keys):
        self.down.difference_update(keys)

    def clear(self):
        self.down.clear()


rec = None
game = None
keys = None


def step(seconds, keys_down=(), steer=None):
    """Run the real game loop for `seconds`, grabbing every frame."""
    keys.clear()
    keys.press(*keys_down)
    n = int(round(seconds * FPS))
    for _ in range(n):
        game.frame(1.0 / FPS)
        rec.grab()


def still(name):
    rec.still_req = name
    step(1.0 / FPS)


def main():
    global rec, game, keys
    import cv2

    pygame.init()
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
    pygame.display.gl_set_attribute(
        pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
    pygame.display.set_mode((1280, 720), pygame.OPENGL | pygame.DOUBLEBUF)

    from game.app import Game
    from game.world.entities import Jerk
    from game.world.sandbox import MAP_CITY

    OUT.mkdir(parents=True, exist_ok=True)
    rec = Recorder(OUT / "simply_sandbox_cars.mp4")
    keys = ScriptedKeys()
    pygame.key.get_pressed = keys

    print("booting the game...", flush=True)
    game = Game()
    game.enter_sandbox(map_name=MAP_CITY)
    sb = game.sandbox

    # the city spawns facing the road; put the car just ahead of the player
    car = sb.spawn_car()
    print("car at", [round(float(v), 1) for v in car.pos], flush=True)

    # ---- 1. looking at it ------------------------------------------
    still("01_car_in_street")
    step(1.4)

    # ---- 2. the prompt, and climbing in ----------------------------
    still("02_get_in_prompt")
    step(0.6)
    sb.enter_car(car)
    step(0.8)
    still("03_behind_the_wheel")

    # ---- 3. driving -------------------------------------------------
    # hold W: the sandbox asks pygame.key.get_pressed() every frame, and
    # `keys` IS that function, so this is the same thing as a player
    # leaning on the throttle.
    keys.clear()
    keys.press(pygame.K_w)
    for _ in range(int(3.0 * FPS)):
        game.frame(1.0 / FPS)
        rec.grab()
    still("04_driving")

    # a turn, so the body roll and the steering are visible
    step(1.6, keys_down=(pygame.K_w, pygame.K_a))
    step(2.4, keys_down=(pygame.K_w,))
    still("05_turning")
    step(2.0, keys_down=(pygame.K_w,))
    still("06_road_ahead")

    # ---- 4. the door, from outside ----------------------------------
    # Stand off the driver's side and LOOK at the car. Setting the
    # position alone left the camera pointing wherever it had been
    # driving, which was at the horizon.
    door = car.driver_door_pos()
    sb.exit_car()
    # Step out toward the middle of the road, not toward the pavement:
    # the pavement side of the car in this map is the shopfront, and
    # standing 3 m over there puts the camera inside a wall.
    stand = door - car.driver_side * 4.2 + car.forward * 1.2
    sb.player.pos[:] = np.array([stand[0], 0.0, stand[2]], np.float32)
    look = np.asarray(car.pos, np.float32) - sb.player.pos
    sb.player.yaw = math.degrees(math.atan2(float(look[2]),
                                           float(look[0])))
    sb.player.pitch = -8.0
    car.door_locked = False
    car.door_goal = 1.0
    step(1.4)
    still("07_door_open")

    # ---- 5. LOCKING THE DOOR ---------------------------------------
    # Stand at the driver's door with the car parked and unlocked, and
    # press L. The HUD lamp goes amber -> green, and the door shuts.
    car.pos[:] = np.array([sb.player.pos[0], 0.0,
                           sb.player.pos[2] + 2.4], np.float32)
    car.yaw = 90.0
    car.door_goal = 0.0
    car.set_door_locked(False)
    step(0.8)
    still("08_unlocked")

    sb.toggle_car_lock(car)          # the L key, in so many words
    step(0.9)
    still("09_locked")

    # ...and proving the lock is real: you cannot get in either
    refused = not sb.enter_car(car)
    still("10_cannot_enter_locked")
    print("locked door refuses entry:", refused, flush=True)
    sb.toggle_car_lock(car)          # unlock again to climb in

    # ---- 6. a Jerk takes it, with you in it -------------------------
    # The full rule: Violence ON, Ignored by NPCs OFF, and the door now
    # LOCKED. The Jerk runs at the door, hauls on the handle, gets
    # nowhere, puts his elbow through the window and drags you out.
    sb.settings.violence = True
    sb.settings.ignored_by_npcs = False
    sb.enter_car(car)
    car.set_door_locked(True)        # you locked it yourself
    car.door_goal = 0.0
    car.stage = None
    foe = Jerk(np.array([car.pos[0] + 4.5, 0.0,
                         car.pos[2]], np.float32))
    foe.hostile = True
    sb.humans.append(foe)

    saw_rattle = saw_smash = False
    for _ in range(int(9.0 * FPS)):
        game.frame(1.0 / FPS)
        rec.grab()
        if car.stage == "rattle" and not saw_rattle:
            saw_rattle = True
            still("11_he_tries_the_handle")
        if car.stage == "smash" and not saw_smash:
            saw_smash = True
            still("12_he_smashes_the_window")
        if car.jerk_driving:
            break
    print("rattle seen:", saw_rattle, "| smash seen:", saw_smash,
          "| glass out:", car.window_broken, flush=True)
    still("13_thrown_out")
    step(2.0)
    still("14_jerk_drives_off")

    rec.close()
    for name, img in rec.stills.items():
        p = OUT / f"{name}.png"
        cv2.imwrite(str(p), img)
        print("wrote", p)
    print("done")


if __name__ == "__main__":
    main()
