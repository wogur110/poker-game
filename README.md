# Poker Night — Offline Texas Hold'em (vs AI)

A no-limit Texas Hold'em game built on pygame. Play against AI opponents (1–7 of them)
with no internet connection, complete with card dealing, chip animations, and sound
effects just like a real poker table.

![table](shots/4_advisor.png)

## Download

**[Download the latest Windows build (PokerNight.exe) →](https://github.com/wogur110/poker-game/releases/latest)**

Grab `PokerNight.exe` from the [Releases page](https://github.com/wogur110/poker-game/releases)
and double-click to play — no install, no Python needed. The exe is built automatically
by GitHub Actions (see [Building an executable](#building-an-executable-exe) below).

## Features

- **2–8 player table** — 1 human + 1–7 AI
- **Cash game / Tournament** — cash games use fixed blinds + rebuys; tournaments use
  rising blinds + elimination
- **Probability-based AI** — Monte Carlo equity calculation + personalities (Tight / Loose /
  Aggressive / Passive / Balanced), 3 difficulty levels (Easy / Medium / Hard)
- **ADVISOR (recommended actions)** — every legal action on your turn is scored with
  win-rate and pot-odds reasoning. Click an action in the list to play it instantly
  (toggle with the Tab key)
- **STUDY mode** — train your decision making with graded quizzes: randomly
  generated spots, 15 curated lessons with notes, or a review of decisions from
  your own bookmarked hands. Filter by category (Preflop / Pot Odds / Draw Play /
  Bet or Check / All-in); per-category accuracy and best streak are saved. A
  **feedback game** mode coaches every decision you make during normal play
- **RANKS (hand-ranking chart)** — view all 10 hand rankings with example cards at the
  press of a button (H key)
- **SAVE HAND (hand bookmarks)** — save memorable hands and replay them later, stepping
  through the betting flow and card reveals one stage at a time (with an AI card-reveal toggle)
- **Save / continue** — automatic saving between hands + manual save from the pause menu;
  resume via CONTINUE on the main menu
- **Fully offline** — all data is stored locally only

## How to run

```bash
pip install -r requirements.txt
python main.py
```

Python 3.10 or newer is required.

## Building an executable (.exe)

### Automatic build (GitHub Actions)

The repository ships a workflow (`.github/workflows/build-windows.yml`) that builds the
Windows executable for you — no local Windows or Python setup needed:

- **Release build** — push a version tag and a GitHub Release is created automatically
  with `PokerNight.exe` attached as a downloadable asset:

  ```bash
  git tag v1.0
  git push origin v1.0
  ```

  The finished exe appears on the [Releases page](https://github.com/wogur110/poker-game/releases).

- **Manual build** — open the **Actions** tab → *Build Windows EXE* → **Run workflow**.
  The exe is uploaded as a build artifact you can download from the run's summary page.

Either way the workflow runs the full test suite first and self-tests the packaged exe,
so a broken build never ships.

### Local build

On Windows (build on the target OS to get an executable for that OS):

```bat
build.bat
```

When the build finishes, a single `dist\PokerNight.exe` file is produced (runs without a
console window). On Linux/macOS, use `./build.sh` to produce `dist/PokerNight`.

`PokerNight.exe --selftest` launches the game headlessly and exits — used by CI to verify
the packaged build actually starts.

## Controls

| Key / Button | Action |
|---|---|
| `F` / `C` / `R` / `A` | Fold / Check·Call / Raise / All-in |
| `Tab` | Toggle the ADVISOR panel |
| `H` | Open/close the hand-ranking chart |
| `Esc` | Pause menu (save, sound, quit) |
| SOUND button | Toggle sound effects (main menu, also in the pause menu) |
| Raise mode | Drag the slider or use the MIN / 1/2 POT / POT buttons; confirm with Enter |
| After a hand ends | Click NEXT HAND or auto-advance after 5 seconds (click the table to skip) |

## Save location

- Windows: `%APPDATA%\PokerNight\`
- Linux/macOS: `~/.local/share/PokerNight/`

`savegame.json` (continue), `hands/` (bookmarked hands), `settings.json` (settings)
and `study_stats.json` (study-mode statistics) are stored there.

## Project structure

```
poker/            Game engine (no UI, pure Python)
  cards.py        Cards / deck
  evaluator.py    7-card hand evaluator
  game.py         No-limit hold'em state machine (betting, side pots, blinds, hand history)
  ai.py           Monte Carlo equity + personality-based AI
  advisor.py      Recommended actions + reasoning generation
  study.py        Study mode: spot generation, grading, hand review
  study_scenarios.py  Curated study lessons (stacked-deck spots)
  saves.py        Save / load (JSON)
ui/               pygame UI
  table_view.py   Table renderer + event-driven animations (shared by game/replay)
  game_screen.py  Gameplay screen (action bar, ADVISOR, pause)
  replay_screen.py Saved-hand replay viewer
  study_screen.py Study home + quiz screens
  screens.py      Menu / game setup / saved-hand list
  cardgfx.py      Card & suit vector rendering (no image assets needed)
  sounds.py       Sound effects synthesized in code (no external files needed)
tests/            Engine fuzz tests + headless UI smoke tests
```

## Tests

```bash
python tests/test_engine.py        # Engine: hand rankings, equity, random 416-hand fuzzing, serialization
python tests/test_study.py         # Study mode: lessons, grading, spot generation, hand review
python tests/test_ui_headless.py   # UI: menu→game→ADVISOR→bookmark→continue→replay→study
```
