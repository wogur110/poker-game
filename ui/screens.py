"""Menu, game setup and saved-hands list screens."""
from __future__ import annotations

import math
import time

import pygame

from poker import saves
from poker.cards import Card
from poker.game import Game, GameConfig, PERSONALITY_ORDER
from . import theme, widgets, cardgfx, sounds


class MenuScreen:
    def __init__(self, app):
        self.app = app
        cx = theme.W // 2
        y = 360
        self.buttons = []

        def add(label, cb, color=theme.BG_PANEL_LIGHT):
            nonlocal y
            self.buttons.append(widgets.Button((cx - 160, y, 320, 56), label, cb,
                                               color=color, size=28))
            y += 64

        add("NEW GAME", self.new_game, color=(34, 86, 50))
        if saves.has_save():
            add("CONTINUE", self.continue_game)
        add("STUDY", self.study, color=(40, 60, 90))
        add("SAVED HANDS", self.saved_hands)
        add("QUIT", self.quit)
        self.sound_btn = widgets.Button((theme.W - 170, 20, 150, 44),
                                        self._sound_label(), self._toggle_sound,
                                        size=22, tooltip="Toggle sound effects")
        self.t0 = time.time()
        self.deco_cards = ["As", "Kh", "Qd", "Jc", "Ts"]

    def _sound_label(self):
        return f"SOUND: {'ON' if sounds.enabled else 'OFF'}"

    def _toggle_sound(self):
        sounds.enabled = not sounds.enabled
        self.app.settings["sound"] = sounds.enabled
        saves.save_settings(self.app.settings)
        self.sound_btn.label = self._sound_label()

    def new_game(self):
        self.app.goto(SetupScreen(self.app))

    def continue_game(self):
        game = saves.load_game()
        if game and not game.game_over:
            from .game_screen import GameScreen
            self.app.goto(GameScreen(self.app, game))
        else:
            self.app.goto(SetupScreen(self.app))

    def study(self):
        from .study_screen import StudyScreen
        self.app.goto(StudyScreen(self.app))

    def saved_hands(self):
        self.app.goto(SavedHandsScreen(self.app))

    def quit(self):
        self.app.running = False

    def handle(self, event):
        for b in self.buttons:
            b.handle(event)
        self.sound_btn.handle(event)

    def update(self):
        pass

    def draw(self, surf):
        surf.fill(theme.BG)
        t = time.time() - self.t0
        # decorative fanned cards
        cx = theme.W // 2
        for i, cs in enumerate(self.deco_cards):
            ang = (i - 2) * 12 + math.sin(t * 0.8 + i) * 1.5
            img = cardgfx.card_front(Card.from_str(cs), 110)
            img = pygame.transform.rotozoom(img, -ang, 1.0)
            r = img.get_rect(center=(cx + (i - 2) * 56, 195 + abs(i - 2) * 9))
            surf.blit(img, r)
        theme.text(surf, "POKER NIGHT", 86, theme.GOLD, (cx, 300), align="center",
                   bold=True)
        theme.text(surf, "No-Limit Texas Hold'em vs AI", 26, theme.GREY,
                   (cx, 340), align="center")
        for b in self.buttons:
            b.draw(surf)
        self.sound_btn.draw(surf)
        theme.text(surf, "Offline - your games and hands are saved locally", 18,
                   theme.GREY_DARK, (cx, theme.H - 24), align="center")


CHIP_OPTIONS = [1000, 2000, 5000, 10000, 20000, 50000]
BLIND_OPTIONS = [(10, 20), (25, 50), (50, 100), (100, 200), (200, 400)]
BLINDUP_OPTIONS = [6, 8, 10, 12, 15]


