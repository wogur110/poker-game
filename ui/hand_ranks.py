"""Hand rankings overlay - poker cheat sheet."""
from __future__ import annotations

import pygame

from poker.cards import Card
from . import theme, cardgfx

RANKINGS = [
    ("Royal Flush", "A-K-Q-J-10, all the same suit", ["As", "Ks", "Qs", "Js", "Ts"]),
    ("Straight Flush", "Five cards in a row, same suit", ["9h", "8h", "7h", "6h", "5h"]),
    ("Four of a Kind", "Four cards of the same rank", ["Qs", "Qh", "Qd", "Qc", "7s"]),
    ("Full House", "Three of a kind plus a pair", ["Js", "Jh", "Jd", "8c", "8s"]),
    ("Flush", "Five cards of the same suit", ["Ad", "Td", "8d", "6d", "3d"]),
    ("Straight", "Five cards in a row, mixed suits", ["Tc", "9s", "8h", "7d", "6c"]),
    ("Three of a Kind", "Three cards of the same rank", ["7s", "7h", "7d", "Kc", "2s"]),
    ("Two Pair", "Two different pairs", ["Ks", "Kh", "9c", "9d", "5s"]),
    ("One Pair", "Two cards of the same rank", ["As", "Ah", "Jd", "8c", "4s"]),
    ("High Card", "None of the above - highest card plays", ["Ah", "Kd", "9s", "6c", "3h"]),
]

CARD_W = 38
ROW_H = 64


class HandRanksOverlay:
    def __init__(self):
        self.visible = False

    def toggle(self):
        self.visible = not self.visible

    def handle(self, event) -> bool:
        if not self.visible:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.visible = False
            return True
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_h):
            self.visible = False
            return True
        return False

    def draw(self, surf):
        if not self.visible:
            return
        dim = pygame.Surface((theme.W, theme.H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 175))
        surf.blit(dim, (0, 0))

        panel = pygame.Rect(0, 0, 640, ROW_H * len(RANKINGS) + 78)
        panel.center = (theme.W // 2, theme.H // 2)
        theme.rounded(surf, panel, theme.BG_PANEL, 14)
        theme.rounded(surf, panel, theme.GOLD_DIM, 14, 2)
        theme.text(surf, "HAND RANKINGS", 32, theme.GOLD,
                   (panel.centerx, panel.top + 28), align="center", bold=True)
        theme.text(surf, "(click anywhere to close)", 18, theme.GREY,
                   (panel.right - 18, panel.top + 30), align="midright")

        y = panel.top + 58
        for i, (name, desc, cards) in enumerate(RANKINGS):
            row = pygame.Rect(panel.left + 14, y, panel.width - 28, ROW_H - 6)
            if i % 2 == 0:
                theme.rounded(surf, row, theme.BG_PANEL_LIGHT, 8)
            theme.text(surf, str(i + 1), 24, theme.GOLD_DIM,
                       (row.left + 16, row.centery), align="center", bold=True)
            theme.text(surf, name, 25, theme.WHITE,
                       (row.left + 36, row.centery - 13), bold=True)
            theme.text(surf, desc, 18, theme.GREY, (row.left + 36, row.centery + 8))
            x = row.right - 5 * (CARD_W + 5) - 8
            for j, cs in enumerate(cards):
                cardgfx.draw_card(surf, Card.from_str(cs),
                                  (x + j * (CARD_W + 5), row.top + 2), CARD_W)
            y += ROW_H
