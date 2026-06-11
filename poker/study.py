"""Study mode core: decision-spot generation, classification, grading and
review of saved hands (no UI - pure engine logic).

A study "Spot" is a frozen Game at a hero decision point plus the event log
that led there. Spots come from three sources: random simulation, curated
lessons (study_scenarios.py) and the player's own bookmarked hands.
"""
from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field

from . import advisor, ai
from .advisor import _draw_info
from .cards import Card
from .game import (Game, GameConfig, Player, PERSONALITIES,
                   FOLD, CHECK, CALL, BET, RAISE, ALL_IN,
                   PREFLOP, FLOP, TURN, RIVER)

CATEGORIES = [
    ("preflop", "Preflop"),
    ("pot_odds", "Pot Odds"),
    ("draws", "Draw Play"),
    ("betting", "Bet or Check"),
    ("allin", "All-in"),
]
CATEGORY_LABELS = dict(CATEGORIES)

# grading: score gap to the advisor's best action -> tier
TIERS = [(0, "best", "BEST CHOICE"), (10, "good", "GOOD"),
         (25, "okay", "CLOSE"), (10 ** 6, "mistake", "MISTAKE")]
TIER_ORDER = ["best", "good", "okay", "mistake"]


# ------------------------------------------------------------------ classify

def classify(game: Game, seat: int) -> str:
    """Bucket the current decision for the given seat into a study category."""
    p = game.player(seat)
    la = game.legal_actions(seat)
    call_amt = la.get("call", 0)
    stack_spot = p.chips + p.bet_street
    if (call_amt > 0 and call_amt >= p.chips * 0.6) or stack_spot <= game.bb_amount * 12:
        return "allin"
    if game.street == PREFLOP:
        return "preflop"
    if _draw_info(p.hole, game.board):
        return "draws"
    return "pot_odds" if call_amt > 0 else "betting"


# ---------------------------------------------------------------------- spot

@dataclass
class Spot:
    game: Game                 # frozen state, game.to_act == 0 (hero)
    events: list               # engine events from hand_start up to the decision
    category: str
    source: str                # "random" | "lesson" | "review"
    title: str = ""
    note: str = ""             # lesson text shown with the answer
    past: tuple | None = None  # review: (action, amount) the hero actually played
    recs: list | None = None   # advisor recommendations, filled by prepare()


def prepare(spot: Spot, rng: random.Random | None = None) -> Spot:
    """Compute advisor recommendations (slow - call from a worker thread)."""
    if spot.recs is None:
        spot.recs = advisor.recommend(spot.game, 0, rng)
    return spot


# ------------------------------------------------------------------- grading

@dataclass
class GradeResult:
    picked: object             # Recommendation matched to the user's choice
    best: object               # top Recommendation
    diff: int
    tier: str                  # best | good | okay | mistake
    label: str                 # display text for the tier

    @property
    def correct(self) -> bool:
        return self.diff <= 10


def match_rec(recs: list, action: str, amount: int):
    """Find the advisor option closest to a played (action, amount)."""
    if action in (FOLD, CHECK, CALL):
        for r in recs:
            if r.action == action:
                return r
        # engine records a call-for-less as all_in; fall through to sized match
    cands = [r for r in recs if r.action in (RAISE, ALL_IN)]
    if cands:
        return min(cands, key=lambda r: abs(r.amount - amount))
    return None


def grade(recs: list, action: str, amount: int) -> GradeResult | None:
    if not recs:
        return None
    best = max(recs, key=lambda r: r.score)
    picked = match_rec(recs, action, amount)
    if picked is None:
        return None
    diff = max(0, best.score - picked.score)
    for cap, key, label in TIERS:
        if diff <= cap:
            return GradeResult(picked, best, diff, key, label)
    return None


# ----------------------------------------------------------- random spot gen