class SetupScreen:
    def __init__(self, app, base_config: GameConfig | None = None,
                 study_feedback: bool = False):
        self.app = app
        cfg = base_config or GameConfig()
        self.study_feedback = study_feedback or bool(getattr(cfg, "study_feedback", False))
        cx = theme.W // 2
        left = cx - 430
        col2 = cx + 40

        self.mode = cfg.mode
        self.personalities = list(cfg.ai_personalities) or ["Random"] * 7

        self.players_st = widgets.Stepper((left, 150, 240, 52),
                                          list(range(2, 9)),
                                          cfg.num_players - 2, "Players (you + AI)",
                                          on_change=self._players_changed)
        self.chips_st = widgets.Stepper((left, 240, 240, 52), CHIP_OPTIONS,
                                        CHIP_OPTIONS.index(cfg.starting_chips)
                                        if cfg.starting_chips in CHIP_OPTIONS else 3,
                                        "Starting chips", fmt=theme.fmt_chips)
        bl_idx = next((i for i, b in enumerate(BLIND_OPTIONS)
                       if b == (cfg.small_blind, cfg.big_blind)), 2)
        self.blinds_st = widgets.Stepper((left, 330, 240, 52), BLIND_OPTIONS, bl_idx,
                                         "Blinds (SB/BB)", fmt=lambda b: f"{b[0]} / {b[1]}")
        self.diff_st = widgets.Stepper((left, 420, 240, 52),
                                       ["Easy", "Medium", "Hard"],
                                       ["Easy", "Medium", "Hard"].index(cfg.difficulty),
                                       "AI difficulty")
        self.blindup_st = widgets.Stepper((left, 510, 240, 52), BLINDUP_OPTIONS,
                                          BLINDUP_OPTIONS.index(cfg.blind_up_hands)
                                          if cfg.blind_up_hands in BLINDUP_OPTIONS else 1,
                                          "Blinds up every N hands")

        self.mode_btn_cash = widgets.Button((left, 70, 117, 46), "CASH",
                                            lambda: self._set_mode("cash"), size=24)
        self.mode_btn_tour = widgets.Button((left + 123, 70, 117, 46), "TOURNEY",
                                            lambda: self._set_mode("tournament"), size=24)

        self.perso_buttons: list[widgets.Button] = []
        self.col2 = col2
        self._build_perso_buttons()

        self.start_btn = widgets.Button((cx - 160, theme.H - 90, 320, 58),
                                        "START GAME", self.start,
                                        color=(34, 86, 50), size=30)
        self.back_btn = widgets.Button((24, 20, 110, 44), "< BACK",
                                       lambda: app.goto(MenuScreen(app)), size=22)

    def _set_mode(self, m):
        self.mode = m

    def _players_changed(self, v):
        self._build_perso_buttons()

    def _build_perso_buttons(self):
        self.perso_buttons = []
        n_ai = self.players_st.value - 1
        for i in range(n_ai):
            y = 150 + i * 58
            name = self.personalities[i]

            def cycle(idx=i):
                cur = PERSONALITY_ORDER.index(self.personalities[idx])
                self.personalities[idx] = PERSONALITY_ORDER[(cur + 1) % len(PERSONALITY_ORDER)]
                self._build_perso_buttons()

            self.perso_buttons.append(
                widgets.Button((self.col2 + 150, y, 200, 46), name, cycle, size=22,
                               tooltip="Click to change play style"))

    def start(self):
        cfg = GameConfig(
            mode=self.mode,
            num_players=self.players_st.value,
            starting_chips=self.chips_st.value,
            small_blind=self.blinds_st.value[0],
            big_blind=self.blinds_st.value[1],
            blind_up_hands=self.blindup_st.value,
            difficulty=self.diff_st.value,
            ai_personalities=self.personalities[:self.players_st.value - 1],
            study_feedback=self.study_feedback,
        )
        game = Game(cfg)
        from .game_screen import GameScreen
        self.app.goto(GameScreen(self.app, game))

    def handle(self, event):
        for w in [self.players_st, self.chips_st, self.blinds_st, self.diff_st,
                  self.mode_btn_cash, self.mode_btn_tour, self.start_btn,
                  self.back_btn] + self.perso_buttons + (
                      [self.blindup_st] if self.mode == "tournament" else []):
            w.handle(event)

    def update(self):
        pass

    def draw(self, surf):
        surf.fill(theme.BG)
        cx = theme.W // 2
        theme.text(surf, "GAME SETUP", 44, theme.GOLD, (cx, 34), align="center", bold=True)
        if self.study_feedback:
            theme.text(surf, "STUDY: coaching feedback after every decision", 20,
                       theme.TEAL, (cx, 70), align="center")
        self.back_btn.draw(surf)

        theme.text(surf, "Game mode", 24, theme.GREY,
                   (self.mode_btn_cash.rect.left, 44))
        for btn, mode in ((self.mode_btn_cash, "cash"), (self.mode_btn_tour, "tournament")):
            btn.color = (34, 86, 50) if self.mode == mode else theme.BG_PANEL_LIGHT
            btn.draw(surf)
        desc = ("Fixed blinds. Rebuy when you bust." if self.mode == "cash"
                else "Blinds rise. Lose your chips and you're out!")
        theme.text(surf, desc, 19, theme.GREY,
                   (self.mode_btn_cash.rect.left + 250, 86))

        for st in [self.players_st, self.chips_st, self.blinds_st, self.diff_st]:
            st.draw(surf)
        if self.mode == "tournament":
            self.blindup_st.draw(surf)

        theme.text(surf, "AI opponents", 24, theme.GREY, (self.col2, 124))
        n_ai = self.players_st.value - 1
        for i in range(n_ai):
            y = 150 + i * 58
            theme.text(surf, f"AI {i + 1}", 24, theme.WHITE, (self.col2, y + 14))
            theme.text(surf, "style:", 20, theme.GREY_DARK, (self.col2 + 80, y + 16))
        for b in self.perso_buttons:
            b.draw(surf)

        self.start_btn.draw(surf)


