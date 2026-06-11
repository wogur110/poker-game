"""Poker Night - offline No-Limit Texas Hold'em vs AI.

Run with:  python main.py
"""
import os
import sys

# silence pygame's import banner before importing it
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

if getattr(sys, "frozen", False):
    os.chdir(os.path.dirname(sys.executable))


def main():
    from ui.app import App
    App().run()


if __name__ == "__main__":
    main()
