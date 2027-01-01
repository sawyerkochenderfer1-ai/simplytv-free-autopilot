"""Main menu music.

Starts when the intro video begins and keeps playing straight through into the
title screen and menu, looping forever if the track ends.

Everything degrades gracefully: if there is no audio device (headless machine,
CI, no speakers) or the mp3 is missing, the game still runs in silence.
"""

import pygame

from . import config


class MusicPlayer:
    def __init__(self):
        self.ready = False
        self.playing = False
        self.reason = ""

    def init(self):
        """Open the mixer. Safe to call even with no sound hardware."""
        try:
            pygame.mixer.pre_init(44100, -16, 2, 512)
            pygame.mixer.init()
            self.ready = True
        except pygame.error as exc:
            self.reason = f"no audio device ({exc})"
        return self.ready

    def start(self):
        """Begin the menu music, looping indefinitely."""
        if self.playing:
            return
        if not self.ready:
            return
        if not config.MUSIC_FILE.exists():
            self.reason = f"missing {config.MUSIC_FILE.name}"
            return
        try:
            pygame.mixer.music.load(str(config.MUSIC_FILE))
            pygame.mixer.music.set_volume(config.MUSIC_VOLUME)
            # loops=-1 repeats forever, so the track restarts when it ends
            pygame.mixer.music.play(loops=-1, fade_ms=config.MUSIC_FADE_IN_MS)
            self.playing = True
        except pygame.error as exc:
            self.reason = f"could not play music ({exc})"

    def ensure_looping(self):
        """Safety net: restart playback if the stream ever stops.

        music.play(loops=-1) already loops, but some SDL/codec combinations
        drop out at the end of an mp3. This keeps the menu from going silent.
        """
        if not (self.ready and self.playing):
            return
        if not pygame.mixer.music.get_busy():
            try:
                pygame.mixer.music.play(loops=-1)
            except pygame.error:
                pass

    def stop(self):
        if self.ready and self.playing:
            pygame.mixer.music.fadeout(400)
            self.playing = False
