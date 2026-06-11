"""Render each screen headlessly and save PNGs for visual inspection."""
import os
import sys
import tempfile
import time as real_time
from pathlib import Path

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="pokershot_")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import time


class FakeClock:
    def __init__(self):
        self.t = real_time.time()

    def __call__(self):
        self.t += 0.008
        return self.t

    def advance(self, dt):
        self.t += dt


clock = FakeClock()
time.time = clock

import pygame
import random
from poker import saves
from poker.game import Game, GameConfig
from ui.app import App
from ui.screens import SetupScreen, SavedHandsScreen
from ui.game_screen import GameScreen
from ui.replay_screen import ReplayScreen

OUT = Path(__file__).resolve().parent.parent / "shots"
OUT.mkdir(exist_ok=True)


def frames(app, n=1, dt=0.1):
    for _ in range(n):
        clock.advance(dt)
        app.screen.update()
        app.screen.draw(app.screen_surf)


def shot(app, name):
    app.screen.draw(app.screen_surf)
    pygame.image.save(app.screen_surf, str(OUT / f"{name}.png"))
    print("saved", name)


def wait_ai(gs):
    t0 = real_time.time()
    while real_time.time() - t0 < 5:
        if gs.ai_thread is None or not gs.ai_thread.is_alive():
            return
        real_time.sleep(0.02)


app = App()
frames(app, 3)
shot(app, "1_menu")

app.screen.new_game()
frames(app, 2)
shot(app, "2_setup")

# deterministic-ish mid-hand game state
random.seed(11)
cfg = GameConfig(num_players=6, starting_chips=10000, difficulty="Easy")
game = Game(cfg, random.Random(11))
app.goto(GameScreen(app, game))
gs = app.screen

# play until it's hero's turn on a postflop street with a decent pot
for i in range(2500):
    frames(app, 1)
    wait_ai(gs)
    if game.game_over:
        break
    if gs.rebuy_buttons:
        gs.rebuy_buttons[0].callback()
        continue
    if gs.bar_buttons and gs.bar_for_seat is not None and game.to_act == 0:
        if len(game.board) >= 3:
            break
        for b in gs.bar_buttons:
            if b.label.startswith(("CHECK", "CALL")):
                b.callback()
                break
        else:
            gs._act("fold", 0)

frames(app, 3, dt=0.05)
shot(app, "3_table")

gs.toggle_advisor()
t0 = real_time.time()
while gs.advisor_recs in (None, "computing") and real_time.time() - t0 < 10:
    frames(app, 1, dt=0.02)
    real_time.sleep(0.01)
frames(app, 2, dt=0.02)
shot(app, "4_advisor")
gs.toggle_advisor()

for b in gs.bar_buttons:
    if b.label.startswith("RAISE") or b.label.startswith("BET"):
        b.callback()
        break
frames(app, 2, dt=0.02)
shot(app, "5_raise")
if gs.raise_mode:
    gs._cancel_raise()

gs.ranks.visible = True
frames(app, 1, dt=0.02)
shot(app, "6_ranks")
gs.ranks.visible = False

gs.toggle_pause()
frames(app, 1, dt=0.02)
shot(app, "7_pause")
gs.toggle_pause()

# finish hand for showdown-ish state + bookmark for replay shots
gs.bookmark_hand()
hand_no = game.hand_no
for i in range(3000):
    frames(app, 1)
    wait_ai(gs)
    if game.hand_no != hand_no or game.hand_over or game.game_over:
        break
    if gs.rebuy_buttons:
        break
    if gs.bar_buttons and gs.bar_for_seat is not None and game.to_act == 0:
        for b in gs.bar_buttons:
            if b.label.startswith(("CHECK", "CALL")):
                b.callback()
                break
        else:
            gs._act("fold", 0)
frames(app, 2, dt=0.05)
shot(app, "8_showdown")

frames(app, 120)
app.goto(SavedHandsScreen(app))
frames(app, 2)
shot(app, "9_savedhands")

sh = app.screen
if sh.hands:
    doc = saves.load_hand(sh.hands[0]["path"])
    app.goto(ReplayScreen(app, doc, sh.hands[0]["path"]))
    rp = app.screen
    for _ in range(min(14, len(rp.events))):
        rp.next()
    rp.toggle_show_all()
    frames(app, 2, dt=0.05)
    shot(app, "10_replay")

# ----------------------------------------------------------------- study mode
from ui.study_screen import StudyScreen, QuizScreen

saves.save_study_stats({"categories": {
    "preflop": {"asked": 9, "correct": 7},
    "pot_odds": {"asked": 6, "correct": 3},
    "draws": {"asked": 4, "correct": 2},
    "betting": {"asked": 5, "correct": 4},
    "allin": {"asked": 2, "correct": 1}},
    "best_streak": 5})
app.goto(StudyScreen(app))
frames(app, 2)
shot(app, "11_study_home")

app.goto(QuizScreen(app, "lesson", "draws"))
qz = app.screen
t0 = real_time.time()
while qz.state != "ready" and real_time.time() - t0 < 30:
    frames(app, 1, dt=0.02)
    real_time.sleep(0.01)
frames(app, 2, dt=0.02)
shot(app, "12_quiz")

best = max(qz.spot.recs, key=lambda r: r.score)
qz._answer(best)
frames(app, 2, dt=0.02)
shot(app, "13_quiz_result")

# feedback (coach) game
cfg = GameConfig(num_players=3, starting_chips=10000, difficulty="Easy",
                 study_feedback=True)
game = Game(cfg, random.Random(5))
app.goto(GameScreen(app, game))
gs = app.screen
for i in range(2000):
    frames(app, 1, dt=0.05)
    wait_ai(gs)
    if gs.feedback_result is not None or game.game_over:
        break
    if gs.rebuy_buttons:
        gs.rebuy_buttons[0].callback()
        continue
    if gs.bar_buttons and gs.bar_for_seat is not None and game.to_act == 0:
        for b in gs.bar_buttons:
            if b.label.startswith(("CHECK", "CALL")):
                b.callback()
                break
        else:
            gs._act("fold", 0)
t0 = real_time.time()
while gs.feedback_result is None and real_time.time() - t0 < 15:
    frames(app, 1, dt=0.02)
    real_time.sleep(0.01)
frames(app, 1, dt=0.02)
shot(app, "14_feedback")

pygame.quit()
print("done")
