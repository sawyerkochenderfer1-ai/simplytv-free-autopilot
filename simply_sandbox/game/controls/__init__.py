"""Shared control definitions.

Both the game and the Controls menu read from here, so a key can never be
documented differently from the way it is bound - the menu is generated from
the same table the input layer is driven by.
"""

from .bindings import (BINDINGS, PAD_GLYPH, PAD_NAME, PAGES, VERBS,
                       binding_for, glyphs_for, key_text_for)
from .gamepad import GamePad, PadState

__all__ = ["BINDINGS", "PAD_GLYPH", "PAD_NAME", "PAGES", "VERBS",
           "binding_for", "glyphs_for", "key_text_for", "GamePad", "PadState"]
