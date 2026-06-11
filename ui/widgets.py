"""Reusable UI widgets: buttons, steppers, sliders, scroll lists."""
from __future__ import annotations

import pygame

from . import theme, sounds


class Button:
    def __init__(self, rect, label, callback=None, color=theme.BG_PANEL_LIGHT,
                 text_color=theme.WHITE, size=26, bold=True, border=theme.GOLD_DIM,
                 enabled=True, tooltip=""):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.callback = callback
        self.color = color
        self.text_color = text_color
        self.size = size
        self.bold = bold
        self.border = border
        self.enabled = enabled
        self.tooltip = tooltip
        self.hover = False
        self.visible = True

    def handle(self, event) -> bool:
        if not self.visible or not self.enabled:
            return False
        if event.type == pygame.MOUSEMOTION:
            self.hover = self.rect.collidepoint(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                sounds.play("click")
                if self.callback:
                    self.callback()
                return True
        return False

    def draw(self, surf):
        if not self.visible:
            return
        color = self.color
        if not self.enabled:
            color = tuple(c // 2 for c in self.color)
        elif self.hover:
            color = tuple(min(255, int(c * 1.25)) for c in self.color)
        theme.rounded(surf, self.rect, color, 8)
        bcol = theme.GOLD if (self.hover and self.enabled) else self.border
        theme.rounded(surf, self.rect, bcol, 8, 2)
        tcol = self.text_color if self.enabled else theme.GREY_DARK
        theme.text(surf, self.label, self.size, tcol, self.rect.center,
                   align="center", bold=self.bold)
        if self.hover and self.tooltip and self.enabled:
            tip = theme.font(20).render(self.tooltip, True, theme.WHITE)
            r = tip.get_rect(midbottom=(self.rect.centerx, self.rect.top - 6))
            r.clamp_ip(surf.get_rect())
            bg = r.inflate(14, 8)
            theme.rounded(surf, bg, (10, 12, 16), 6)
            theme.rounded(surf, bg, theme.GOLD_DIM, 6, 1)
            surf.blit(tip, r)


class Stepper:
    """- value + control cycling through a list of options."""

    def __init__(self, rect, options, index=0, label="", fmt=str, on_change=None,
                 wrap=False):
        self.rect = pygame.Rect(rect)
        self.options = list(options)
        self.index = index
        self.label = label
        self.fmt = fmt
        self.on_change = on_change
        self.wrap = wrap
        h = self.rect.height
        self.minus = pygame.Rect(self.rect.left, self.rect.top, h, h)
        self.plus = pygame.Rect(self.rect.right - h, self.rect.top, h, h)

    @property
    def value(self):
        return self.options[self.index]

    def set_index(self, i):
        if self.wrap:
            i %= len(self.options)
        self.index = max(0, min(len(self.options) - 1, i))
        if self.on_change:
            self.on_change(self.value)

    def handle(self, event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.minus.collidepoint(event.pos):
                sounds.play("click")
                self.set_index(self.index - 1)
                return True
            if self.plus.collidepoint(event.pos):
                sounds.play("click")
                self.set_index(self.index + 1)
                return True
        return False

    def draw(self, surf):
        if self.label:
            theme.text(surf, self.label, 24, theme.GREY,
                       (self.rect.left, self.rect.top - 26))
        theme.rounded(surf, self.rect, theme.BG_PANEL_LIGHT, 8)
        theme.rounded(surf, self.rect, theme.GOLD_DIM, 8, 1)
        for r, s in ((self.minus, "-"), (self.plus, "+")):
            hov = r.collidepoint(pygame.mouse.get_pos())
            theme.rounded(surf, r.inflate(-8, -8), theme.GOLD if hov else theme.BG_PANEL, 6)
            theme.text(surf, s, 30, theme.BG if hov else theme.GOLD,
                       r.center, align="center", bold=True)
        theme.text(surf, self.fmt(self.value), 26, theme.WHITE,
                   self.rect.center, align="center", bold=True)


class Slider:
    """Horizontal slider for raise amounts."""

    def __init__(self, rect, lo=0, hi=100, value=0):
        self.rect = pygame.Rect(rect)
        self.lo, self.hi = lo, hi
        self.value = value
        self.dragging = False

    def set_range(self, lo, hi):
        self.lo, self.hi = lo, hi
        self.value = max(lo, min(self.value, hi))

    def _value_at(self, x):
        t = (x - self.rect.left) / max(1, self.rect.width)
        return int(self.lo + (self.hi - self.lo) * max(0.0, min(1.0, t)))

    def handle(self, event) -> bool:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.inflate(0, 16).collidepoint(event.pos):
                self.dragging = True
                self.value = self._value_at(event.pos[0])
                return True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.dragging = False
        elif event.type == pygame.MOUSEMOTION and self.dragging:
            self.value = self._value_at(event.pos[0])
            return True
        return False

    def draw(self, surf):
        track = pygame.Rect(self.rect.left, self.rect.centery - 4, self.rect.width, 8)
        theme.rounded(surf, track, theme.BG, 4)
        t = (self.value - self.lo) / max(1, self.hi - self.lo)
        fill = track.copy()
        fill.width = max(8, int(track.width * t))
        theme.rounded(surf, fill, theme.GOLD_DIM, 4)
        knob_x = track.left + int(track.width * t)
        pygame.draw.circle(surf, theme.GOLD, (knob_x, track.centery), 11)
        pygame.draw.circle(surf, theme.BG, (knob_x, track.centery), 11, 2)


class ScrollList:
    """Scrollable list of rows; row rendering delegated to caller."""

    def __init__(self, rect, row_height):
        self.rect = pygame.Rect(rect)
        self.row_height = row_height
        self.scroll = 0
        self.items = []

    def max_scroll(self):
        return max(0, len(self.items) * self.row_height - self.rect.height)

    def handle(self, event):
        """Returns index of clicked row, or None."""
        if event.type == pygame.MOUSEWHEEL:
            if self.rect.collidepoint(pygame.mouse.get_pos()):
                self.scroll = max(0, min(self.max_scroll(), self.scroll - event.y * 40))
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                idx = (event.pos[1] - self.rect.top + self.scroll) // self.row_height
                if 0 <= idx < len(self.items):
                    return int(idx)
        return None

    def visible_rows(self):
        """Yield (index, row_rect) for rows currently in view."""
        first = self.scroll // self.row_height
        y = self.rect.top - (self.scroll % self.row_height)
        i = first
        while y < self.rect.bottom and i < len(self.items):
            yield i, pygame.Rect(self.rect.left, y, self.rect.width, self.row_height)
            y += self.row_height
            i += 1

    def draw_scrollbar(self, surf):
        ms = self.max_scroll()
        if ms <= 0:
            return
        frac = self.rect.height / (len(self.items) * self.row_height)
        bar_h = max(30, int(self.rect.height * frac))
        bar_y = self.rect.top + int((self.rect.height - bar_h) * (self.scroll / ms))
        theme.rounded(surf, (self.rect.right - 6, bar_y, 5, bar_h), theme.GREY_DARK, 3)
