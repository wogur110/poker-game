"""AI decision engine: Monte Carlo equity + personality-driven betting."""
from __future__ import annotations

import random

from .cards import Card, FULL_DECK
from . import evaluator
from .game import Game, Player, FOLD, CHECK, CALL, RAISE, ALL_IN, PREFLOP

DIFFICULTY_SIMS = {"Easy": 120, "Medium": 320, "Hard": 700}
DIFFICULTY_NOISE = {"Easy": 0.16, "Medium": 0.07, "Hard": 0.02}

_equity_cache: dict[tuple, float] = {}


def estimate_equity(hole: list[Card], board: list[Card], n_opponents: int,
                    sims: int = 400, rng: random.Random | None = None) -> float:
    """Win probability vs `n_opponents` random hands (ties count fractionally)."""
    rng = rng or random
    n_opponents = max(1, n_opponents)
    key = (tuple(sorted((c.rank, c.suit) for c in hole)),
           tuple(sorted((c.rank, c.suit) for c in board)), n_opponents, sims)
    if key in _equity_cache:
        return _equity_cache[key]

    known = set(hole) | set(board)
    deck = [c for c in FULL_DECK if c not in known]
    need_board = 5 - len(board)
    score = 0.0
    for _ in range(sims):
        sample = rng.sample(deck, n_opponents * 2 + need_board)
        full_board = board + sample[:need_board]
        my = evaluator.evaluate(hole + full_board)
        best_opp = None
        idx = need_board
        for _o in range(n_opponents):
            opp = evaluator.evaluate(sample[idx:idx + 2] + full_board)
            idx += 2
            if best_opp is None or opp > best_opp:
                best_opp = opp
        if my > best_opp:
            score += 1.0
        elif my == best_opp:
            score += 0.5
    eq = score / sims
    if len(_equity_cache) > 512:
        _equity_cache.clear()
    _equity_cache[key] = eq
    return eq


def preflop_strength(hole: list[Card]) -> float:
    """Quick 0..1 preflop hand strength (Chen-like), used to shade decisions."""
    a, b = sorted(hole, key=lambda c: c.rank, reverse=True)
    score = {14: 10, 13: 8, 12: 7, 11: 6}.get(a.rank, a.rank / 2)
    if a.rank == b.rank:
        score = max(score * 2, 5)
    gap = a.rank - b.rank
    if a.rank != b.rank:
        score -= {1: 0, 2: 1, 3: 2, 4: 4}.get(gap, 5)
        if gap <= 2 and a.rank < 12:
            score += 1  # connector bonus
    if a.suit == b.suit:
        score += 2
    return max(0.0, min(1.0, score / 20))


def decide(game: Game, player: Player, rng: random.Random | None = None) -> tuple[str, int]:
    """Choose (action, amount) for an AI player. amount = total 'raise to'."""
    rng = rng or random.Random()
    la = game.legal_actions(player.seat)
    if not la:
        return (CHECK, 0)

    perso = player.personality
    diff = game.config.difficulty
    sims = DIFFICULTY_SIMS.get(diff, 320)
    noise = DIFFICULTY_NOISE.get(diff, 0.07) + perso.randomness * 0.5

    n_opp = max(1, len(game.active_players) - 1)
    equity = estimate_equity(player.hole, game.board, n_opp, sims, rng)
    equity += rng.uniform(-noise, noise)
    equity = max(0.0, min(1.0, equity))

    call_amt = la.get("call", 0)
    pot = game.pot
    pot_odds = call_amt / (pot + call_amt) if call_amt > 0 else 0.0

    # personality shading: tight players need more equity, loose players less
    required = pot_odds + (perso.tightness - 0.5) * 0.12
    if game.street == PREFLOP:
        pf = preflop_strength(player.hole)
        equity = 0.55 * equity + 0.45 * (0.5 + (pf - 0.5))  # blend with hand class
        required += (perso.tightness - 0.3) * 0.10
        # cheap to see a flop from the blinds
        if call_amt <= game.bb_amount // 2:
            required -= 0.05
    # position: later position can play a bit looser (hard AI only)
    if diff == "Hard":
        dist = (player.seat - game.button) % len(game.players)
        required -= 0.02 * (dist / max(1, len(game.players) - 1))

    raise_info = la.get("raise")
    wants_bluff = rng.random() < perso.bluff * (0.5 if call_amt > 0 else 1.0)
    strong = equity > max(0.5, required + 0.18 + (0.5 - perso.aggression) * 0.10)
    monster = equity > 0.78

    def raise_target(frac: float) -> int:
        """Raise sizing as a fraction of pot."""
        if not raise_info:
            return 0
        base = max(int(pot * frac), game.bb_amount * 2)
        target = game.current_bet + base if game.current_bet else base
        return max(raise_info["min_to"], min(target, raise_info["max_to"]))

    # --- no bet to call: check or bet ---
    if "check" in la:
        if raise_info and (strong or monster):
            if rng.random() < 0.35 + perso.aggression * 0.5:
                frac = 0.75 if monster and rng.random() < 0.5 else 0.55
                return (RAISE, raise_target(frac))
        if raise_info and wants_bluff and equity < 0.45:
            return (RAISE, raise_target(0.5))
        return (CHECK, 0)

    # --- facing a bet ---
    stack_after_call = player.chips - call_amt
    edge = equity - required

    if monster and raise_info:
        if equity > 0.9 and rng.random() < perso.aggression * 0.6:
            return (ALL_IN, raise_info["max_to"])
        return (RAISE, raise_target(0.8))

    if strong and raise_info and rng.random() < perso.aggression * 0.65:
        return (RAISE, raise_target(0.65))

    if edge > -0.02:
        # profitable (or close) call; short stacks shove instead of calling most of it
        if stack_after_call <= call_amt and equity > 0.5 and raise_info:
            return (ALL_IN, raise_info["max_to"])
        return (CALL, 0)

    # losing call: occasional bluff-raise, sometimes a loose crying call
    if wants_bluff and raise_info and call_amt < pot * 0.5 and stack_after_call > pot:
        return (RAISE, raise_target(0.7))
    if edge > -0.08 and rng.random() < (1 - perso.tightness) * 0.4:
        return (CALL, 0)
    if call_amt == 0:
        return (CHECK, 0)
    return (FOLD, 0)
