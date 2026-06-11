"""Gameplay screen: drives the Game state machine, animations, action bar,
advisor panel, pause menu and bookmarking."""
from __future__ import annotations

import random
import threading
import time

import pygame

from poker import ai, advisor, saves, study
from poker.game import Game, FOLD, CHECK, CALL, RAISE, ALL_IN
from . import theme, sounds, widgets
from .table_view import TableState, TableRenderer
from .hand_ranks import HandRanksOverlay

BAR_Y = 690
NEXT_HAND_DELAY = 5.0


def wrap_text(s, fnt, width):
    words = s.split()
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if fnt.size(test)[0] <= width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


class GameScreen:
    def __init__(self, app, game: Game):
        self.app = app
        self.game = game
        self.state = TableState()
        self.renderer = TableRenderer()
        self.rng = random.Random()

        self.next_event_time = 0.0
        self.paused = False
        self.ranks = HandRanksOverlay()
        self.toasts: list[tuple[str, float]] = []

        # human action bar
        self.bar_buttons: list[widgets.Button] = []
        self.bar_for_seat = None
        self.raise_mode = False
        self.raise_slider = widgets.Slider((360, BAR_Y + 26, 420, 24))
        self.raise_info = None

        # AI turn handling
        self.ai_seat = None
        self.ai_ready_at = 0.0
        self.ai_thread = None
        self.ai_result = None

        # advisor
        self.advisor_open = False
        self.advisor_recs = None
        self.advisor_key = None
        self.advisor_thread = None
        self.advisor_rows: list[tuple[pygame.Rect, object]] = []

        # study feedback mode: coach every hero decision
        self.feedback = bool(getattr(game.config, "study_feedback", False))
        self.feedback_result: tuple | None = None   # (GradeResult, shown_at)

        self.hand_end_at = None
        self.alerted = False

        # static buttons
        self.top_buttons = [
            widgets.Button((900, 10, 110, 38), "RANKS", self.ranks.toggle, size=22),
            widgets.Button((1018, 10, 120, 38), "SAVE HAND", self.bookmark_hand, size=22,
                           tooltip="Bookmark this hand for replay"),
            widgets.Button((1146, 10, 122, 38), "MENU", self.toggle_pause, size=22),
        ]
        self.advisor_btn = widgets.Button((1040, BAR_Y + 14, 228, 54), "ADVISOR",
                                          self.toggle_advisor, color=(40, 60, 50),
                                          size=26, tooltip="Suggested actions + reasoning")

        # pause menu buttons (built each draw for sound label)
        self.pause_buttons: list[widgets.Button] = []
        self.over_buttons: list[widgets.Button] = []
        self.rebuy_buttons: list[widgets.Button] = []

        # resume: rebuild table state from current hand record
        if not game.hand_over and game.hand_record:
            for ev in game.hand_record:
                self.state.apply(ev, animate=False)
            game.events.clear()
        elif game.hand_over and not game.game_over:
            game.start_hand()

    # ------------------------------------------------------------------ utils

    def toast(self, msg):
        self.toasts.append((msg, time.time()))

    def toggle_pause(self):
        self.paused = not self.paused

    def toggle_advisor(self):
        self.advisor_open = not self.advisor_open
        self.advisor_btn.label = "ADVISOR ON" if self.advisor_open else "ADVISOR"

    def bookmark_hand(self):
        g = self.game
        if g.hand_over and g.hand_record:
            self._save_bookmark()
        elif not g.hand_over:
            if not g.bookmark_requested:
                g.bookmark_requested = True
                self.toast("Hand will be saved when it ends")
        else:
            self.toast("No hand to save yet")

    def _save_bookmark(self):
        g = self.game
        hero = g.hero
        meta = {
            "hand_no": g.hand_no,
            "mode": g.config.mode,
            "hero_cards": [c.to_str() for c in hero.hole],
            "board": [c.to_str() for c in g.board],
            "pot": sum(w[1] for w in g.winners_info) if g.winners_info else g.pot,
            "winners": [{"name": g.player(s).name, "amount": a, "hand": h}
                        for s, a, h in g.winners_info],
            "players": len([p for p in g.players if not p.sitting_out or p.in_hand]),
        }
        saves.save_hand(g.hand_record, meta)
        g.bookmark_requested = False
        self.toast(f"Hand #{g.hand_no} bookmarked")

    def save_game(self, quiet=False):
        if self.game.game_over:
            return
        saves.save_game(self.game)
        if not quiet:
            self.toast("Game saved")

    def quit_to_menu(self):
        self.save_game(quiet=True)
        from .screens import MenuScreen
        self.app.goto(MenuScreen(self.app))

    # ------------------------------------------------------------ event pump

    def _pump(self, now):
        g = self.game
        while g.events and now >= self.next_event_time:
            ev = g.events.pop(0)
            delay = self.state.apply(ev)
            self._react(ev, now)
            if delay > 0:
                self.next_event_time = now + delay
                break

    def _react(self, ev, now):
        t = ev["type"]
        g = self.game
        if t == "hand_end":
            if g.bookmark_requested:
                self._save_bookmark()
            self.hand_end_at = None
            self.save_game(quiet=True)  # autosave between hands
        elif t == "hand_start":
            self.alerted = False
        elif t == "game_over":
            saves.delete_save()
            self._build_over_buttons()

    def _pump_done(self, now):
        return not self.game.events and now >= self.next_event_time

    # ------------------------------------------------------------- turn logic

    def update(self):
        now = time.time()
        self.toasts = [(m, t) for m, t in self.toasts if now - t < 2.6]
        if self.paused:
            return
        self._pump(now)
        if not self._pump_done(now):
            return
        g = self.game
        if g.game_over:
            return
        if g.hand_over:
            self._update_hand_end(now)
            return
        seat = g.to_act
        if seat is None:
            return
        p = g.player(seat)
        if p.is_human:
            self._update_human(seat, now)
        else:
            self._update_ai(seat, now)

    def _update_hand_end(self, now):
        g = self.game
        if self.hand_end_at is None:
            self.hand_end_at = now
            self.bar_for_seat = None
            self.bar_buttons = []
            self.raise_mode = False
        hero_busted = g.hero.chips <= 0 and g.config.mode == "cash"
        if hero_busted:
            if not self.rebuy_buttons:
                self._build_rebuy_buttons()
            return
        if now - self.hand_end_at >= NEXT_HAND_DELAY:
            self._next_hand()

    def _next_hand(self):
        g = self.game
        self.hand_end_at = None
        self.rebuy_buttons = []
        self.advisor_recs = None
        self.advisor_key = None
        if g.can_start_hand():
            g.start_hand()
        else:
            g.game_over = True
            self._build_over_buttons()

    def _update_human(self, seat, now):
        if self.bar_for_seat != seat or not self.bar_buttons:
            self._build_action_bar(seat)
            if not self.alerted:
                sounds.play("alert")
            self.alerted = True
        if self.advisor_open or self.feedback:
            self._ensure_advisor(seat)

    def _update_ai(self, seat, now):
        g = self.game
        if self.ai_seat != seat:
            self.ai_seat = seat
            self.ai_ready_at = now + self.rng.uniform(0.7, 1.5)
            self.ai_result = None
            self.ai_thread = threading.Thread(
                target=self._ai_compute, args=(seat,), daemon=True)
            self.ai_thread.start()
            self.bar_for_seat = None
            self.bar_buttons = []
            self.alerted = False
        elif self.ai_result is not None and now >= self.ai_ready_at:
            action, amount = self.ai_result
            self.ai_seat = None
            self.ai_result = None
            g.apply_action(seat, action, amount)

    def _ai_compute(self, seat):
        try:
            result = ai.decide(self.game, self.game.player(seat), self.rng)
        except Exception:
            result = (FOLD, 0)
        if self.ai_seat == seat:
            self.ai_result = result

    # ------------------------------------------------------------- action bar

    def _build_action_bar(self, seat):
        g = self.game
        la = g.legal_actions(seat)
        if not la:
            return
        self.bar_for_seat = seat
        self.raise_mode = False
        self.raise_info = la.get("raise")
        btns = []
        x = 30
        btns.append(widgets.Button((x, BAR_Y + 14, 150, 54), "FOLD",
                                   lambda: self._act(FOLD, 0),
                                   color=(96, 40, 40), size=28))
        x += 162
        if "check" in la:
            btns.append(widgets.Button((x, BAR_Y + 14, 170, 54), "CHECK",
                                       lambda: self._act(CHECK, 0),
                                       color=(34, 86, 80), size=28))
        else:
            amt = la["call"]
            label = f"CALL {theme.fmt_chips(amt)}"
            if amt >= g.player(seat).chips:
                label = f"CALL {theme.fmt_chips(amt)} (ALL-IN)"
            btns.append(widgets.Button((x, BAR_Y + 14, 220, 54), label,
                                       lambda: self._act(CALL, 0),
                                       color=(36, 60, 100), size=26))
            x += 50
        x += 182
        if self.raise_info:
            verb = "BET" if self.raise_info["is_bet"] else "RAISE"
            btns.append(widgets.Button((x, BAR_Y + 14, 170, 54), verb,
                                       self._open_raise, color=(110, 70, 30), size=28))
            x += 182
        btns.append(widgets.Button((x, BAR_Y + 14, 150, 54), "ALL-IN",
                                   lambda: self._act(ALL_IN, 0),
                                   color=(80, 50, 120), size=28))
        self.bar_buttons = btns

    def _open_raise(self):
        self.raise_mode = True
        info = self.raise_info
        self.raise_slider.set_range(info["min_to"], info["max_to"])
        self.raise_slider.value = info["min_to"]
        g = self.game
        pot = g.pot

        def preset(frac):
            def f():
                target = g.current_bet + max(int(pot * frac), g.bb_amount)
                if g.current_bet == 0:
                    target = max(int(pot * frac), g.bb_amount * 2)
                self.raise_slider.value = max(info["min_to"], min(target, info["max_to"]))
            return f

        y = BAR_Y + 14
        self.raise_buttons = [
            widgets.Button((30, y, 90, 54), "MIN",
                           lambda: setattr(self.raise_slider, "value", info["min_to"]),
                           size=22),
            widgets.Button((128, y, 90, 54), "1/2 POT", preset(0.5), size=22),
            widgets.Button((226, y, 90, 54), "POT", preset(1.0), size=22),
            widgets.Button((810, y, 130, 54), "CONFIRM", self._confirm_raise,
                           color=(110, 70, 30), size=24),
            widgets.Button((948, y, 80, 54), "X", self._cancel_raise,
                           color=(70, 40, 40), size=24),
        ]

    def _confirm_raise(self):
        self._act(RAISE, self.raise_slider.value)

    def _cancel_raise(self):
        self.raise_mode = False

    def _act(self, action, amount):
        g = self.game
        seat = self.bar_for_seat
        if seat is None or g.to_act != seat:
            return
        if self.feedback:
            self._start_feedback(action, amount)
        self.bar_buttons = []
        self.bar_for_seat = None
        self.raise_mode = False
        self.advisor_recs = None
        self.advisor_key = None
        g.apply_action(seat, action, amount)

    # --------------------------------------------------------- study feedback

    def _start_feedback(self, action, amount):
        """Grade the hero action just played against the advisor's options."""
        g = self.game
        if action == ALL_IN:
            p = g.player(0)
            amount = p.bet_street + p.chips
        try:
            category = study.classify(g, 0)
        except Exception:
            return
        key = (g.hand_no, len(g.hand_record))
        recs = (self.advisor_recs if isinstance(self.advisor_recs, list)
                and self.advisor_recs and self.advisor_key == key else None)
        if recs:
            self._finish_feedback(recs, category, action, amount)
        else:
            snap = Game.from_dict(g.to_dict())  # pre-action state, to_act == 0
            threading.Thread(target=self._feedback_compute,
                             args=(snap, category, action, amount),
                             daemon=True).start()

    def _feedback_compute(self, snap, category, action, amount):
        try:
            recs = advisor.recommend(snap, 0, self.rng)
        except Exception:
            recs = []
        self._finish_feedback(recs, category, action, amount)

    def _finish_feedback(self, recs, category, action, amount):
        res = study.grade(recs, action, amount)
        if res is None:
            return
        try:
            saves.record_study_result(category, res.correct)
        except Exception:
            pass
        self.feedback_result = (res, time.time())

    def _draw_feedback(self, surf):
        if not self.feedback_result:
            return
        res, t0 = self.feedback_result
        age = time.time() - t0
        if age > 8.0:
            self.feedback_result = None
            return
        alpha = 255 if age < 6.5 else max(0, int(255 * (1 - (age - 6.5) / 1.5)))
        from .study_screen import TIER_COLORS
        col = TIER_COLORS.get(res.tier, theme.GREY)
        panel = pygame.Rect(18, 46, 560, 118)
        s = pygame.Surface(panel.size, pygame.SRCALPHA)
        theme.rounded(s, s.get_rect(), (14, 18, 26, min(225, alpha)), 12)
        theme.rounded(s, s.get_rect(), (*col, alpha), 12, 2)
        theme.text(s, f"COACH: {res.label}", 24, col, (16, 12), bold=True,
                   alpha=alpha)
        if res.diff == 0:
            sub = f"{res.picked.label} ({res.picked.score}) was the top play"
        else:
            sub = (f"You: {res.picked.label} ({res.picked.score})  -  "
                   f"Best: {res.best.label} ({res.best.score})")
        theme.text(s, sub, 21, theme.WHITE, (16, 40), alpha=alpha)
        if res.best.reasons:
            fnt = theme.font(19)
            y = 66
            for ln in wrap_text(res.best.reasons[-1], fnt, panel.width - 32)[:2]:
                theme.text(s, ln, 19, theme.GREY, (16, y), alpha=alpha)
                y += 21
        surf.blit(s, panel)

    # ---------------------------------------------------------------- advisor

    def _ensure_advisor(self, seat):
        key = (self.game.hand_no, len(self.game.hand_record))
        if self.advisor_key == key:
            return
        if self.advisor_thread and self.advisor_thread.is_alive():
            return
        self.advisor_key = key
        self.advisor_recs = "computing"
        self.advisor_thread = threading.Thread(
            target=self._advisor_compute, args=(seat, key), daemon=True)
        self.advisor_thread.start()

    def _advisor_compute(self, seat, key):
        try:
            recs = advisor.recommend(self.game, seat, self.rng)
        except Exception:
            recs = []
        if self.advisor_key == key:
            self.advisor_recs = recs

    # ----------------------------------------------------------------- events

    def handle(self, event):
        if event.type == pygame.KEYDOWN:
            if self.ranks.visible:
                self.ranks.handle(event)
                return
            if event.key == pygame.K_ESCAPE:
                if self.raise_mode:
                    self.raise_mode = False
                else:
                    self.toggle_pause()
                return
            if not self.paused:
                self._handle_hotkeys(event)
        if self.paused:
            for b in self.pause_buttons:
                b.handle(event)
            return
        if self.ranks.handle(event):
            return
        if self.game.game_over:
            for b in self.over_buttons:
                b.handle(event)
            return
        for b in self.top_buttons:
            b.handle(event)
        self.advisor_btn.handle(event)
        if self.rebuy_buttons:
            for b in self.rebuy_buttons:
                b.handle(event)
            return
        if self.advisor_open and self._handle_advisor_click(event):
            return
        if self.raise_mode:
            self.raise_slider.handle(event)
            for b in self.raise_buttons:
                b.handle(event)
        else:
            for b in list(self.bar_buttons):
                b.handle(event)
        # click to skip the next-hand countdown
        if (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                and self.game.hand_over and self.hand_end_at
                and time.time() - self.hand_end_at > 1.0
                and event.pos[1] < BAR_Y):
            self._next_hand()

    def _handle_hotkeys(self, event):
        g = self.game
        if event.key == pygame.K_h:
            self.ranks.toggle()
        elif event.key == pygame.K_TAB:
            self.toggle_advisor()
        if self.bar_for_seat is None or g.to_act != self.bar_for_seat:
            return
        la = g.legal_actions(self.bar_for_seat)
        if event.key == pygame.K_f:
            self._act(FOLD, 0)
        elif event.key == pygame.K_c:
            self._act(CHECK if "check" in la else CALL, 0)
        elif event.key == pygame.K_r and "raise" in la:
            self._open_raise()
        elif event.key == pygame.K_a:
            self._act(ALL_IN, 0)
        elif event.key == pygame.K_RETURN and self.raise_mode:
            self._confirm_raise()

    def _handle_advisor_click(self, event):
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
            return False
        for rect, rec in self.advisor_rows:
            if rect.collidepoint(event.pos):
                if (self.bar_for_seat is not None
                        and self.game.to_act == self.bar_for_seat):
                    sounds.play("click")
                    self._act(rec.action, rec.amount)
                return True
        return False

    # ------------------------------------------------------------------ draw

    def draw(self, surf):
        self.renderer.draw(surf, self.state)
        self._draw_bar(surf)
        if self.feedback:
            self._draw_feedback(surf)
        for b in self.top_buttons:
            b.draw(surf)
        self.advisor_btn.draw(surf)
        if self.advisor_open:
            self._draw_advisor(surf)
        if self.rebuy_buttons:
            self._draw_rebuy(surf)
        if self.game.game_over:
            self._draw_game_over(surf)
        self.ranks.draw(surf)
        if self.paused:
            self._draw_pause(surf)
        self._draw_toasts(surf)

    def _draw_bar(self, surf):
        bar = pygame.Rect(0, BAR_Y, theme.W, theme.H - BAR_Y)
        theme.rounded(surf, bar, (12, 15, 21), 0)
        pygame.draw.line(surf, (50, 56, 70), (0, BAR_Y), (theme.W, BAR_Y), 2)
        g = self.game
        now = time.time()

        if self.raise_mode and self.raise_info:
            for b in self.raise_buttons:
                b.draw(surf)
            self.raise_slider.draw(surf)
            v = self.raise_slider.value
            verb = "Bet" if self.raise_info.get("is_bet") else "Raise to"
            if v >= self.raise_info["max_to"]:
                verb += " (ALL-IN)"
            theme.text(surf, f"{verb} {theme.fmt_chips(v)}", 30, theme.GOLD,
                       (590, BAR_Y + 70), align="center", bold=True)
        elif self.bar_buttons:
            for b in self.bar_buttons:
                b.draw(surf)
            theme.text(surf, "F fold / C call / R raise / A all-in", 18,
                       theme.GREY_DARK, (30, BAR_Y + 80))
        elif g.hand_over and self.hand_end_at and not g.game_over:
            if g.hero.chips > 0 or g.config.mode == "tournament":
                left = max(0, NEXT_HAND_DELAY - (now - self.hand_end_at))
                label = f"NEXT HAND ({int(left) + 1})"
                btn = widgets.Button((30, BAR_Y + 14, 240, 54), label,
                                     self._next_hand, color=(34, 86, 50), size=26)
                btn.draw(surf)
                self.bar_buttons = [btn]
        elif not g.hand_over:
            seat = g.to_act
            if seat is not None and not g.player(seat).is_human:
                name = g.player(seat).name
                dots = "." * (1 + int(now * 2.5) % 3)
                theme.text(surf, f"{name} is thinking{dots}", 26, theme.GREY,
                           (30, BAR_Y + 32))


    # --------------------------------------------------------- advisor panel

    def _draw_advisor(self, surf):
        panel = pygame.Rect(theme.W - 420, 58, 408, BAR_Y - 70)
        s = pygame.Surface(panel.size, pygame.SRCALPHA)
        theme.rounded(s, s.get_rect(), (14, 18, 26, 235), 12)
        theme.rounded(s, s.get_rect(), theme.GOLD_DIM, 12, 2)
        surf.blit(s, panel)
        theme.text(surf, "ADVISOR", 26, theme.GOLD, (panel.centerx, panel.top + 20),
                   align="center", bold=True)

        self.advisor_rows = []
        g = self.game
        y = panel.top + 42
        if self.bar_for_seat is None or g.to_act != 0:
            theme.text(surf, "Waiting for your turn...", 22, theme.GREY,
                       (panel.centerx, y + 20), align="center")
            return
        theme.text(surf, advisor.summary_line(g, 0), 18, theme.GREY,
                   (panel.centerx, y), align="center")
        y += 24
        recs = self.advisor_recs
        if recs == "computing" or recs is None:
            dots = "." * (1 + int(time.time() * 2.5) % 3)
            theme.text(surf, f"Analyzing (Monte Carlo){dots}", 22, theme.TEAL,
                       (panel.centerx, y + 24), align="center")
            return
        fnt = theme.font(18)
        for i, rec in enumerate(recs):
            lines = []
            for reason in rec.reasons:
                lines.extend(wrap_text(reason, fnt, panel.width - 110))
            row_h = 34 + len(lines) * 17 + 8
            if y + row_h > panel.bottom - 8:
                break
            row = pygame.Rect(panel.left + 10, y, panel.width - 20, row_h)
            hov = row.collidepoint(pygame.mouse.get_pos())
            col = theme.ACTION_COLORS.get(rec.action, theme.GREY)
            bg = (30, 38, 50) if not hov else (44, 54, 70)
            theme.rounded(surf, row, bg, 9)
            theme.rounded(surf, row, theme.GOLD if i == 0 else (60, 66, 80), 9,
                          2 if i == 0 else 1)
            theme.text(surf, rec.label, 24, col, (row.left + 12, row.top + 8), bold=True)
            if i == 0:
                tagr = pygame.Rect(row.right - 116, row.top + 7, 52, 20)
                theme.rounded(surf, tagr, theme.GOLD, 6)
                theme.text(surf, "BEST", 17, (40, 30, 10), tagr.center,
                           align="center", bold=True)
            # score chip
            sc = pygame.Rect(row.right - 56, row.top + 6, 46, 22)
            theme.rounded(surf, sc, (20, 24, 32), 8)
            theme.rounded(surf, sc, col, 8, 1)
            theme.text(surf, str(rec.score), 19, col, sc.center, align="center", bold=True)
            yy = row.top + 34
            for ln in lines:
                theme.text(surf, ln, 18, theme.GREY, (row.left + 14, yy))
                yy += 17
            self.advisor_rows.append((row, rec))
            y += row_h + 8
        theme.text(surf, "Click an option to play it", 17, theme.GREY_DARK,
                   (panel.centerx, panel.bottom - 14), align="center")

    # ------------------------------------------------------------- overlays

    def _build_rebuy_buttons(self):
        cfg = self.game.config

        def rebuy():
            self.game.hero.chips = cfg.starting_chips
            self.rebuy_buttons = []
            self._next_hand()

        self.rebuy_buttons = [
            widgets.Button((theme.W // 2 - 250, 430, 230, 56),
                           f"REBUY {theme.fmt_chips(cfg.starting_chips)}", rebuy,
                           color=(34, 86, 50), size=26),
            widgets.Button((theme.W // 2 + 20, 430, 230, 56), "LEAVE TABLE",
                           self.quit_to_menu, color=(96, 40, 40), size=26),
        ]

    def _draw_rebuy(self, surf):
        dim = pygame.Surface((theme.W, theme.H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 150))
        surf.blit(dim, (0, 0))
        theme.text(surf, "You're out of chips!", 44, theme.WHITE,
                   (theme.W // 2, 360), align="center", bold=True)
        for b in self.rebuy_buttons:
            b.draw(surf)

    def _build_over_buttons(self):
        def again():
            from .screens import SetupScreen
            self.app.goto(SetupScreen(self.app, self.game.config))

        def menu():
            from .screens import MenuScreen
            self.app.goto(MenuScreen(self.app))

        self.over_buttons = [
            widgets.Button((theme.W // 2 - 250, 470, 230, 56), "PLAY AGAIN", again,
                           color=(34, 86, 50), size=26),
            widgets.Button((theme.W // 2 + 20, 470, 230, 56), "MAIN MENU", menu, size=26),
        ]

    def _draw_game_over(self, surf):
        dim = pygame.Surface((theme.W, theme.H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 160))
        surf.blit(dim, (0, 0))
        txt = self.state.game_over_text or "Game over"
        theme.text(surf, txt, 52, theme.GOLD, (theme.W // 2, 360),
                   align="center", bold=True)
        won = "win" in txt.lower() and "You" in txt
        sub = "Congratulations!" if won else "Better luck next time"
        theme.text(surf, sub, 28, theme.GREY, (theme.W // 2, 415), align="center")
        if not self.over_buttons:
            self._build_over_buttons()
        for b in self.over_buttons:
            b.draw(surf)

    def _draw_pause(self, surf):
        dim = pygame.Surface((theme.W, theme.H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 170))
        surf.blit(dim, (0, 0))
        panel = pygame.Rect(0, 0, 360, 420)
        panel.center = (theme.W // 2, theme.H // 2)
        theme.rounded(surf, panel, theme.BG_PANEL, 14)
        theme.rounded(surf, panel, theme.GOLD_DIM, 14, 2)
        theme.text(surf, "PAUSED", 36, theme.GOLD, (panel.centerx, panel.top + 36),
                   align="center", bold=True)
        if not self.pause_buttons:
            self._build_pause_buttons()
        for b in self.pause_buttons:
            b.draw(surf)

    def _build_pause_buttons(self):
        panel = pygame.Rect(0, 0, 360, 420)
        panel.center = (theme.W // 2, theme.H // 2)
        x = panel.left + 40
        w = panel.width - 80

        def sound_toggle():
            sounds.enabled = not sounds.enabled
            self.app.settings["sound"] = sounds.enabled
            saves.save_settings(self.app.settings)
            self._build_pause_buttons()

        self.pause_buttons = [
            widgets.Button((x, panel.top + 80, w, 52), "RESUME", self.toggle_pause,
                           color=(34, 86, 50), size=26),
            widgets.Button((x, panel.top + 144, w, 52), "SAVE GAME",
                           lambda: (self.save_game(), self.toggle_pause()), size=26),
            widgets.Button((x, panel.top + 208, w, 52),
                           f"SOUND: {'ON' if sounds.enabled else 'OFF'}",
                           sound_toggle, size=26),
            widgets.Button((x, panel.top + 272, w, 52), "HAND RANKINGS",
                           lambda: (self.toggle_pause(), self.ranks.toggle()), size=26),
            widgets.Button((x, panel.top + 336, w, 52), "SAVE & QUIT TO MENU",
                           self.quit_to_menu, color=(96, 40, 40), size=24),
        ]

    def _draw_toasts(self, surf):
        now = time.time()
        y = BAR_Y - 50
        for msg, t0 in reversed(self.toasts):
            age = now - t0
            alpha = 255 if age < 2.0 else max(0, int(255 * (1 - (age - 2.0) / 0.6)))
            img = theme.font(22, True).render(msg, True, theme.WHITE)
            box = img.get_rect(topleft=(24, y))
            bg = box.inflate(20, 12)
            s = pygame.Surface(bg.size, pygame.SRCALPHA)
            theme.rounded(s, s.get_rect(), (20, 60, 40, min(225, alpha)), 9)
            theme.rounded(s, s.get_rect(), (*theme.GREEN, alpha), 9, 1)
            surf.blit(s, bg)
            img.set_alpha(alpha)
            surf.blit(img, box)
            y -= 44
