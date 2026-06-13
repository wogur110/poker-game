"""Headless full-app smoke test: drives menu -> setup -> several hands of play,
advisor clicks, bookmarking, save/resume and the replay viewer, with a fake
clock so animations resolve instantly.
"""
import os
import sys
import tempfile
import time as real_time
from pathlib import Path

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
_tmp = tempfile.mkdtemp(prefix="pokertest_")
os.environ["XDG_DATA_HOME"] = _tmp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# ---- fake clock: every call advances slightly; tests can jump it forward ----
import time


class FakeClock:
    def __init__(self):
        self.t = real_time.time()

    def __call__(self):
        self.t += 0.012
        return self.t

    def advance(self, dt):
        self.t += dt


clock = FakeClock()
time.time = clock

from poker import saves
from poker.game import GameConfig, Game
from ui.app import App
from ui.game_screen import GameScreen
from ui.screens import MenuScreen, SetupScreen, SavedHandsScreen
from ui.replay_screen import ReplayScreen


def frames(app, n=1, dt=0.12):
    for _ in range(n):
        clock.advance(dt)
        app.screen.update()
        app.screen.draw(app.screen_surf)


def wait_ai_threads(gs, timeout=5.0):
    t0 = real_time.time()
    while real_time.time() - t0 < timeout:
        if gs.ai_thread is None or not gs.ai_thread.is_alive():
            return
        real_time.sleep(0.02)


def human_auto_act(gs):
    """Press check/call (or fold) like a player would."""
    for b in gs.bar_buttons:
        if b.label.startswith(("CHECK", "CALL")):
            b.callback()
            return True
    for b in gs.bar_buttons:
        if b.label == "FOLD":
            b.callback()
            return True
    return False


def play_hands(app, gs, n_hands=3, max_frames=4000):
    done_hands = 0
    start_hand_no = gs.game.hand_no
    for i in range(max_frames):
        frames(app, 1)
        wait_ai_threads(gs)
        g = gs.game
        if g.game_over:
            return done_hands
        if gs.rebuy_buttons:
            gs.rebuy_buttons[0].callback()  # rebuy
            continue
        if gs.bar_buttons and gs.bar_for_seat is not None and g.to_act == 0:
            human_auto_act(gs)
        if g.hand_no - start_hand_no >= n_hands:
            return n_hands
    raise AssertionError(f"only played {gs.game.hand_no - start_hand_no} hands "
                         f"in {max_frames} frames")


def test_full_flow():
    app = App()
    assert isinstance(app.screen, MenuScreen)
    frames(app, 3)

    # menu -> setup
    app.screen.new_game()
    assert isinstance(app.screen, SetupScreen)
    frames(app, 3)
    setup = app.screen
    setup.players_st.set_index(4)  # 6 players
    setup.diff_st.set_index(0)     # easy = fastest sims
    setup.start()
    gs = app.screen
    assert isinstance(gs, GameScreen)

    # play a few hands with the advisor open
    gs.toggle_advisor()
    played = play_hands(app, gs, 3)
    print(f"played {played} hands OK (hand_no={gs.game.hand_no})")

    # advisor produced recommendations at some point during human turns
    # force one explicit advisor cycle now
    g = gs.game
    safety = 0
    while not (g.to_act == 0 and not g.hand_over) and safety < 3000:
        safety += 1
        frames(app, 1)
        wait_ai_threads(gs)
        if g.game_over:
            break
        if gs.rebuy_buttons:
            gs.rebuy_buttons[0].callback()
    if g.to_act == 0 and not g.hand_over:
        # wait for advisor thread
        t0 = real_time.time()
        while gs.advisor_recs in (None, "computing") and real_time.time() - t0 < 8:
            frames(app, 1)
            real_time.sleep(0.01)
        recs = gs.advisor_recs
        assert isinstance(recs, list) and recs, f"advisor recs: {recs}"
        assert all(r.reasons for r in recs)
        print(f"advisor OK: top={recs[0].label} [{recs[0].score}] "
              f"reasons={len(recs[0].reasons)}")
        # click the top recommendation
        gs._act(recs[0].action, recs[0].amount)
        frames(app, 5)

    # bookmark the current hand
    gs.bookmark_hand()
    played = play_hands(app, gs, 1)
    frames(app, 10)
    hands = saves.list_hands()
    assert hands, "bookmark was not saved"
    print(f"bookmark OK: {hands[0]['meta'].get('hand_no')}")

    # save + quit to menu, then resume
    gs.quit_to_menu()
    assert isinstance(app.screen, MenuScreen)
    assert saves.has_save()
    app.screen.continue_game()
    gs2 = app.screen
    assert isinstance(gs2, GameScreen)
    frames(app, 30)
    play_hands(app, gs2, 1)
    print("save/resume OK")

    # hand ranks overlay draws
    gs2.ranks.toggle()
    frames(app, 2)
    gs2.ranks.visible = False
    # pause menu draws
    gs2.toggle_pause()
    frames(app, 2)
    gs2.toggle_pause()

    # replay viewer: load the saved hand and step through every event
    from ui.screens import SavedHandsScreen as SH
    app.goto(SH(app))
    frames(app, 2)
    sh = app.screen
    assert sh.hands
    doc = saves.load_hand(sh.hands[0]["path"])
    app.goto(ReplayScreen(app, doc, sh.hands[0]["path"]))
    rp = app.screen
    steps = 0
    while rp.idx < len(rp.events):
        rp.next()
        frames(app, 1)
        steps += 1
        assert steps < 500
    rp.toggle_show_all()
    frames(app, 2)
    rp.prev()
    rp.prev()
    frames(app, 2)
    rp.toggle_auto()
    frames(app, 50, dt=1.0)
    print(f"replay OK ({steps} steps)")

    # tournament quick run: tiny stacks so it finishes fast
    cfg = GameConfig(mode="tournament", num_players=3, starting_chips=300,
                     small_blind=50, big_blind=100, blind_up_hands=2,
                     difficulty="Easy")
    # seeded so the "tournament reaches game_over" assert is deterministic and
    # never flakes a release build (the test gates the CI build)
    import random
    game = Game(cfg, random.Random(20240613))
    app.goto(GameScreen(app, game))
    gst = app.screen
    for i in range(15000):
        frames(app, 1)
        wait_ai_threads(gst)
        if game.game_over:
            break
        if gst.bar_buttons and gst.bar_for_seat is not None and game.to_act == 0:
            # go all-in to finish quickly
            for b in gst.bar_buttons:
                if b.label == "ALL-IN":
                    b.callback()
                    break
            else:
                human_auto_act(gst)
    assert game.game_over, "tournament did not finish"
    frames(app, 10)
    print("tournament OK (game over reached)")

    print("full flow OK")


