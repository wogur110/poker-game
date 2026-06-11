"""Fast 5-7 card hand evaluator for Texas Hold'em.

evaluate(cards) returns a comparable tuple: higher tuple = better hand.
Tuple layout: (category, tiebreak1, tiebreak2, ...) with category:
  8 straight flush, 7 four of a kind, 6 full house, 5 flush,
  4 straight, 3 three of a kind, 2 two pair, 1 one pair, 0 high card
"""
from __future__ import annotations

from .cards import Card, RANK_NAMES, RANK_NAMES_PLURAL

STRAIGHT_FLUSH = 8
FOUR_OF_A_KIND = 7
FULL_HOUSE = 6
FLUSH = 5
STRAIGHT = 4
THREE_OF_A_KIND = 3
TWO_PAIR = 2
ONE_PAIR = 1
HIGH_CARD = 0

CATEGORY_NAMES = {
    8: "Straight Flush", 7: "Four of a Kind", 6: "Full House", 5: "Flush",
    4: "Straight", 3: "Three of a Kind", 2: "Two Pair", 1: "One Pair", 0: "High Card",
}


def _best_straight(rankset: set[int]) -> int:
    """Return high rank of best straight in rankset, or 0. Ace plays low for the wheel."""
    ranks = rankset | ({1} if 14 in rankset else set())
    best = 0
    for high in range(14, 4, -1):
        if all(high - i in ranks for i in range(5)):
            best = high
            break
    return best


def evaluate(cards: list[Card]) -> tuple:
    """Evaluate the best 5-card hand from 5-7 cards."""
    rank_count: dict[int, int] = {}
    suit_count: dict[str, int] = {}
    for c in cards:
        rank_count[c.rank] = rank_count.get(c.rank, 0) + 1
        suit_count[c.suit] = suit_count.get(c.suit, 0) + 1

    flush_suit = None
    for s, n in suit_count.items():
        if n >= 5:
            flush_suit = s
            break

    if flush_suit:
        flush_ranks = {c.rank for c in cards if c.suit == flush_suit}
        sf_high = _best_straight(flush_ranks)
        if sf_high:
            return (STRAIGHT_FLUSH, sf_high)

    # group ranks by count, sorted descending by (count, rank)
    groups = sorted(rank_count.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)

    if groups[0][1] == 4:
        quad = groups[0][0]
        kicker = max(r for r in rank_count if r != quad)
        return (FOUR_OF_A_KIND, quad, kicker)

    if groups[0][1] == 3 and len(groups) > 1 and groups[1][1] >= 2:
        return (FULL_HOUSE, groups[0][0], groups[1][0])

    if flush_suit:
        top5 = sorted((c.rank for c in cards if c.suit == flush_suit), reverse=True)[:5]
        return (FLUSH, *top5)

    st_high = _best_straight(set(rank_count))
    if st_high:
        return (STRAIGHT, st_high)

    if groups[0][1] == 3:
        trips = groups[0][0]
        kickers = sorted((r for r in rank_count if r != trips), reverse=True)[:2]
        return (THREE_OF_A_KIND, trips, *kickers)

    if groups[0][1] == 2 and len(groups) > 1 and groups[1][1] == 2:
        hi, lo = groups[0][0], groups[1][0]
        kicker = max(r for r in rank_count if r not in (hi, lo))
        return (TWO_PAIR, hi, lo, kicker)

    if groups[0][1] == 2:
        pair = groups[0][0]
        kickers = sorted((r for r in rank_count if r != pair), reverse=True)[:3]
        return (ONE_PAIR, pair, *kickers)

    top5 = sorted(rank_count, reverse=True)[:5]
    return (HIGH_CARD, *top5)


def hand_name(score: tuple) -> str:
    """Human-readable name, e.g. 'Two Pair, Kings and Nines'."""
    cat = score[0]
    if cat == STRAIGHT_FLUSH:
        return "Royal Flush" if score[1] == 14 else f"Straight Flush, {RANK_NAMES[score[1]]} high"
    if cat == FOUR_OF_A_KIND:
        return f"Four of a Kind, {RANK_NAMES_PLURAL[score[1]]}"
    if cat == FULL_HOUSE:
        return f"Full House, {RANK_NAMES_PLURAL[score[1]]} over {RANK_NAMES_PLURAL[score[2]]}"
    if cat == FLUSH:
        return f"Flush, {RANK_NAMES[score[1]]} high"
    if cat == STRAIGHT:
        return f"Straight, {RANK_NAMES[score[1]]} high"
    if cat == THREE_OF_A_KIND:
        return f"Three of a Kind, {RANK_NAMES_PLURAL[score[1]]}"
    if cat == TWO_PAIR:
        return f"Two Pair, {RANK_NAMES_PLURAL[score[1]]} and {RANK_NAMES_PLURAL[score[2]]}"
    if cat == ONE_PAIR:
        return f"Pair of {RANK_NAMES_PLURAL[score[1]]}"
    return f"High Card, {RANK_NAMES[score[1]]}"


def best_five(cards: list[Card]) -> list[Card]:
    """Return the 5 cards forming the best hand (for winner highlighting)."""
    from itertools import combinations
    if len(cards) <= 5:
        return list(cards)
    return list(max(combinations(cards, 5), key=lambda combo: evaluate(list(combo))))
