# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

RESET = "\033[0m"
DEFAULT = "white"
THEMES = {
    "white": {"accent": (255, 255, 255), "muted": (200, 200, 200), "dim": (140, 140, 140)},
    "ocean": {"accent": (125, 211, 252), "muted": (203, 213, 225), "dim": (148, 163, 184)},
    "forest": {"accent": (134, 239, 172), "muted": (203, 220, 200), "dim": (148, 170, 148)},
    "sunset": {"accent": (253, 186, 116), "muted": (231, 214, 198), "dim": (184, 169, 154)},
    "purple": {"accent": (216, 180, 254), "muted": (226, 217, 240), "dim": (169, 155, 189)},
    "amber": {"accent": (252, 211, 77), "muted": (229, 220, 190), "dim": (166, 154, 123)},
}


def _color(rgb):
    return "\033[38;2;" + str(rgb[0]) + ";" + str(rgb[1]) + ";" + str(rgb[2]) + "m"


def names():
    return list(THEMES)


def use(name):
    global WHITE, MUTED, DIM
    palette = THEMES.get(name) or THEMES[DEFAULT]
    WHITE = _color(palette["accent"])
    MUTED = _color(palette["muted"])
    DIM = _color(palette["dim"])


WHITE = MUTED = DIM = ""
use(DEFAULT)
