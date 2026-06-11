"""Card and deck primitives."""
from __future__ import annotations

import random

RANKS = "23456789TJQKA"
SUITS = "shdc"  # spades, hearts, diamonds, clubs
SUIT_NAMES = {"s": "Spades", "h": "Hearts", "d": "Diamonds", "c": "Clubs"}
RANK_NAMES = {
    2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven",
    8: "Eight", 9: "Nine", 10: "Ten", 11: "Jack", 12: "Queen", 13: "King", 14: "Ace",
}
RANK_NAMES_PLURAL = {
    2: "Twos", 3: "Threes", 4: "Fours", 5: "Fives", 6: "Sixes", 7: "Sevens",
    8: "Eights", 9: "Nines", 10: "Tens", 11: "Jacks", 12: "Queens", 13: "Kings", 14: "Aces",
}


class Card:
    """Immutable playing card. rank: 2..14 (14 = Ace), suit: 's','h','d','c'."""

    __slots__ = ("rank", "suit")

    def __init__(self, rank: int, suit: str):
        object.__setattr__(self, "rank", rank)
        object.__setattr__(self, "suit", suit)

    def __setattr__(self, *a):
        raise AttributeError("Card is immutable")

    def __repr__(self):
        return RANKS[self.rank - 2] + self.suit

    def __eq__(self, other):
        return isinstance(other, Card) and self.rank == other.rank and self.suit == other.suit

    def __hash__(self):
        return hash((self.rank, self.suit))

    def to_str(self) -> str:
        return repr(self)

    @staticmethod
    def from_str(s: str) -> "Card":
        return Card(RANKS.index(s[0]) + 2, s[1])


FULL_DECK = tuple(Card(r, s) for r in range(2, 15) for s in SUITS)


class Deck:
    def __init__(self, rng: random.Random | None = None, order: list[str] | None = None):
        if order is not None:
            self.cards = [Card.from_str(c) for c in order]
        else:
            self.cards = list(FULL_DECK)
            (rng or random).shuffle(self.cards)

    def draw(self) -> Card:
        return self.cards.pop()

    def to_list(self) -> list[str]:
        return [c.to_str() for c in self.cards]