class SavedHandsScreen:
    def __init__(self, app):
        self.app = app
        self.hands = saves.list_hands()
        self.list = widgets.ScrollList((theme.W // 2 - 440, 110, 880, theme.H - 200), 86)
        self.list.items = self.hands
        self.back_btn = widgets.Button((24, 20, 110, 44), "< BACK",
                                       lambda: app.goto(MenuScreen(app)), size=22)
        self.delete_rects: list[tuple[pygame.Rect, int]] = []

    def handle(self, event):
        self.back_btn.handle(event)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for rect, idx in self.delete_rects:
                if rect.collidepoint(event.pos):
                    saves.delete_hand(self.hands[idx]["path"])
                    self.hands = saves.list_hands()
                    self.list.items = self.hands
                    return
        idx = self.list.handle(event)
        if idx is not None:
            doc = saves.load_hand(self.hands[idx]["path"])
            if doc:
                from .replay_screen import ReplayScreen
                self.app.goto(ReplayScreen(self.app, doc, self.hands[idx]["path"]))

    def update(self):
        pass

    def draw(self, surf):
        surf.fill(theme.BG)
        theme.text(surf, "SAVED HANDS", 44, theme.GOLD, (theme.W // 2, 40),
                   align="center", bold=True)
        self.back_btn.draw(surf)
        self.delete_rects = []
        if not self.hands:
            theme.text(surf, "No saved hands yet.", 28, theme.GREY,
                       (theme.W // 2, 300), align="center")
            theme.text(surf, 'Use "SAVE HAND" during a game to bookmark memorable hands.',
                       22, theme.GREY_DARK, (theme.W // 2, 340), align="center")
            return
        clip = surf.get_clip()
        surf.set_clip(self.list.rect)
        mouse = pygame.mouse.get_pos()
        for i, row in self.list.visible_rows():
            meta = self.hands[i]["meta"]
            r = row.inflate(-8, -10)
            hov = r.collidepoint(mouse)
            theme.rounded(surf, r, (38, 46, 62) if hov else (26, 32, 44), 10)
            theme.rounded(surf, r, theme.GOLD_DIM if hov else (50, 56, 70), 10, 1)
            when = time.strftime("%Y-%m-%d %H:%M",
                                 time.localtime(self.hands[i]["saved_at"]))
            title = f"Hand #{meta.get('hand_no', '?')}  -  {when}  -  {meta.get('mode', '')}"
            theme.text(surf, title, 24, theme.WHITE, (r.left + 160, r.top + 14), bold=True)
            winners = meta.get("winners", [])
            if winners:
                w = winners[0]
                wtxt = f"{w['name']} won {theme.fmt_chips(w['amount'])}"
                if w.get("hand"):
                    wtxt += f" with {w['hand']}"
                theme.text(surf, wtxt, 20, theme.GREY, (r.left + 160, r.top + 44))
            # hero cards preview
            for j, cs in enumerate(meta.get("hero_cards", [])[:2]):
                cardgfx.draw_card(surf, Card.from_str(cs),
                                  (r.left + 14 + j * 52, r.top + 6), 46)
            # delete button
            del_r = pygame.Rect(r.right - 46, r.top + 14, 36, 36)
            theme.rounded(surf, del_r, (70, 35, 35), 8)
            theme.text(surf, "X", 24, (220, 150, 150), del_r.center,
                       align="center", bold=True)
            self.delete_rects.append((del_r, i))
        surf.set_clip(clip)
        self.list.draw_scrollbar(surf)