def wait_for(app, cond, timeout=30.0):
    t0 = real_time.time()
    while real_time.time() - t0 < timeout:
        frames(app, 1)
        if cond():
            return True
        real_time.sleep(0.01)
    return False


def test_study_flow():
    import random
    app = App()
    from ui.screens import MenuScreen
    from ui.study_screen import StudyScreen, QuizScreen

    # main menu: STUDY entry + sound toggle persists
    menu = MenuScreen(app)
    app.goto(menu)
    frames(app, 2)
    assert any(b.label == "STUDY" for b in menu.buttons)
    before = saves.load_settings().get("sound", True)
    menu._toggle_sound()
    assert saves.load_settings().get("sound") == (not before)
    menu._toggle_sound()

    # study home: stats panel + review spots from the earlier bookmark
    app.goto(StudyScreen(app))
    frames(app, 3)
    assert app.screen.review_count > 0, "bookmarked hand not visible to study"

    # lesson quiz: answer two spots
    app.goto(QuizScreen(app, "lesson", None))
    qz = app.screen
    assert wait_for(app, lambda: qz.state == "ready"), "lesson spot never ready"
    assert qz.answer_buttons, "no answer options"
    qz.answer_buttons[0].callback()
    assert qz.state == "answered" and qz.result is not None
    frames(app, 3)
    qz._next()
    assert wait_for(app, lambda: qz.state in ("ready", "done"))
    print("lesson quiz OK")

    # random quiz (seeded)
    app.goto(QuizScreen(app, "random", "preflop", rng=random.Random(11)))
    qz = app.screen
    assert wait_for(app, lambda: qz.state == "ready", 60), "random spot never ready"
    assert qz.spot.category == "preflop"
    qz.answer_buttons[-1].callback()
    assert qz.state == "answered"
    frames(app, 3)
    print("random quiz OK")

    # review quiz from the bookmarked hand
    app.goto(QuizScreen(app, "review", None))
    qz = app.screen
    assert wait_for(app, lambda: qz.state in ("ready", "done"))
    if qz.state == "ready":
        qz.answer_buttons[0].callback()
        assert qz.state == "answered"
        frames(app, 3)
    print("review quiz OK")

    stats = saves.load_study_stats()
    assert sum(c["asked"] for c in stats["categories"].values()) >= 3

    # feedback game: coach panel appears after a hero action
    home = StudyScreen(app)
    app.goto(home)
    home.feedback_game()
    setup = app.screen
    assert setup.study_feedback
    setup.players_st.set_index(1)   # 3 players
    setup.diff_st.set_index(0)      # easy
    setup.start()
    gs = app.screen
    assert gs.feedback, "feedback flag not set on game screen"
    for i in range(4000):
        frames(app, 1)
        wait_ai_threads(gs)
        if gs.feedback_result is not None or gs.game.game_over:
            break
        if gs.rebuy_buttons:
            gs.rebuy_buttons[0].callback()
            continue
        if gs.bar_buttons and gs.bar_for_seat is not None and gs.game.to_act == 0:
            human_auto_act(gs)
    assert wait_for(app, lambda: gs.feedback_result is not None, 20), "no coach feedback"
    frames(app, 5)
    print("feedback game OK")

    import pygame
    pygame.quit()
    print("ALL UI TESTS PASSED")


if __name__ == "__main__":
    test_full_flow()
    test_study_flow()
