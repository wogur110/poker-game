"""Study mode UI: home screen (source / category / stats) and quiz screen."""
from __future__ import annotations

import random
import threading
import time

import pygame

from poker import saves, study, study_scenarios
from poker.game import FOLD, CHECK, CALL, RAISE, ALL_IN
from . import theme, widgets, sounds
from .table_view import TableState, TableRenderer
from .game_screen import wrap_text, BAR_Y

SOURCES = [
    ("random", "RANDOM SPOTS", "Endless generated decision spots"),
    ("lesson", "LESSONS", "Curated teaching spots with notes"),
    ("review", "MY HANDS", "Re-decide spots from bookmarked hands"),
]

TIER_COLORS = {"best": theme.GREEN, "good": theme.TEAL,
               "okay": theme.ORANGE, "mistake": theme.RED}
ANSWER_COLORS = {FOLD: (96, 40, 40), CHECK: (34, 86, 80), CALL: (36, 60, 100),
                 RAISE: (110, 70, 30), ALL_IN: (80, 50, 120)}


class StudyScreen:
    """Study home: pick a source and category, see persistent stats."""

    def __init__(self, app):
        self.app = app
        self.source = "random"
        self.stats = saves.load_study_stats()
        self.review_count = self._count_review_spots()

        cats = [None] + [k for k, _ in study.CATEGORIES]
        self.cat_st = widgets.Stepper(
            (90, 478, 380, 52), cats, 0, "Category",
            fmt=lambda c: "All categories" if c is None else study.CATEGORY_LABELS[c],
            wrap=True)

        self.source_buttons = []
        for i, (key, label, _desc) in enumerate(SOURCES):
            btn = widgets.Button((90, 150 + i * 92, 380, 56), label,
                                 lambda k=key: self._set_source(k), size=26)
            if key == "review" and self.review_count == 0:
                btn.enabled = False
            self.source_buttons.append(btn)

        self.start_btn = widgets.Button((90, 570, 380, 58), "START QUIZ",
                                        self.start_quiz, color=(34, 86, 50), size=28)
        self.feedback_btn = widgets.Button((90, 648, 380, 58), "FEEDBACK GAME",
                                           self.feedback_game, color=(40, 60, 90),
                                           size=26,
                                           tooltip="Play normally with instant coaching")
        self.back_btn = widgets.Button((24, 20, 110, 44), "< BACK",
                                       self.back, size=22)

    @staticmethod
    def _count_review_spots() -> int:
        n = 0
        for h in saves.list_hands():
            doc = saves.load_hand(h["path"])
            if doc:
                n += len(study.decision_points(doc.get("events") or []))
        return n

    def _set_source(self, key):
        self.source = key

    def start_quiz(self):
        self.app.goto(QuizScreen(self.app, self.source, self.cat_st.value))

    def feedback_game(self):
        from .screens import SetupScreen
        self.app.goto(SetupScreen(self.app, study_feedback=True))

    def back(self):
        from .screens import MenuScreen
        self.app.goto(MenuScreen(self.app))

    def handle(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.back()
            return
        for w in self.source_buttons + [self.cat_st, self.start_btn,
                                        self.feedback_btn, self.back_btn]:
            w.handle(event)

    def update(self):
        pass

    def draw(self, surf):
        surf.fill(theme.BG)
        cx = theme.W // 2
        theme.text(surf, "STUDY MODE", 44, theme.GOLD, (cx, 40), align="center",
                   bold=True)
        theme.text(surf, "Train your decisions - every spot is graded and explained",
                   20, theme.GREY, (cx, 78), align="center")
        self.back_btn.draw(surf)

        theme.text(surf, "Practice source", 24, theme.GREY, (90, 120))
        for btn, (key, _label, desc) in zip(self.source_buttons, SOURCES):
            btn.color = (34, 86, 50) if self.source == key else theme.BG_PANEL_LIGHT
            btn.draw(surf)
            extra = desc
            if key == "lesson":
                extra = f"{len(study_scenarios.LESSONS)} curated teaching spots"
            elif key == "review":
                extra = (f"{self.review_count} decisions from bookmarked hands"
                         if self.review_count else
                         "No bookmarked hands yet - use SAVE HAND in a game")
            theme.text(surf, extra, 18, theme.GREY_DARK,
                       (btn.rect.left + 6, btn.rect.bottom + 6))
        self.cat_st.draw(surf)
        self.start_btn.draw(surf)
        self.feedback_btn.draw(surf)
        theme.text(surf, "Feedback game: play a normal table, get coaching after",
                   17, theme.GREY_DARK, (90, 712))
        theme.text(surf, "every decision you make.", 17, theme.GREY_DARK, (90, 731))

        self._draw_stats(surf)

    def _draw_stats(self, surf):
        panel = pygame.Rect(560, 120, 630, 590)
        theme.rounded(surf, panel, theme.BG_PANEL, 14)
        theme.rounded(surf, panel, theme.GOLD_DIM, 14, 2)
        theme.text(surf, "YOUR RESULTS", 28, theme.GOLD,
                   (panel.centerx, panel.top + 26), align="center", bold=True)
        cats = self.stats.get("categories", {})
        total_asked = sum(c.get("asked", 0) for c in cats.values())
        total_correct = sum(c.get("correct", 0) for c in cats.values())
        if not total_asked:
            theme.text(surf, "No answers yet.", 24, theme.GREY,
                       (panel.centerx, panel.top + 220), align="center")
            theme.text(surf, "Start a quiz - correct answers (BEST or GOOD picks)",
                       19, theme.GREY_DARK, (panel.centerx, panel.top + 256),
                       align="center")
            theme.text(surf, "are tracked per category so you can find weak spots.",
                       19, theme.GREY_DARK, (panel.centerx, panel.top + 278),
                       align="center")
            return
        y = panel.top + 70
        for key, label in study.CATEGORIES:
            c = cats.get(key, {"asked": 0, "correct": 0})
            asked, corr = c.get("asked", 0), c.get("correct", 0)
            theme.text(surf, label, 23, theme.WHITE, (panel.left + 30, y), bold=True)
            bar = pygame.Rect(panel.left + 200, y + 2, 280, 18)
            theme.rounded(surf, bar, theme.BG, 9)
            if asked:
                fill = bar.copy()
                fill.width = max(8, int(bar.width * corr / asked))
                pct = corr / asked
                col = (theme.GREEN if pct >= 0.7 else
                       theme.ORANGE if pct >= 0.4 else theme.RED)
                theme.rounded(surf, fill, col, 9)
            theme.rounded(surf, bar, theme.GREY_DARK, 9, 1)
            txt = f"{corr}/{asked}" + (f"  ({corr * 100 // asked}%)" if asked else "")
            theme.text(surf, txt if asked else "-", 21, theme.GREY,
                       (bar.right + 16, y), bold=False)
            y += 58
        y += 14
        pygame.draw.line(surf, (60, 66, 80), (panel.left + 30, y),
                         (panel.right - 30, y), 1)
        y += 18
        theme.text(surf, f"Total: {total_correct}/{total_asked} correct "
                   f"({total_correct * 100 // max(1, total_asked)}%)",
                   24, theme.WHITE, (panel.left + 30, y), bold=True)
        theme.text(surf, f"Best streak: {self.stats.get('best_streak', 0)}", 24,
                   theme.YELLOW, (panel.left + 30, y + 36), bold=True)


# =========================================================================== quiz

class QuizScreen:
    """Present spots, take an answer, grade it against the advisor."""

    def __init__(self, app, source: str, category: str | None,
                 rng: random.Random | None = None):
        self.app = app
        self.source = source
        self.category = category
        self.rng = rng or random.Random()
        self.renderer = TableRenderer()

        self.state = "loading"     # loading | ready | answered | done
        self.spot: study.Spot | None = None
        self.table: TableState | None = None
        self.result: study.GradeResult | None = None
        self.past_grade = None
        self.answer_buttons: list[widgets.Button] = []
        self.result_buttons: list[widgets.Button] = []
        self.asked = 0
        self.correct_n = 0
        self.streak = 0

        self.end_btn = widgets.Button((1146, 10, 122, 38), "END", self.quit, size=22)

        # source iteration state (consumed by the generator thread)
        self._lessons = (study_scenarios.lessons_for(category)
                         if source == "lesson" else [])
        self._lesson_idx = 0
        self._review: list | None = None
        self._review_idx = 0
        self._gen_id = 0
        self._generated = None     # next Spot, or "exhausted"
        self._start_generation()

    # ----------------------------------------------------------- generation

    def _start_generation(self):
        self._gen_id += 1
        self._generated = None
        threading.Thread(target=self._generate, args=(self._gen_id,),
                         daemon=True).start()

    def _generate(self, gid):
        try:
            spot = self._next_spot()
            if spot is not None:
                study.prepare(spot, self.rng)
        except Exception:
            spot = None
        if gid == self._gen_id:
            self._generated = spot if spot is not None else "exhausted"

    def _next_spot(self):
        if self.source == "lesson":
            if self._lesson_idx >= len(self._lessons):
                return None
            lesson = self._lessons[self._lesson_idx]
            self._lesson_idx += 1
            return study_scenarios.build(lesson, random.Random(self._lesson_idx))
        if self.source == "review":
            if self._review is None:
                spots = []
                for h in saves.list_hands():
                    doc = saves.load_hand(h["path"])
                    if doc:
                        spots.extend(study.review_spots(doc, self.category))
                self._review = spots
            if self._review_idx >= len(self._review):
                return None
            spot = self._review[self._review_idx]
            self._review_idx += 1
            return spot
        return study.generate_random_spot(self.rng, self.category)

    def _adopt(self, spot: study.Spot):
        self.spot = spot
        self.result = None
        self.past_grade = None
        self.table = TableState()
        for ev in spot.events:
            self.table.apply(ev, animate=False)
        self.table.turn_seat = 0
        self._build_answers()
        self.state = "ready"
        self._start_generation()   # prefetch the next spot in the background

    def _build_answers(self):
        recs = self.spot.recs or []
        order = {FOLD: 0, CHECK: 1, CALL: 1, RAISE: 2, ALL_IN: 3}
        opts = sorted(recs, key=lambda r: (order.get(r.action, 2), r.amount))
        n = max(1, len(opts))
        w = min(230, (theme.W - 60 - (n - 1) * 12) // n)
        self.answer_buttons = []
        x = 30
        for rec in opts:
            self.answer_buttons.append(widgets.Button(
                (x, BAR_Y + 14, w, 54), rec.label,
                lambda r=rec: self._answer(r),
                color=ANSWER_COLORS.get(rec.action, theme.BG_PANEL_LIGHT), size=23))
            x += w + 12

    # -------------------------------------------------------------- answers

    def _answer(self, rec):
        if self.state != "ready":
            return
        res = study.grade(self.spot.recs, rec.action, rec.amount)
        if res is None:
            return
        self.result = res
        self.asked += 1
        if res.correct:
            self.correct_n += 1
            self.streak += 1
            sounds.play("win")
        else:
            self.streak = 0
            sounds.play("fold")
        saves.record_study_result(self.spot.category, res.correct, self.streak)
        if self.spot.past:
            self.past_grade = study.grade(self.spot.recs, *self.spot.past)
        self.state = "answered"
        self._build_result_buttons()

    def _build_result_buttons(self):
        panel = self._result_panel_rect()
        self.result_buttons = [
            widgets.Button((panel.centerx - 250, panel.bottom - 76, 230, 54),
                           "NEXT SPOT", self._next, color=(34, 86, 50), size=26),
            widgets.Button((panel.centerx + 20, panel.bottom - 76, 230, 54),
                           "END QUIZ", self.quit, size=26),
        ]

    def _next(self):
        if self._generated == "exhausted":
            self.state = "done"
            self._build_done_buttons()
        elif self._generated is not None:
            self._adopt(self._generated)
        else:
            self.state = "loading"

    def _build_done_buttons(self):
        cx = theme.W // 2
        self.result_buttons = [
            widgets.Button((cx - 250, 520, 230, 54), "RESTART",
                           lambda: self.app.goto(QuizScreen(
                               self.app, self.source, self.category)),
                           color=(34, 86, 50), size=26),
            widgets.Button((cx + 20, 520, 230, 54), "BACK TO STUDY", self.quit,
                           size=24),
        ]

    def quit(self):
        self.app.goto(StudyScreen(self.app))

    # ----------------------------------------------------------------- loop

    def handle(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.quit()
                return
            if event.key == pygame.K_RETURN and self.state == "answered":
                self._next()
                return
        self.end_btn.handle(event)
        if self.state == "ready":
            for b in list(self.answer_buttons):
                b.handle(event)
        elif self.state in ("answered", "done"):
            for b in list(self.result_buttons):
                b.handle(event)

    def update(self):
        if self.state == "loading" and self._generated is not None:
            if self._generated == "exhausted":
                self.state = "done"
                self._build_done_buttons()
            else:
                self._adopt(self._generated)

    # ----------------------------------------------------------------- draw

    def draw(self, surf):
        if self.table is not None:
            self.renderer.draw(surf, self.table)
        else:
            surf.fill(theme.BG)
        self._draw_header(surf)
        self._draw_side_panel(surf)
        self._draw_bar(surf)
        if self.state == "answered":
            self._draw_result(surf)
        elif self.state == "done":
            self._draw_done(surf)

    def _draw_header(self, surf):
        cx = theme.W // 2
        cat = (study.CATEGORY_LABELS.get(self.category, "All")
               if self.category else "All categories")
        theme.text(surf, f"STUDY QUIZ - {cat}", 24, theme.GOLD, (cx, 14),
                   align="midtop", bold=True)
        theme.text(surf, f"Score {self.correct_n}/{self.asked}    Streak {self.streak}",
                   20, theme.GREY, (cx, 40), align="midtop")
        self.end_btn.draw(surf)

    def _draw_side_panel(self, surf):
        if self.spot is None:
            return
        panel = pygame.Rect(theme.W - 420, 58, 408, BAR_Y - 70)
        s = pygame.Surface(panel.size, pygame.SRCALPHA)
        theme.rounded(s, s.get_rect(), (14, 18, 26, 235), 12)
        theme.rounded(s, s.get_rect(), theme.GOLD_DIM, 12, 2)
        surf.blit(s, panel)
        theme.text(surf, self.spot.title, 23, theme.GOLD,
                   (panel.centerx, panel.top + 18), align="center", bold=True)
        theme.text(surf, study.CATEGORY_LABELS.get(self.spot.category, ""),
                   19, theme.TEAL, (panel.centerx, panel.top + 42), align="center")
        from poker import advisor
        theme.text(surf, advisor.summary_line(self.spot.game, 0), 18, theme.GREY,
                   (panel.centerx, panel.top + 66), align="center")
        pygame.draw.line(surf, (60, 66, 80), (panel.left + 16, panel.top + 84),
                         (panel.right - 16, panel.top + 84), 1)
        lines = study.history_lines(self.spot.events)
        max_lines = (panel.height - 104) // 19
        if len(lines) > max_lines:
            lines = ["..."] + lines[-(max_lines - 1):]
        y = panel.top + 94
        for ln in lines:
            col = theme.TEAL if ln.startswith("---") else theme.GREY
            theme.text(surf, ln, 18, col, (panel.left + 18, y))
            y += 19

    def _draw_bar(self, surf):
        bar = pygame.Rect(0, BAR_Y, theme.W, theme.H - BAR_Y)
        theme.rounded(surf, bar, (12, 15, 21), 0)
        pygame.draw.line(surf, (50, 56, 70), (0, BAR_Y), (theme.W, BAR_Y), 2)
        if self.state == "ready":
            for b in self.answer_buttons:
                b.draw(surf)
            theme.text(surf, "Your move - every option is graded", 18,
                       theme.GREY_DARK, (30, BAR_Y + 80))
        elif self.state == "loading":
            dots = "." * (1 + int(time.time() * 2.5) % 3)
            theme.text(surf, f"Preparing spot{dots}", 28, theme.TEAL,
                       (30, BAR_Y + 30))
        elif self.state == "answered" and self.result:
            theme.text(surf, f"{self.result.label}  -  press ENTER for the next spot",
                       24, TIER_COLORS.get(self.result.tier, theme.GREY),
                       (30, BAR_Y + 32), bold=True)

    def _draw_result(self, surf):
        res = self.result
        dim = pygame.Surface((theme.W, theme.H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 150))
        surf.blit(dim, (0, 0))
        panel = self._result_panel_rect()
        theme.rounded(surf, panel, theme.BG_PANEL, 14)
        theme.rounded(surf, panel, TIER_COLORS.get(res.tier, theme.GOLD_DIM), 14, 3)

        col = TIER_COLORS.get(res.tier, theme.WHITE)
        theme.text(surf, res.label, 42, col, (panel.centerx, panel.top + 38),
                   align="center", bold=True)
        if res.diff == 0:
            sub = f"{res.picked.label} ({res.picked.score}) was the top play"
        else:
            sub = (f"You: {res.picked.label} ({res.picked.score})   -   "
                   f"Best: {res.best.label} ({res.best.score})")
        theme.text(surf, sub, 24, theme.WHITE, (panel.centerx, panel.top + 76),
                   align="center", bold=True)

        fnt = theme.font(20)
        y = panel.top + 112
        theme.text(surf, "Why:", 21, theme.GOLD, (panel.left + 36, y), bold=True)
        y += 26
        n_reasons = 0
        for reason in res.best.reasons:
            for ln in wrap_text(reason, fnt, panel.width - 90):
                theme.text(surf, ln, 20, theme.GREY, (panel.left + 50, y))
                y += 22
                n_reasons += 1
            if n_reasons >= 6:
                break
        if res.diff > 0 and res.picked.reasons:
            y += 8
            theme.text(surf, "Your pick:", 21, theme.GOLD, (panel.left + 36, y),
                       bold=True)
            y += 26
            for ln in wrap_text(res.picked.reasons[-1], fnt, panel.width - 90)[:2]:
                theme.text(surf, ln, 20, theme.GREY, (panel.left + 50, y))
                y += 22
        if self.spot.note:
            y += 10
            for ln in wrap_text(self.spot.note, fnt, panel.width - 70)[:5]:
                theme.text(surf, ln, 20, (212, 190, 130), (panel.left + 36, y))
                y += 22
        if self.past_grade:
            y += 10
            theme.text(surf,
                       f"At the table you played {self.past_grade.picked.label} "
                       f"- {self.past_grade.label}", 20, theme.TEAL,
                       (panel.left + 36, y))
        for b in self.result_buttons:
            b.draw(surf)

    @staticmethod
    def _result_panel_rect() -> pygame.Rect:
        panel = pygame.Rect(0, 0, 660, 560)
        panel.center = (theme.W // 2, theme.H // 2)
        return panel

    def _draw_done(self, surf):
        dim = pygame.Surface((theme.W, theme.H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 170))
        surf.blit(dim, (0, 0))
        cx = theme.W // 2
        theme.text(surf, "QUIZ COMPLETE", 52, theme.GOLD, (cx, 330),
                   align="center", bold=True)
        if self.asked:
            theme.text(surf, f"{self.correct_n}/{self.asked} correct "
                       f"({self.correct_n * 100 // self.asked}%)", 30,
                       theme.WHITE, (cx, 395), align="center")
        else:
            theme.text(surf, "No spots available for this selection.", 26,
                       theme.GREY, (cx, 395), align="center")
            if self.source == "review":
                theme.text(surf, "Bookmark hands with SAVE HAND during a game first.",
                           20, theme.GREY_DARK, (cx, 430), align="center")
        if not self.result_buttons:
            self._build_done_buttons()
        for b in self.result_buttons:
            b.draw(surf)
