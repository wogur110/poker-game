"""Replay viewer for bookmarked hands: step through every action."""
from __future__ import annotations

import time

import pygame

from . import theme, widgets
from .table_view import TableState, TableRenderer


def describe(ev, seats) -> str | None:
    t = ev["type"]
    name = lambda s: seats.get(s, f"Seat {s}")
    if t == "hand_start":
        return f"--- Hand #{ev['hand_no']} (blinds {ev['sb']}/{ev['bb']}) ---"
    if t == "blind":
        return f"{name(ev['seat'])} posts {ev['label']} {ev['amount']}"
    if t == "deal_hole":
        return "Hole cards dealt"
    if t == "action":
        a = ev["action"]
        n = name(ev["seat"])
        if a == "fold":
            return f"{n} folds"
        if a == "check":
            return f"{n} checks"
        if a == "call":
            return f"{n} calls {ev['amount']}"
        if a == "bet":
            return f"{n} bets {ev['amount']}"
        if a == "raise":
            return f"{n} raises to {ev['amount']}"
        return f"{n} goes ALL-IN ({ev['amount']})"
    if t == "board":
        return f"{ev['street'].upper()}: {' '.join(ev['cards'])}   (board: {' '.join(ev['board'])})"
    if t == "showdown":
        return "--- Showdown ---"
    if t == "reveal_all":
        return "All players all-in - cards revealed"
    if t == "win":
        parts = []
        for w in ev["winners"]:
            s = f"{name(w['seat'])} wins {theme.fmt_chips(w['amount'])}"
            if w.get("hand"):
                s += f" ({w['hand']})"
            parts.append(s)
        return "; ".join(parts)
    if t == "eliminated":
        return f"{name(ev['seat'])} is eliminated"
    return None


class ReplayScreen:
    def __init__(self, app, doc: dict, path):
        self.app = app
        self.doc = doc
        self.path = path
        self.events = doc.get("events", [])
        self.renderer = TableRenderer()
        self.show_all = False
        self.idx = 0
        self.auto = False
        self.next_auto = 0.0
        self.state = TableState(reveal_hidden=False)
        self.seat_names: dict[int, str] = {}
        for ev in self.events:
            if ev["type"] == "hand_start":
                self.seat_names = {p["seat"]: p["name"] for p in ev["players"]}
                break
        self._goto(1)  # show table immediately

        y = theme.H - 86
        self.buttons = [
            widgets.Button((24, 20, 110, 44), "< BACK", self.back, size=22),
            widgets.Button((30, y, 90, 52), "|<", lambda: self._goto(1), size=26),
            widgets.Button((128, y, 110, 52), "< PREV", self.prev, size=24),
            widgets.Button((246, y, 110, 52), "NEXT >", self.next, size=24),
            widgets.Button((364, y, 130, 52), "AUTO", self.toggle_auto, size=24),
            widgets.Button((510, y, 200, 52), "SHOW ALL CARDS", self.toggle_show_all,
                           size=21, tooltip="Reveal every player's hole cards"),
        ]

    def back(self):
        from .screens import SavedHandsScreen
        self.app.goto(SavedHandsScreen(self.app))

    def toggle_auto(self):
        self.auto = not self.auto
        self.buttons[4].label = "PAUSE" if self.auto else "AUTO"
        self.next_auto = 0.0

    def toggle_show_all(self):
        self.show_all = not self.show_all
        self.buttons[5].label = "HIDE AI CARDS" if self.show_all else "SHOW ALL CARDS"
        self._goto(self.idx)

    def _goto(self, n):
        n = max(0, min(len(self.events), n))
        self.state = TableState(reveal_hidden=self.show_all)
        for i in range(n):
            self.state.apply(self.events[i], animate=False)
        self.idx = n

    def next(self):
        if self.idx < len(self.events):
            delay = self.state.apply(self.events[self.idx])
            self.idx += 1
            return delay
        self.auto = False
        self.buttons[4].label = "AUTO"
        return 0

    def prev(self):
        self._goto(self.idx - 1)

    def handle(self, event):
        for b in self.buttons:
            b.handle(event)
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RIGHT, pygame.K_SPACE):
                self.next()
            elif event.key == pygame.K_LEFT:
                self.prev()
            elif event.key == pygame.K_ESCAPE:
                self.back()

    def update(self):
        if self.auto:
            now = time.time()
            if now >= self.next_auto:
                delay = self.next() or 0.4
                self.next_auto = now + max(0.5, delay)

    def draw(self, surf):
        self.renderer.draw(surf, self.state)
        for b in self.buttons:
            b.draw(surf)
        meta = self.doc.get("meta", {})
        theme.text(surf, f"REPLAY - Hand #{meta.get('hand_no', '?')}", 30, theme.GOLD,
                   (theme.W - 24, 24), align="topright", bold=True)
        theme.text(surf, f"Step {self.idx}/{len(self.events)}", 22, theme.GREY,
                   (740, theme.H - 60))
        # event log (last few lines up to current step)
        lines = []
        for ev in self.events[:self.idx]:
            d = describe(ev, self.seat_names)
            if d:
                lines.append(d)
        panel = pygame.Rect(theme.W - 330, 70, 318, 250)
        s = pygame.Surface(panel.size, pygame.SRCALPHA)
        theme.rounded(s, s.get_rect(), (10, 13, 18, 215), 10)
        theme.rounded(s, s.get_rect(), (60, 66, 80), 10, 1)
        surf.blit(s, panel)
        y = panel.bottom - 26
        for ln in reversed(lines[-11:]):
            theme.text(surf, ln[:46], 18,
                       theme.WHITE if ln.startswith("---") else theme.GREY,
                       (panel.left + 12, y))
            y -= 20
        theme.text(surf, "ACTION LOG", 20, theme.GOLD_DIM,
                   (panel.left + 12, panel.top + 8), bold=True)
