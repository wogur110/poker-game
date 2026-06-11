"""Curated study lessons: hand-authored decision spots built on the real engine.

Each Lesson stacks the deck (hero cards + board), replays a scripted betting
sequence and stops on the hero's turn, so pots and positions are always
engine-consistent. Lessons are graded by the same advisor as the rest of the
game; notes teach the underlying concept.

Table positions: blinds 50/100. With button seat B, SB = B+1, BB = B+2 and
preflop action starts at B+3 (3+ players). Hero is always seat 0.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .cards import Card, FULL_DECK, Deck
from .game import Game, GameConfig, FOLD, CHECK, CALL, RAISE, ALL_IN
from .study import Spot, classify

A = lambda *s: list(s)  # noqa: E731 - compact card lists below


@dataclass
class Lesson:
    title: str
    category: str
    note: str
    hero: list                  # hero hole cards, e.g. ["As", "Ah"]
    board: list = field(default_factory=list)  # cards on board at the decision
    players: int = 4            # hero + AI count
    chips: int = 10000
    button: int = 0             # dealer seat at hand start
    script: list = field(default_factory=list)  # (seat, action, amount) before hero's turn


LESSONS = [
    Lesson(
        title="Premium pair under the gun",
        category="preflop", players=4, button=1,
        hero=A("As", "Ah"),
        script=[],
        note=("With AA, raising is almost always best: it builds the pot while "
              "you are a huge favourite and stops the blinds from seeing a free "
              "flop. Limping invites multiway pots where aces win less often."),
    ),
    Lesson(
        title="Junk facing a raise",
        category="preflop", players=4, button=0,
        hero=A("7s", "2h"),
        script=[(3, RAISE, 300)],
        note=("72 offsuit is the weakest starting hand. Facing a raise it has "
              "neither the equity nor the playability to continue - folding "
              "costs nothing and saves your stack for real spots."),
    ),
    Lesson(
        title="AK suited meets a 3-bet",
        category="preflop", players=4, button=1,
        hero=A("As", "Ks"),
        script=[(0, RAISE, 250), (1, RAISE, 750), (2, FOLD, 0), (3, FOLD, 0)],
        note=("AK suited plays great against a 3-bet: you block AA/KK and have "
              "good equity against the re-raiser's range. Folding is far too "
              "tight; continuing (call or 4-bet) is standard."),
    ),
    Lesson(
        title="Small pair, big dreams",
        category="preflop", players=4, button=0,
        hero=A("5h", "5d"),
        script=[(3, RAISE, 300)],
        note=("Small pairs mostly miss the flop, but when they hit a set they "
              "win big pots. Calling 300 with deep stacks gives excellent "
              "implied odds (~12% to flop a set, paid off by big hands)."),
    ),
    Lesson(
        title="Nut flush draw faces a bet",
        category="draws", players=3, button=0,
        hero=A("Ah", "9h"), board=A("Kh", "7h", "2s"),
        script=[(0, CALL, 0), (1, FOLD, 0), (2, CHECK, 0), (2, RAISE, 200)],
        note=("Nine outs to the nut flush is roughly 35% by the river - far "
              "more than this small bet demands, so continuing is clearly "
              "profitable. Calling keeps worse hands in; raising as a "
              "semi-bluff adds fold equity."),
    ),
    Lesson(
        title="Open-ender, full price",
        category="draws", players=3, button=0,
        hero=A("9c", "8c"), board=A("Th", "7d", "2c"),
        script=[(0, CALL, 0), (1, FOLD, 0), (2, CHECK, 0), (2, RAISE, 250)],
        note=("An open-ended straight draw has 8 outs (~31% by the river). "
              "Count the price first; when it is close, implied odds (stacks "
              "left behind) and fold equity from raising tip the decision."),
    ),
    Lesson(
        title="Top pair: bet for value",
        category="betting", players=3, button=0,
        hero=A("Ks", "Qs"), board=A("Kh", "8d", "3c"),
        script=[(0, RAISE, 250), (1, FOLD, 0), (2, CALL, 0), (2, CHECK, 0)],
        note=("Top pair good kicker on a dry board is a clear value bet: worse "
              "kings, eights and draws can pay you. Checking lets weaker hands "
              "see a free card and keeps the pot small when you are ahead."),
    ),
    Lesson(
        title="Big cards, missed flop",
        category="betting", players=3, button=0,
        hero=A("Ac", "Kh"), board=A("9d", "6s", "2h"),
        script=[(0, RAISE, 250), (1, FOLD, 0), (2, CALL, 0), (2, CHECK, 0)],
        note=("AK missed, but ace-high still wins plenty of showdowns "
              "heads-up. A continuation bet can take the pot right away; "
              "checking realises your equity cheaply. A close spot - both "
              "lines are playable."),
    ),
    Lesson(
        title="Middle pair under pressure",
        category="pot_odds", players=3, button=0,
        hero=A("8h", "8c"), board=A("Kd", "5s", "2c"),
        script=[(0, RAISE, 250), (1, FOLD, 0), (2, CALL, 0), (2, RAISE, 300)],
        note=("Calling 300 to win 850 needs about 26% equity. An underpair to "
              "the king beats bluffs and draws but loses to any king - count "
              "the price, not your attachment to the hand."),
    ),
    Lesson(
        title="Two pair raises the turn",
        category="pot_odds", players=3, button=0,
        hero=A("Ks", "Qs"), board=A("Kh", "Qd", "7c", "3d"),
        script=[(0, RAISE, 250), (1, FOLD, 0), (2, CALL, 0),
                (2, CHECK, 0), (0, RAISE, 300), (2, CALL, 0),
                (2, RAISE, 600)],
        note=("Top two pair is far ahead of the one-pair hands that bet into "
              "you. Raise to charge draws and grow the pot, or call to keep "
              "bluffs bluffing - both win money. Just never fold here."),
    ),
    Lesson(
        title="Missed it all on the river",
        category="pot_odds", players=3, button=0,
        hero=A("6h", "5h"), board=A("Kh", "9h", "2s", "7c", "Qd"),
        script=[(0, RAISE, 250), (1, FOLD, 0), (2, CALL, 0),
                (2, CHECK, 0), (0, RAISE, 300), (2, CALL, 0),
                (2, CHECK, 0), (0, CHECK, 0), (2, RAISE, 700)],
        note=("The flush missed and six-high can never win at showdown. With "
              "zero equity the question is only fold or bluff-raise - and "
              "bluffing a river bettor needs a strong read. Folding is the "
              "discipline that protects your win rate."),
    ),
    Lesson(
        title="The nuts - choose a size",
        category="betting", players=3, button=0,
        hero=A("Ah", "Qh"), board=A("Kh", "9h", "2h", "7c", "2d"),
        script=[(0, RAISE, 250), (1, FOLD, 0), (2, CALL, 0),
                (2, CHECK, 0), (0, RAISE, 300), (2, CALL, 0),
                (2, CHECK, 0), (0, CHECK, 0), (2, CHECK, 0)],
        note=("With the nut flush on the river the only question is sizing: "
              "bet an amount a worse hand can pay. Checking back the nuts wins "
              "the minimum - the river is your last chance to get value."),
    ),
    Lesson(
        title="Pot-size bet, bluff catcher",
        category="pot_odds", players=3, button=0,
        hero=A("9s", "9c"), board=A("Ah", "Kd", "7c", "4s", "Jd"),
        script=[(0, RAISE, 250), (1, FOLD, 0), (2, CALL, 0),
                (2, CHECK, 0), (0, CHECK, 0),
                (2, CHECK, 0), (0, CHECK, 0), (2, RAISE, 1150)],
        note=("Against a big river bet a middle pair only beats bluffs. You "
              "need about a third of the pot in equity to call - ask how many "
              "missed draws or worse hands would really bet this big."),
    ),
    Lesson(
        title="Blind defence vs a shove",
        category="allin", players=4, button=3, chips=1200,
        hero=A("Ah", "Qh"),
        script=[(2, FOLD, 0), (3, ALL_IN, 0)],
        note=("Calling a shove is pure pot odds: here you need roughly 46% "
              "equity. AQ suited is comfortably above that against a button "
              "shoving range - but against a tight player who only shoves "
              "premiums, the same call burns money. Adjust to the shover."),
    ),
    Lesson(
        title="Top pair faces the shove",
        category="allin", players=3, button=0, chips=4000,
        hero=A("Kh", "Qd"), board=A("Kc", "8h", "4d"),
        script=[(0, RAISE, 250), (1, FOLD, 0), (2, CALL, 0),
                (2, CHECK, 0), (0, RAISE, 300), (2, ALL_IN, 0)],
        note=("Calling here is for your whole stack, so pot odds and the "
              "check-raiser's range both matter. Top pair is often good "
              "against draws and worse pairs - but this is the exact spot "
              "where stack discipline is won or lost."),
    ),
]


# ---------------------------------------------------------------- deck rig

class _StackedGame(Game):
    """Game whose first hand is dealt from a prearranged deck."""

    def __init__(self, cfg: GameConfig, rng: random.Random, order: list[str]):
        self._deck_order = order
        super().__init__(cfg, rng)

    def _make_deck(self) -> Deck:
        return Deck(order=list(self._deck_order))


def _stacked_deck(rng: random.Random, hero: list[str], board: list[str],
                  n_players: int) -> list[str]:
    """Deck order (draw = pop from the END) dealing hero+board as specified."""
    known = {Card.from_str(c) for c in list(hero) + list(board)}
    rest = [c for c in FULL_DECK if c not in known]
    rng.shuffle(rest)
    ai_cards = [rest.pop() for _ in range((n_players - 1) * 2)]
    draw_seq = ([Card.from_str(c) for c in hero] + ai_cards
                + [Card.from_str(c) for c in board])
    order = rest + list(reversed(draw_seq))
    return [c.to_str() for c in order]


def build(lesson: Lesson, rng: random.Random | None = None) -> Spot:
    """Replay one lesson on the engine and freeze it at the hero's decision."""
    rng = rng or random.Random(0)
    n = lesson.players
    cfg = GameConfig(mode="cash", num_players=n, starting_chips=lesson.chips,
                     small_blind=50, big_blind=100, difficulty="Medium",
                     ai_personalities=["Balanced"] * (n - 1))
    order = _stacked_deck(rng, lesson.hero, lesson.board, n)
    g = _StackedGame(cfg, rng, order)
    g.button = (lesson.button - 1) % n  # start_hand advances to lesson.button
    g.start_hand()
    for seat, action, amount in lesson.script:
        assert g.to_act == seat, (f"{lesson.title}: script expects seat {seat} "
                                  f"but seat {g.to_act} is to act")
        g.apply_action(seat, action, amount)
    assert g.to_act == 0 and not g.hand_over, f"{lesson.title}: hero not to act"
    assert [c.to_str() for c in g.board] == list(lesson.board), \
        f"{lesson.title}: board mismatch {g.board} != {lesson.board}"
    assert classify(g, 0) == lesson.category, \
        f"{lesson.title}: classified as {classify(g, 0)}, not {lesson.category}"
    return Spot(game=g, events=list(g.hand_record), category=lesson.category,
                source="lesson", title=lesson.title, note=lesson.note)


def lessons_for(category: str | None) -> list[Lesson]:
    if not category:
        return list(LESSONS)
    return [l for l in LESSONS if l.category == category]