def _random_config(rng: random.Random, category: str) -> GameConfig:
    n = rng.choice([2, 3, 4, 4, 5, 5, 6, 6])
    if category == "allin":
        chips = rng.choice([1000, 1200, 1500, 2000])
    else:
        chips = rng.choice([4000, 6000, 10000, 10000, 15000])
    persos = [rng.choice(list(PERSONALITIES)) for _ in range(n - 1)]
    return GameConfig(mode="cash", num_players=n, starting_chips=chips,
                      small_blind=50, big_blind=100, difficulty="Medium",
                      ai_personalities=persos)


def _snapshot_spot(g: Game, category: str) -> Spot:
    snap = Game.from_dict(g.to_dict())
    snap.hand_record = copy.deepcopy(g.hand_record)
    return Spot(game=snap, events=list(snap.hand_record), category=category,
                source="random",
                title=f"Random spot - {CATEGORY_LABELS[category]}")


def generate_random_spot(rng: random.Random | None = None,
                         category: str | None = None,
                         max_hands: int = 30) -> Spot | None:
    """Simulate hands until the hero faces a decision in the wanted category."""
    rng = rng or random.Random()
    want = category or rng.choice([k for k, _ in CATEGORIES])
    if want == "preflop":
        target = PREFLOP
    elif want == "allin":
        target = None
    else:
        target = rng.choices([FLOP, TURN, RIVER], weights=[5, 3, 2])[0]

    fallback = None   # right category, wrong street
    any_spot = None   # last resort: any hero decision
    for attempt in range(max_hands):
        g = Game(_random_config(rng, want), rng)
        g.start_hand()
        guard = 0
        while not g.hand_over and g.to_act is not None and guard < 200:
            guard += 1
            seat = g.to_act
            if seat == 0:
                cat = classify(g, 0)
                if cat == want and (target is None or g.street == target):
                    return _snapshot_spot(g, cat)
                if fallback is None and cat == want:
                    fallback = _snapshot_spot(g, cat)
                if any_spot is None:
                    any_spot = _snapshot_spot(g, cat)
            act, amt = ai.decide(g, g.player(seat), rng)
            if seat == 0 and act == FOLD:
                break  # hero out - this hand can't produce more hero spots
            g.apply_action(seat, act, amt)
        if fallback is not None and attempt >= 9:
            return fallback
    return fallback or any_spot


# ----------------------------------------------------------- action history

def history_lines(events: list) -> list[str]:
    """Readable betting history for a spot's event log."""
    names: dict = {}
    lines = []
    for ev in events:
        t = ev["type"]
        if t == "hand_start":
            names = {p["seat"]: ("You" if p["human"] else p["name"])
                     for p in ev["players"]}
            lines.append(f"Blinds {ev['sb']}/{ev['bb']}")
        elif t == "blind":
            who = names.get(ev["seat"], "?")
            verb = "post" if who == "You" else "posts"
            lines.append(f"{who} {verb} {ev['label']} {ev['amount']}")
        elif t == "board":
            lines.append(f"--- {ev['street'].upper()}: {' '.join(ev['cards'])}")
        elif t == "action":
            who = names.get(ev["seat"], "?")
            amt = ev["amount"]
            hero = who == "You"
            txt = {FOLD: "fold" if hero else "folds",
                   CHECK: "check" if hero else "checks",
                   CALL: f"{'call' if hero else 'calls'} {amt}",
                   BET: f"{'bet' if hero else 'bets'} {amt}",
                   RAISE: f"{'raise' if hero else 'raises'} to {amt}",
                   ALL_IN: f"{'go' if hero else 'goes'} all-in {amt}",
                   }.get(ev["action"], ev["action"])
            lines.append(f"{who} {txt}")
    return lines


# --------------------------------------------------- review of saved hands

def decision_points(events: list) -> list[int]:
    """Indices of 'turn' events where the hero (seat 0) acted next."""
    out = []
    for i, ev in enumerate(events):
        if ev["type"] != "turn" or ev.get("seat") != 0:
            continue
        for later in events[i + 1:]:
            if later["type"] == "action":
                if later["seat"] == 0:
                    out.append(i)
                break
            if later["type"] == "turn":
                break
    return out


