"""Card rendering: vector-drawn suits, ranks and card backs (no image assets)."""
from __future__ import annotations

import pygame
import pygame.gfxdraw

from poker.cards import Card
from . import theme

_cache: dict = {}


def _aa_poly(surf, points, color):
    pts = [(int(x), int(y)) for x, y in points]
    try:
        pygame.gfxdraw.filled_polygon(surf, pts, color)
        pygame.gfxdraw.aapolygon(surf, pts, color)
    except Exception:
        pygame.draw.polygon(surf, color, pts)


def _aa_circle(surf, x, y, r, color):
    x, y, r = int(x), int(y), max(1, int(r))
    try:
        pygame.gfxdraw.filled_circle(surf, x, y, r, color)
        pygame.gfxdraw.aacircle(surf, x, y, r, color)
    except Exception:
        pygame.draw.circle(surf, color, (x, y), r)


def draw_suit(surf, suit: str, cx: float, cy: float, size: float, color=None):
    """Draw a suit symbol centered at (cx, cy); size = full height."""
    s = size / 2
    if color is None:
        color = theme.RED_CARD if suit in "hd" else theme.BLACK_CARD
    if suit == "h":
        r = s * 0.52
        _aa_circle(surf, cx - r * 0.95, cy - s * 0.35, r, color)
        _aa_circle(surf, cx + r * 0.95, cy - s * 0.35, r, color)
        # triangle corners tucked inside the circles for a smooth silhouette
        _aa_poly(surf, [(cx - s * 0.90, cy - s * 0.28), (cx + s * 0.90, cy - s * 0.28),
                        (cx, cy + s)], color)
    elif suit == "d":
        _aa_poly(surf, [(cx, cy - s), (cx + s * 0.72, cy), (cx, cy + s),
                        (cx - s * 0.72, cy)], color)
    elif suit == "s":
        r = s * 0.48
        _aa_poly(surf, [(cx - s * 0.92, cy + s * 0.18), (cx + s * 0.92, cy + s * 0.18),
                        (cx, cy - s)], color)
        _aa_circle(surf, cx - r * 0.92, cy + s * 0.16, r, color)
        _aa_circle(surf, cx + r * 0.92, cy + s * 0.16, r, color)
        _aa_poly(surf, [(cx - s * 0.28, cy + s), (cx + s * 0.28, cy + s),
                        (cx, cy + s * 0.1)], color)
    else:  # club
        r = s * 0.42
        _aa_circle(surf, cx, cy - s * 0.5, r, color)
        _aa_circle(surf, cx - r * 1.05, cy + s * 0.05, r, color)
        _aa_circle(surf, cx + r * 1.05, cy + s * 0.05, r, color)
        _aa_poly(surf, [(cx - s * 0.26, cy + s), (cx + s * 0.26, cy + s),
                        (cx, cy - s * 0.05)], color)


def card_size(width: int) -> tuple[int, int]:
    return width, int(width * 1.42)


def card_front(card: Card, width: int) -> pygame.Surface:
    key = ("f", card.to_str(), width)
    if key in _cache:
        return _cache[key]
    w, h = card_size(width)
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    rad = max(4, w // 9)
    pygame.draw.rect(surf, (250, 250, 248), (0, 0, w, h), border_radius=rad)
    pygame.draw.rect(surf, (205, 205, 210), (0, 0, w, h), 1, border_radius=rad)
    color = theme.RED_CARD if card.suit in "hd" else theme.BLACK_CARD
    rank_s = "10" if card.rank == 10 else repr(card)[0]
    fnt = theme.font(int(w * 0.42), bold=True)
    img = fnt.render(rank_s, True, color)
    surf.blit(img, (int(w * 0.08), int(w * 0.06)))
    draw_suit(surf, card.suit, w * 0.22, w * 0.62, w * 0.30, color)
    draw_suit(surf, card.suit, w * 0.66, h - w * 0.52, w * 0.78, color)
    _cache[key] = surf
    return surf


def card_back(width: int) -> pygame.Surface:
    key = ("b", width)
    if key in _cache:
        return _cache[key]
    w, h = card_size(width)
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    rad = max(4, w // 9)
    pygame.draw.rect(surf, (250, 250, 248), (0, 0, w, h), border_radius=rad)
    inner = pygame.Rect(int(w * 0.07), int(w * 0.07), w - int(w * 0.14), h - int(w * 0.14))
    pygame.draw.rect(surf, (44, 70, 140), inner, border_radius=max(3, rad - 2))
    # diamond lattice pattern
    step = max(6, w // 6)
    clip = surf.get_clip()
    surf.set_clip(inner)
    for x in range(-h, w + h, step):
        pygame.draw.line(surf, (60, 92, 170), (x, inner.top), (x + h, inner.bottom))
        pygame.draw.line(surf, (60, 92, 170), (x + h, inner.top), (x, inner.bottom))
    surf.set_clip(clip)
    pygame.draw.rect(surf, (160, 178, 220), inner, 1, border_radius=max(3, rad - 2))
    pygame.draw.rect(surf, (205, 205, 210), (0, 0, w, h), 1, border_radius=rad)
    _cache[key] = surf
    return surf


def draw_card(surf, card, pos, width, face_up=True, dim=False, highlight=False,
              flip_t: float | None = None):
    """Draw card with topleft at pos. flip_t: 0..1 reveal animation progress."""
    w, h = card_size(width)
    if flip_t is not None and flip_t < 1.0:
        # horizontal squash flip: first half shows back, second half front
        if flip_t < 0.5:
            img, sx = card_back(width), 1 - flip_t * 2
        else:
            img, sx = card_front(card, width), (flip_t - 0.5) * 2
        sw = max(2, int(w * sx))
        img = pygame.transform.smoothscale(img, (sw, h))
        surf.blit(img, (pos[0] + (w - sw) // 2, pos[1]))
        return pygame.Rect(pos, (w, h))
    img = card_front(card, width) if face_up and card else card_back(width)
    if dim:
        img = img.copy()
        img.fill((110, 110, 110, 255), special_flags=pygame.BLEND_RGBA_MULT)
    if highlight:
        glow = pygame.Rect(pos[0] - 3, pos[1] - 3, w + 6, h + 6)
        pygame.draw.rect(surf, theme.YELLOW, glow, 3, border_radius=max(6, w // 8))
    surf.blit(img, pos)
    return pygame.Rect(pos, (w, h))
