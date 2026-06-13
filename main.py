"""Poker Night - offline No-Limit Texas Hold'em vs AI.

Run with:  python main.py
"""
import os
import sys

# silence pygame's import banner before importing it
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

if getattr(sys, "frozen", False):
    os.chdir(os.path.dirname(sys.executable))


def _selftest() -> int:
    """Construct and render every screen headlessly, then exit.

    Used by CI to prove the packaged executable actually launches - it catches
    PyInstaller bundling gaps (a missing module only fails at runtime) without
    opening a window. Returns a process exit code.
    """
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import time
    import pygame
    from ui.app import App
    from ui.screens import SetupScreen
    from ui.study_screen import StudyScreen, QuizScreen
    from ui.game_screen import GameScreen
    from poker.game import Game, GameConfig

    app = App()

    def pump(n=4):
        for _ in range(n):
            app.screen.update()
            app.screen.draw(app.screen_surf)

    pump()                                   # main menu
    app.goto(StudyScreen(app)); pump()       # study home (+ stats/saves)

    # build a real quiz spot: exercises study_scenarios.build + the advisor
    # (evaluator / Monte-Carlo equity) inside the frozen bundle, not just imports
    quiz = QuizScreen(app, "lesson", None)
    app.goto(quiz)
    deadline = time.time() + 30
    while quiz.state == "loading" and time.time() < deadline:
        pump(1)
    pump()                                   # render the ready quiz (answer rows)

    app.goto(SetupScreen(app)); pump()       # game setup
    app.goto(GameScreen(app, Game(GameConfig(num_players=3, difficulty="Easy"))))
    pump(8)                                   # table, AI, advisor, table_view
    pygame.quit()
    print("selftest OK")
    return 0


def main():
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    from ui.app import App
    App().run()


if __name__ == "__main__":
    main()
