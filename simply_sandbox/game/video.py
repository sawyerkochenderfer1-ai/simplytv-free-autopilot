"""Minimal video playback for the intro sequence.

pygame has no built-in video decoder, so frames are pulled with OpenCV and
converted to pygame Surfaces. Playback is driven by the wall clock rather than
by frame count, so the video keeps correct timing even if the game loop
stutters - it simply drops frames instead of playing in slow motion.

Audio is intentionally NOT taken from the video: the main menu music starts
when the intro starts and continues straight into the menu, so the intro is
rendered silent over that soundtrack.
"""

import time

import numpy as np
import pygame

try:
    import cv2
except ImportError:                                    # pragma: no cover
    cv2 = None


class VideoPlayer:
    """Plays a video file to a pygame surface, letterboxed and centred."""

    def __init__(self, path, screen_size, max_width=1280):
        self.path = str(path)
        self.max_width = max_width
        self.screen_size = screen_size
        self.cap = None
        self.fps = 30.0
        self.frame_count = 0
        self.duration = 0.0
        self.finished = False
        self._start = None
        self._next_index = 0
        self._surface = None
        self._dest = (0, 0)
        self._scaled_size = screen_size
        self._blit_size = screen_size
        self.frames_shown = 0
        self.frames_dropped = 0

        if cv2 is None:
            self.finished = True
            return

        cap = cv2.VideoCapture(self.path)
        if not cap.isOpened():
            self.finished = True
            return

        self.cap = cap
        self.fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        self.duration = self.frame_count / self.fps if self.fps else 0.0

        vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        sw, sh = screen_size
        if vw and vh:
            scale = min(sw / vw, sh / vh)          # letterbox, keep aspect
            tw = max(1, int(vw * scale))
            th = max(1, int(vh * scale))
            # Decoding 1080p and rescaling every frame is the single most
            # expensive thing the intro does. Cap the working resolution so a
            # CPU-only machine can keep up; the result is still full-screen
            # because pygame stretches the smaller surface for free.
            if tw > self.max_width:
                k = self.max_width / tw
                tw, th = int(tw * k), int(th * k)
            self._scaled_size = (tw, th)
            self._blit_size = (max(1, int(vw * scale)), max(1, int(vh * scale)))
            self._dest = ((sw - self._blit_size[0]) // 2,
                          (sh - self._blit_size[1]) // 2)

    # ------------------------------------------------------------------ #
    @property
    def available(self):
        return self.cap is not None and not self.finished

    def start(self):
        self._start = time.perf_counter()

    def _read_surface(self):
        ok, frame = self.cap.read()
        if not ok:
            return None
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        # INTER_LINEAR, not INTER_AREA: measured on this project's 1080p60
        # intro, INTER_AREA costs ~15 ms/frame versus ~8 ms for INTER_LINEAR.
        # At 60 fps the whole budget is 16.7 ms, so INTER_AREA alone made the
        # video stutter on machines without a GPU.
        frame = cv2.resize(frame, self._scaled_size,
                           interpolation=cv2.INTER_LINEAR)

        # OpenCV hands back a row-major (height, width, 3) array, which is
        # exactly the byte layout pygame.image.frombuffer expects - it just
        # wants the dimensions given as (width, height).
        #
        # Do NOT transpose the array here. Swapping axes yields a
        # non-contiguous view whose .tobytes() interleaves the rows, which
        # shreds the picture into diagonal scanlines.
        if not frame.flags["C_CONTIGUOUS"]:
            frame = np.ascontiguousarray(frame)
        return pygame.image.frombuffer(frame.tobytes(), self._scaled_size, "RGB")

    def update(self):
        """Advance to whichever frame the clock says we should be on."""
        if not self.available:
            return
        if self._start is None:
            self.start()

        elapsed = time.perf_counter() - self._start
        target = int(elapsed * self.fps)

        if self.frame_count and target >= self.frame_count:
            self.finished = True
            return

        # Decode forward, dropping frames if we fell behind. Frames we are
        # already too late for are grabbed but never colour-converted or
        # scaled, which is far cheaper than fully decoding a frame we would
        # immediately throw away.
        behind = target - self._next_index
        while self._next_index < target:
            if not self.cap.grab():
                self.finished = True
                return
            self._next_index += 1
            self.frames_dropped += 1

        if self._next_index <= target:
            surf = self._read_surface()
            if surf is None:
                self.finished = True
                return
            self._surface = surf
            self._next_index += 1
            self.frames_shown += 1

    def draw(self, screen):
        screen.fill((0, 0, 0))
        if self._surface is None:
            return
        surf = self._surface
        if self._scaled_size != self._blit_size:
            # cheap stretch back up to the letterbox rectangle
            surf = pygame.transform.scale(surf, self._blit_size)
        screen.blit(surf, self._dest)

    def close(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None
