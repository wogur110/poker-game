"""Colors, fonts and shared drawing helpers."""
from __future__ import annotations

import pygame

W, H = 1280, 800

# palette
BG = (16, 20, 28)
BG_PANEL = (26, 32, 44)
BG_PANEL_LIGHT = (38, 46, 62)
FELT = (24, 100, 58)
FELT_DARK = (16, 72, 42)
RAIL = (74, 46, 24)
RAIL_DARK = (52, 32, 16)
GOLD = (212, 175, 95)
GOLD_DIM = (140, 116, 66)
WHITE = (238, 240, 244)
GREY = (150, 158, 170)
GREY_DARK = (90, 96, 108)
RED = (214, 72, 72)
RED_CARD = (200, 36, 36)
BLACK_CARD = (24, 24, 30)
GREEN = (86, 190, 110)
BLUE = (86, 140, 220)
ORANGE = (235, 150, 60)
PURPLE = (170, 110, 230)
TEAL = (70, 190, 180)
YELLOW = (240, 210, 90)

ACTION_COLORS = {
    "fold": RED, "check": TEAL, "call": BLUE,
    "bet": ORANGE, "raise": ORANGE, "all_in": PURPLE,
}

SEAT_COLORS = [
    (90, 140, 230), (220, 110, 90), (110, 190, 120), (200, 160, 80),
    (170, 110, 220), (90, 190, 190), (220, 130, 180), (150, 150, 160),
]

_fonts: dict = {}


def font(size: int, bold: bool = False) -> pygame.font.Font:
    key = (size, bold)
    if key not in _fonts:
        f = pygame.font.Font(None, size)  # pygame built-in font (ships with app)
        f.set_bold(bold)
        _fonts[key] = f
    return _fonts[key]


def text(surface, s, size, color, pos, align="topleft", bold=False, alpha=255):
    img = font(size, bold).render(s, True, color)
    if alpha < 255:
        img.set_alpha(alpha)
    r = img.get_rect(**{align: pos})
    surface.blit(img, r)
    return r


def fmt_chips(n: int) -> str:
    return f"{n:,}"


def rounded(surface, rect, color, radius=10, width=0):
    pygame.draw.rect(surface, color, rect, width, border_radius=radius)


def vgrad(size, top, bottom):
    """Vertical gradient surface."""
    w, h = size
    surf = pygame.Surface(size)
    for y in range(h):
        t = y / max(1, h - 1)
        c = [int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)]
        pygame.draw.line(surf, c, (0, y), (w, y))
    return surf
