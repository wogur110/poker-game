"""Action advisor: scores every available action and explains why."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .cards import Card
from . import evaluator
from .ai import estimate_equity, preflop_strength
from .game import Game, FOLD, CHECK, CALL, RAISE, ALL_IN, PREFLOP

ADVISOR_SIMS = 900


@dataclass
class Recommendation:
    action: str           # fold | check | call | raise | all_in
    amount: int           # total "raise to" for raise actions
    label: str            # button text, e.g. "Raise to 600"
    score: int            # 0..100
    reasons: list = field(default_factory=list)


def _draw_info(hole: list[Card], board: list[Card]) -> list[str]:
    """Detect flush/straight draws for explanation text."""
    if not board or len(board) >= 5:
        return []
    cards = hole + board
    notes = []
    suits = {}
    for c in cards:
        suits[c.suit] = suits.get(c.suit, 0) + 1
    if any(n == 4 for n in suits.values()) and any(
            sum(1 for h in hole if h.suit == s) >= 1 for s, n in suits.items() if n == 4):
        notes.append("flush draw (9 outs)")
    ranks = {c.rank for c in cards}
    if 14 in ranks:
        ranks.add(1)
    outs = set()
    for r in range(1, 15):
        test = ranks | {r}
        for high in range(5, 15):
            if all(high - i in test for i in range(5)) and r not in ranks:
                outs.add(r)
    if len(outs) >= 2:
        notes.append("open-ended straight draw")
    elif len(outs) == 1:
        notes.append("gutshot straight draw")
    return notes


def _made_hand_text(hole: list[Card], board: list[Card]) -> str:
    if not board:
        a, b = sorted(hole, key=lambda c: c.rank, reverse=True)
        if a.rank == b.rank:
            return f"pocket pair ({evaluator.hand_name((1, a.rank, 0, 0, 0))[8:]})"
        suited = "suited" if a.suit == b.suit else "offsuit"
        from .cards import RANKS
        return f"{RANKS[a.rank-2]}{RANKS[b.rank-2]} {suited}"
    score = evaluator.evaluate(hole + board)
    # check whether our hole cards actually contribute
    board_score = evaluator.evaluate(board) if len(board) >= 5 else None
    name = evaluator.hand_name(score)
    if board_score and score == board_score:
        return f"{name} (playing the board)"
    return name


def recommend(game: Game, seat: int, rng: random.Random | None = None) -> list[Recommendation]:
    """Build a scored, explained list of actions for the given seat."""
    rng = rng or random.Random()
    p = game.player(seat)
    la = game.legal_actions(seat)
    if not la:
        return []

    n_opp = max(1, len(game.active_players) - 1)
    equity = estimate_equity(p.hole, game.board, n_opp, ADVISOR_SIMS, rng)
    call_amt = la.get("call", 0)
    pot = game.pot
    pot_odds = call_amt / (pot + call_amt) if call_amt > 0 else 0.0
    eq_pct = round(equity * 100)
    po_pct = round(pot_odds * 100)
    hand_txt = _made_hand_text(p.hole, game.board)
    draws = _draw_info(p.hole, game.board)
    bb = game.bb_amount

    base_facts = f"Equity ~{eq_pct}% vs {n_opp} opponent{'s' if n_opp > 1 else ''}"
    recs: list[Recommendation] = []
    raise_info = la.get("raise")

    def add(action, amount, label, score, reasons):
        recs.append(Recommendation(action, amount, label,
                                   int(max(1, min(99, score))), reasons))

    # ---------------- check / call ----------------
    if "check" in la:
        score = 60.0
        reasons = [base_facts + ".", f"You hold: {hand_txt}."]
        if equity < 0.45:
            score += 15
            reasons.append("Weak holding - checking keeps the pot small for free.")
        elif equity > 0.6:
            score -= 10
            reasons.append("You likely have the best hand; betting gets value.")
        if draws:
            reasons.append("Drawing: " + ", ".join(draws) + ".")
        add(CHECK, 0, "Check", score, reasons)
    elif "call" in la:
        edge = equity - pot_odds
        score = 50 + edge * 180
        reasons = [base_facts + f"; pot odds require {po_pct}% to call {call_amt}.",
                   f"You hold: {hand_txt}."]
        if edge > 0.08:
            reasons.append(f"Clearly profitable: equity beats pot odds by {round(edge*100)}%.")
        elif edge > 0:
            reasons.append("Marginally profitable call.")
        else:
            reasons.append(f"Unprofitable: equity falls {round(-edge*100)}% short of pot odds.")
        if draws:
            reasons.append("Drawing: " + ", ".join(draws) + " - implied odds help.")
            score += 6
        if call_amt >= p.chips:
            reasons.append("Calling puts you all-in.")
            score -= 5
        if game.street == PREFLOP and raise_info:
            pf_call = preflop_strength(p.hole)
            if pf_call > 0.55:
                score -= (pf_call - 0.55) * 60
                reasons.append("Strong hand - a raise earns more than a flat call.")
        add(CALL, 0, f"Call {call_amt}", score, reasons)

    # ---------------- fold ----------------
    if "call" in la:
        edge = equity - pot_odds
        score = 50 - edge * 180
        reasons = [base_facts + f"; you need {po_pct}% to continue."]
        if edge < -0.05:
            reasons.append("Folding saves chips - the price is too high for this hand.")
        elif edge > 0.1:
            reasons.append("Folding would surrender a profitable spot.")
        else:
            reasons.append("Close decision; folding is the low-variance line.")
        add(FOLD, 0, "Fold", score, reasons)

    # ---------------- raise sizes ----------------
    if raise_info:
        is_bet = raise_info.get("is_bet")
        verb = "Bet" if is_bet else "Raise to"

        def clamp(t):
            return max(raise_info["min_to"], min(t, raise_info["max_to"]))

        if game.street == PREFLOP:
            sizes = [(clamp(int(bb * 2.5) + call_amt), "standard open" if is_bet or game.current_bet <= bb else "3-bet")]
            big = clamp(game.current_bet * 3 if game.current_bet > bb else bb * 4)
            if big > sizes[0][0]:
                sizes.append((big, "large raise"))
        else:
            sizes = [(clamp(game.current_bet + max(int(pot * 0.5), bb)), "half-pot")]
            big = clamp(game.current_bet + max(int(pot * 1.0), bb))
            if big > sizes[0][0]:
                sizes.append((big, "pot-size"))

        pf = preflop_strength(p.hole) if game.street == PREFLOP else None
        for target, size_name in sizes:
            score = 30.0
            reasons = [base_facts + ".", f"You hold: {hand_txt}."]
            if equity > 0.62:
                score = 62 + (equity - 0.62) * 120
                reasons.append(f"Strong hand - {size_name} raise builds the pot while ahead.")
            elif draws and equity > 0.35:
                score = 44 + (equity - 0.35) * 50
                reasons.append("Semi-bluff: " + ", ".join(draws) +
                               " gives backup when called.")
            elif equity > 0.5:
                score = 48
                reasons.append(f"Decent edge - a {size_name} raise applies pressure.")
            else:
                score = 25
                reasons.append("This would be a pure bluff with little equity.")
            if pf is not None and pf > 0.55:
                score = max(score, 50 + pf * 55)
                reasons.append("Premium preflop holding plays well in raised pots.")
            if size_name in ("pot-size", "large raise") and equity < 0.7:
                score -= 6
            if target >= raise_info["max_to"]:
                reasons.append("This size puts you all-in.")
            add(RAISE, target, f"{verb} {target}", score, reasons)

        # explicit all-in option (only when meaningfully different)
        max_to = raise_info["max_to"]
        if max_to > sizes[-1][0] * 1.25:
            score = 20.0
            reasons = [base_facts + "."]
            spr = (p.chips / pot) if pot else 99
            if equity > 0.8:
                score = 78
                reasons.append("Monster hand - shoving maximizes value against calls.")
            elif equity > 0.6 and spr < 2.5:
                score = 60
                reasons.append("Short stack-to-pot ratio: shoving is the cleanest line.")
            else:
                reasons.append("Over-shoving risks your whole stack with limited equity.")
            add(ALL_IN, max_to, f"All-in {max_to}", score, reasons)

    # ---------------- fold when free check available ----------------
    if "check" in la:
        add(FOLD, 0, "Fold", 2,
            ["Never fold when you can check for free."])

    recs.sort(key=lambda r: r.score, reverse=True)
    return recs


def summary_line(game: Game, seat: int) -> str:
    """Header line for the advisor panel."""
    p = game.player(seat)
    n_opp = max(1, len(game.active_players) - 1)
    return (f"Pot {game.pot} | {len(game.board)} board cards | "
            f"{n_opp} opponent{'s' if n_opp > 1 else ''} | Stack {p.chips}")