def _past_action(events: list, idx: int) -> tuple | None:
    for ev in events[idx + 1:]:
        if ev["type"] == "action":
            if ev["seat"] == 0:
                return (ev["action"], ev["amount"])
            return None
    return None


def reconstruct_at(events: list, idx: int) -> Game:
    """Rebuild a playable-for-analysis Game at events[idx] (a hero 'turn').

    Only the fields used by legal_actions()/advisor are restored; the deck is
    not. Works for both live event dicts and JSON-loaded ones.
    """
    start = next(ev for ev in events if ev["type"] == "hand_start")
    sb, bb = start["sb"], start["bb"]
    pdefs = start["players"]

    g = Game.__new__(Game)
    g.config = GameConfig(mode="cash", num_players=len(pdefs),
                          small_blind=sb, big_blind=bb,
                          starting_chips=max(p["chips"] for p in pdefs))
    g.rng = random.Random()
    g.players = []
    for pd in sorted(pdefs, key=lambda p: p["seat"]):
        p = Player(pd["name"], pd["chips"], pd["seat"], is_human=pd["human"],
                   personality_name=pd.get("personality", "Balanced"))
        p.in_hand = pd["in_hand"]
        p.sitting_out = not pd["in_hand"]
        g.players.append(p)
    g.button = start["button"]
    g.hand_no = start["hand_no"]
    g.blind_level = 0
    g.deck = None
    g.board = []
    g.street = PREFLOP
    g.pot = 0
    g.current_bet = 0
    g.min_raise = bb
    g.to_act = None
    g.hand_over = False
    g.game_over = False
    g.winners_info = []
    g.events = []
    g.hand_record = []
    g.bookmark_requested = False

    for ev in events[:idx]:
        t = ev["type"]
        if t == "blind":
            p = g.players[ev["seat"]]
            p.chips = ev["chips"]
            p.bet_street = ev["total"]
            p.committed += ev["amount"]
            g.pot = ev["pot"]
            if p.chips == 0:
                p.all_in = True
        elif t == "deal_hole":
            for seat, hole in ev["holes"].items():
                g.players[int(seat)].hole = [Card.from_str(c) for c in hole]
            g.current_bet = bb  # engine sets this after posting blinds
        elif t == "action":
            p = g.players[ev["seat"]]
            kind = ev["action"]
            if kind == FOLD:
                p.in_hand = False
                continue
            if kind == CHECK:
                continue
            old_total = p.bet_street
            p.chips = ev["chips"]
            p.bet_street = ev["total"]
            p.committed += ev["total"] - old_total
            g.pot = ev["pot"]
            if p.chips == 0:
                p.all_in = True
            if ev["total"] > g.current_bet:
                raise_size = ev["total"] - g.current_bet
                if raise_size >= g.min_raise or g.current_bet == 0:
                    g.min_raise = max(raise_size, bb)
                g.current_bet = ev["total"]
        elif t == "street_end":
            for p in g.players:
                p.bet_street = 0
            g.current_bet = 0
            g.min_raise = bb
            g.pot = ev["pot"]
        elif t == "board":
            g.board = [Card.from_str(c) for c in ev["board"]]
            g.street = ev["street"]
    g.to_act = 0
    return g


def review_spots(doc: dict, category: str | None = None) -> list[Spot]:
    """Quiz spots for one bookmarked-hand document ({meta, events})."""
    events = doc.get("events") or []
    meta = doc.get("meta", {})
    spots = []
    for idx in decision_points(events):
        try:
            g = reconstruct_at(events, idx)
        except Exception:
            continue
        if not g.legal_actions(0):
            continue
        cat = classify(g, 0)
        if category and cat != category:
            continue
        spots.append(Spot(game=g, events=events[:idx + 1], category=cat,
                          source="review",
                          title=f"Your hand #{meta.get('hand_no', '?')}",
                          past=_past_action(events, idx)))
    return spots
