"""No-Limit Texas Hold'em game engine.

The Game object is a poll-driven state machine: the UI asks `game.to_act`
for the next player to act and calls `apply_action`. Street advancement and
showdown happen inside `apply_action`; the UI consumes `game.events` to
animate what happened.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from .cards import Card, Deck
from . import evaluator

# Action kinds
FOLD, CHECK, CALL, BET, RAISE, ALL_IN = "fold", "check", "call", "bet", "raise", "all_in"

PREFLOP, FLOP, TURN, RIVER, SHOWDOWN = "preflop", "flop", "turn", "river", "showdown"
STREET_ORDER = [PREFLOP, FLOP, TURN, RIVER]

# Tournament blind ladder (SB values; BB = 2*SB)
BLIND_LADDER = [50, 75, 100, 150, 200, 300, 400, 600, 800, 1000, 1500, 2000, 3000, 4000, 6000]


@dataclass
class Personality:
    name: str = "Balanced"
    tightness: float = 0.5    # 0 = plays everything, 1 = premium only
    aggression: float = 0.5   # 0 = passive (call), 1 = raises a lot
    bluff: float = 0.15       # bluff frequency
    randomness: float = 0.12  # decision noise


PERSONALITIES = {
    "Balanced":   Personality("Balanced", 0.50, 0.50, 0.15, 0.12),
    "Tight":      Personality("Tight", 0.78, 0.45, 0.06, 0.08),
    "Loose":      Personality("Loose", 0.22, 0.40, 0.20, 0.18),
    "Aggressive": Personality("Aggressive", 0.45, 0.85, 0.30, 0.15),
    "Passive":    Personality("Passive", 0.55, 0.15, 0.04, 0.10),
}
PERSONALITY_ORDER = ["Random", "Balanced", "Tight", "Loose", "Aggressive", "Passive"]

AI_NAMES = ["Alex", "Bella", "Carlos", "Dana", "Elliot", "Fiona", "Grace", "Hugo",
            "Ivy", "Jonas", "Kira", "Leo", "Mara", "Nico"]


@dataclass
class Player:
    name: str
    chips: int
    seat: int
    is_human: bool = False
    personality_name: str = "Balanced"
    # per-hand state
    hole: list = field(default_factory=list)         # [Card, Card]
    in_hand: bool = False
    all_in: bool = False
    bet_street: int = 0          # chips committed this betting round
    committed: int = 0           # chips committed this hand (all streets)
    acted: bool = False          # has acted since last full raise this round
    last_action: str = ""        # display tag, e.g. "Raise 300"
    sitting_out: bool = False    # busted (tournament) / awaiting rebuy

    @property
    def personality(self) -> Personality:
        return PERSONALITIES.get(self.personality_name, PERSONALITIES["Balanced"])

    @property
    def can_act(self) -> bool:
        return self.in_hand and not self.all_in and self.chips > 0


@dataclass
class GameConfig:
    mode: str = "cash"                  # "cash" | "tournament"
    num_players: int = 6
    starting_chips: int = 10000
    small_blind: int = 50
    big_blind: int = 100
    blind_up_hands: int = 8             # tournament: raise blinds every N hands
    difficulty: str = "Medium"          # Easy | Medium | Hard
    ai_personalities: list = field(default_factory=list)  # personality name per AI seat
    hero_name: str = "You"
    study_feedback: bool = False        # study mode: coach every hero decision

    def to_dict(self):
        return dict(self.__dict__)

    @staticmethod
    def from_dict(d):
        cfg = GameConfig()
        for k, v in d.items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
        return cfg


class Game:
    def __init__(self, config: GameConfig, rng: random.Random | None = None):
        self.config = config
        self.rng = rng or random.Random()
        self.players: list[Player] = []
        self.button = 0
        self.hand_no = 0
        self.blind_level = 0
        self.deck: Deck | None = None
        self.board: list[Card] = []
        self.street = PREFLOP
        self.pot = 0                     # total chips in the middle (committed)
        self.current_bet = 0             # highest bet_street this round
        self.min_raise = config.big_blind  # size of last full raise
        self.to_act: int | None = None   # seat index of player to act, None = none
        self.hand_over = True
        self.game_over = False
        self.winners_info: list = []     # [(seat, amount, hand_name|None)] for last hand
        self.events: list[dict] = []     # UI animation queue (consumed by UI)
        self.hand_record: list[dict] = []  # full event log of current hand (for replay)
        self.bookmark_requested = False
        self._build_players()

    # ------------------------------------------------------------------ setup

    def _build_players(self):
        names = AI_NAMES[:]
        self.rng.shuffle(names)
        persos = list(self.config.ai_personalities)
        self.players.append(Player(self.config.hero_name, self.config.starting_chips, 0, is_human=True))
        for i in range(self.config.num_players - 1):
            pname = persos[i] if i < len(persos) else "Random"
            if pname == "Random":
                pname = self.rng.choice(list(PERSONALITIES))
            self.players.append(Player(names[i], self.config.starting_chips, i + 1,
                                       personality_name=pname))
        self.button = self.rng.randrange(self.config.num_players)

    # ------------------------------------------------------------- properties

    @property
    def sb_amount(self) -> int:
        if self.config.mode == "tournament":
            return BLIND_LADDER[min(self.blind_level, len(BLIND_LADDER) - 1)]
        return self.config.small_blind

    @property
    def bb_amount(self) -> int:
        return self.sb_amount * 2 if self.config.mode == "tournament" else self.config.big_blind

    @property
    def active_players(self) -> list[Player]:
        return [p for p in self.players if p.in_hand]

    @property
    def seated_players(self) -> list[Player]:
        return [p for p in self.players if not p.sitting_out and p.chips > 0]

    def player(self, seat: int) -> Player:
        return self.players[seat]

    @property
    def hero(self) -> Player:
        return self.players[0]

    # ---------------------------------------------------------------- helpers

    def _emit(self, etype: str, **kw):
        ev = {"type": etype, **kw}
        self.events.append(ev)
        self.hand_record.append(ev)

    def _next_seat(self, seat: int, predicate) -> int | None:
        n = len(self.players)
        for i in range(1, n + 1):
            s = (seat + i) % n
            if predicate(self.players[s]):
                return s
        return None

    # ------------------------------------------------------------- hand start

    def _make_deck(self) -> Deck:
        """Overridable hook so study scenarios can stack the deck."""
        return Deck(self.rng)

    def can_start_hand(self) -> bool:
        return len(self.seated_players) >= 2 and not self.game_over

    def start_hand(self):
        assert self.hand_over
        # cash game: AI players that busted automatically rebuy
        if self.config.mode == "cash":
            for p in self.players:
                if not p.is_human and p.chips <= 0:
                    p.chips = self.config.starting_chips
                    p.sitting_out = False
        else:
            for p in self.players:
                if p.chips <= 0:
                    p.sitting_out = True

        if not self.can_start_hand():
            self.game_over = True
            return

        self.hand_no += 1
        if self.config.mode == "tournament":
            self.blind_level = (self.hand_no - 1) // max(1, self.config.blind_up_hands)

        for p in self.players:
            p.hole = []
            p.in_hand = False
            p.all_in = False
            p.bet_street = 0
            p.committed = 0
            p.acted = False
            p.last_action = ""

        self.deck = self._make_deck()
        self.board = []
        self.street = PREFLOP
        self.pot = 0
        self.current_bet = 0
        self.min_raise = self.bb_amount
        self.hand_over = False
        self.winners_info = []
        self.hand_record = []
        self.bookmark_requested = False

        in_seats = [p.seat for p in self.players if not p.sitting_out and p.chips > 0]
        for s in in_seats:
            self.players[s].in_hand = True

        self.button = self._next_seat(self.button, lambda p: p.in_hand)

        self._emit("hand_start", hand_no=self.hand_no, button=self.button,
                   sb=self.sb_amount, bb=self.bb_amount, mode=self.config.mode,
                   players=[{"seat": p.seat, "name": p.name, "chips": p.chips,
                             "human": p.is_human, "in_hand": p.in_hand,
                             "personality": p.personality_name} for p in self.players])

        # blinds
        heads_up = len(self.active_players) == 2
        if heads_up:
            sb_seat = self.button
        else:
            sb_seat = self._next_seat(self.button, lambda p: p.in_hand)
        bb_seat = self._next_seat(sb_seat, lambda p: p.in_hand)
        self._post_blind(sb_seat, self.sb_amount, "SB")
        self._post_blind(bb_seat, self.bb_amount, "BB")
        self.current_bet = self.bb_amount
        self.bb_seat = bb_seat

        # deal hole cards
        for p in self.active_players:
            p.hole = [self.deck.draw(), self.deck.draw()]
        self._emit("deal_hole", holes={p.seat: [c.to_str() for c in p.hole]
                                       for p in self.active_players})

        # first to act preflop: after BB (or button=SB acts first heads-up)
        self.to_act = self._next_seat(bb_seat, lambda p: p.can_act)
        if self.to_act is not None and not self._betting_possible():
            # everyone all-in from blinds
            self.to_act = None
            self._run_out_remaining()
        self._emit("turn", seat=self.to_act)

    def _post_blind(self, seat: int, amount: int, label: str):
        p = self.players[seat]
        pay = min(amount, p.chips)
        p.chips -= pay
        p.bet_street += pay
        p.committed += pay
        self.pot += pay
        if p.chips == 0:
            p.all_in = True
        p.last_action = f"{label} {pay}"
        self._emit("blind", seat=seat, label=label, amount=pay, pot=self.pot,
                   total=p.bet_street, chips=p.chips)

    # ----------------------------------------------------------- legal moves

    def legal_actions(self, seat: int) -> dict:
        """Return dict describing what the seat may do right now."""
        p = self.players[seat]
        if self.to_act != seat or not p.can_act:
            return {}
        call_amt = min(self.current_bet - p.bet_street, p.chips)
        acts = {"fold": True}
        if call_amt <= 0:
            acts["check"] = True
        else:
            acts["call"] = call_amt
        # raising: must have chips beyond the call
        if p.chips > max(call_amt, 0):
            min_to = self.current_bet + self.min_raise if self.current_bet > 0 else self.bb_amount
            max_to = p.bet_street + p.chips  # all-in total
            min_to = min(min_to, max_to)
            acts["raise"] = {"min_to": min_to, "max_to": max_to,
                             "is_bet": self.current_bet == 0}
        acts["all_in"] = p.bet_street + p.chips
        return acts

    # --------------------------------------------------------------- actions

    def apply_action(self, seat: int, action: str, amount: int = 0):
        """amount for RAISE/BET = total bet_street target ('raise to')."""
        p = self.players[seat]
        if self.to_act != seat:
            return
        la = self.legal_actions(seat)

        if action == FOLD:
            p.in_hand = False
            p.last_action = "Fold"
            self._emit("action", seat=seat, action=FOLD, amount=0, pot=self.pot,
                       total=p.bet_street, chips=p.chips)
        elif action == CHECK and "check" in la:
            p.acted = True
            p.last_action = "Check"
            self._emit("action", seat=seat, action=CHECK, amount=0, pot=self.pot,
                       total=p.bet_street, chips=p.chips)
        elif action == CALL and "call" in la:
            pay = la["call"]
            p.chips -= pay
            p.bet_street += pay
            p.committed += pay
            self.pot += pay
            p.acted = True
            if p.chips == 0:
                p.all_in = True
                p.last_action = f"All-in {p.bet_street}"
            else:
                p.last_action = f"Call {pay}"
            self._emit("action", seat=seat, action=CALL, amount=pay, pot=self.pot,
                       total=p.bet_street, chips=p.chips)
        elif action in (RAISE, BET, ALL_IN) and ("raise" in la or "all_in" in la):
            if action == ALL_IN:
                target = p.bet_street + p.chips
            else:
                info = la.get("raise")
                if not info:
                    return
                target = max(info["min_to"], min(amount, info["max_to"]))
            pay = target - p.bet_street
            if pay <= 0 or pay > p.chips:
                return
            raise_size = target - self.current_bet
            p.chips -= pay
            p.bet_street += pay
            p.committed += pay
            self.pot += pay
            p.acted = True
            if p.chips == 0:
                p.all_in = True
            if target > self.current_bet:
                # full raise reopens action; short all-in raise does not
                if raise_size >= self.min_raise or self.current_bet == 0:
                    self.min_raise = max(raise_size, self.bb_amount)
                    for q in self.players:
                        if q.seat != seat and q.can_act:
                            q.acted = False
                verb = "Bet" if la.get("raise", {}).get("is_bet") else "Raise"
                self.current_bet = target
                p.last_action = (f"All-in {target}" if p.all_in else f"{verb} {target}")
                self._emit("action", seat=seat,
                           action=(ALL_IN if p.all_in else (BET if verb == "Bet" else RAISE)),
                           amount=target, pot=self.pot,
                           total=p.bet_street, chips=p.chips)
            else:
                # all-in below current bet = call for less
                p.last_action = f"All-in {p.bet_street}"
                self._emit("action", seat=seat, action=ALL_IN, amount=p.bet_street, pot=self.pot,
                           total=p.bet_street, chips=p.chips)
        else:
            return  # illegal action ignored

        self._after_action()

    def _after_action(self):
        # hand ends if only one player remains
        if len(self.active_players) == 1:
            self._award_uncontested()
            return
        nxt = self._next_actor()
        if nxt is not None:
            self.to_act = nxt
            self._emit("turn", seat=nxt)
            return
        # betting round complete
        self._end_street()

    def _next_actor(self) -> int | None:
        return self._next_seat(self.to_act, lambda p: p.can_act and
                               (not p.acted or p.bet_street < self.current_bet))

    def _betting_possible(self) -> bool:
        """More than one player can still make decisions this hand."""
        return sum(1 for p in self.players if p.can_act) > 1 or any(
            p.can_act and p.bet_street < self.current_bet for p in self.players)

    def _end_street(self):
        for p in self.players:
            p.bet_street = 0
            p.acted = False
        self.current_bet = 0
        self.min_raise = self.bb_amount
        self.to_act = None
        self._emit("street_end", pot=self.pot)

        if self.street == RIVER:
            self._showdown()
            return

        self._deal_next_street()
        if not self._betting_possible():
            self._run_out_remaining()
            return
        # first to act postflop: left of button
        self.to_act = self._next_seat(self.button, lambda p: p.can_act)
        if self.to_act is None:
            self._run_out_remaining()
        else:
            self._emit("turn", seat=self.to_act)

    def _deal_next_street(self):
        idx = STREET_ORDER.index(self.street)
        self.street = STREET_ORDER[idx + 1]
        n = 3 if self.street == FLOP else 1
        new = [self.deck.draw() for _ in range(n)]
        self.board.extend(new)
        self._emit("board", street=self.street,
                   cards=[c.to_str() for c in new],
                   board=[c.to_str() for c in self.board])

    def _run_out_remaining(self):
        """All-in situation: reveal hands and deal remaining streets."""
        self._emit("reveal_all", holes={p.seat: [c.to_str() for c in p.hole]
                                        for p in self.active_players})
        while self.street != RIVER:
            self._deal_next_street()
        self._showdown()

    # -------------------------------------------------------------- showdown

    def _award_uncontested(self):
        winner = self.active_players[0]
        winner.chips += self.pot
        self.winners_info = [(winner.seat, self.pot, None)]
        self._emit("win", winners=[{"seat": winner.seat, "amount": self.pot,
                                    "hand": None}], showdown=False)
        self._finish_hand()

    def _showdown(self):
        self.street = SHOWDOWN
        contenders = self.active_players
        scores = {p.seat: evaluator.evaluate(p.hole + self.board) for p in contenders}
        self._emit("showdown",
                   holes={p.seat: [c.to_str() for c in p.hole] for p in contenders},
                   names={p.seat: evaluator.hand_name(scores[p.seat]) for p in contenders})

        # build side pots from per-player committed amounts
        committed = {p.seat: p.committed for p in self.players if p.committed > 0}
        levels = sorted({p.committed for p in contenders})
        pots = []  # (amount, eligible_seats)
        prev = 0
        for lvl in levels:
            amount = sum(min(c, lvl) - min(c, prev) for c in committed.values())
            eligible = [p.seat for p in contenders if p.committed >= lvl]
            if amount > 0:
                pots.append((amount, eligible))
            prev = lvl

        win_totals: dict[int, int] = {}
        for amount, eligible in pots:
            best = max(scores[s] for s in eligible)
            winners = [s for s in eligible if scores[s] == best]
            share, odd = divmod(amount, len(winners))
            # odd chips to earliest winner left of button
            order = []
            s = self.button
            for _ in range(len(self.players)):
                s = (s + 1) % len(self.players)
                if s in winners:
                    order.append(s)
            for i, s in enumerate(order):
                win_totals[s] = win_totals.get(s, 0) + share + (1 if i < odd else 0)

        self.winners_info = []
        for s, amt in win_totals.items():
            self.players[s].chips += amt
            self.winners_info.append((s, amt, evaluator.hand_name(scores[s])))

        self._emit("win", winners=[{"seat": s, "amount": a,
                                    "hand": evaluator.hand_name(scores[s])}
                                   for s, a, _ in self.winners_info], showdown=True)
        self._finish_hand()

    def _finish_hand(self):
        self.hand_over = True
        self.to_act = None
        busted = [p for p in self.players if p.chips <= 0 and not p.sitting_out]
        if self.config.mode == "tournament":
            for p in busted:
                p.sitting_out = True
                self._emit("eliminated", seat=p.seat)
            alive = [p for p in self.players if not p.sitting_out]
            if len(alive) == 1:
                self.game_over = True
                self._emit("game_over", winner=alive[0].seat)
            elif self.hero.sitting_out:
                self.game_over = True
                self._emit("game_over", winner=None)
        self._emit("hand_end",
                   chips={p.seat: p.chips for p in self.players})

    # ----------------------------------------------------------- serialization

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "saved_at": time.time(),
            "config": self.config.to_dict(),
            "button": self.button,
            "hand_no": self.hand_no,
            "blind_level": self.blind_level,
            "street": self.street,
            "pot": self.pot,
            "current_bet": self.current_bet,
            "min_raise": self.min_raise,
            "to_act": self.to_act,
            "hand_over": self.hand_over,
            "game_over": self.game_over,
            "board": [c.to_str() for c in self.board],
            "deck": self.deck.to_list() if self.deck else [],
            "bb_seat": getattr(self, "bb_seat", 0),
            "players": [{
                "name": p.name, "chips": p.chips, "seat": p.seat,
                "is_human": p.is_human, "personality_name": p.personality_name,
                "hole": [c.to_str() for c in p.hole],
                "in_hand": p.in_hand, "all_in": p.all_in,
                "bet_street": p.bet_street, "committed": p.committed,
                "acted": p.acted, "last_action": p.last_action,
                "sitting_out": p.sitting_out,
            } for p in self.players],
            "hand_record": self.hand_record,
        }

    @staticmethod
    def from_dict(d: dict) -> "Game":
        g = Game.__new__(Game)
        g.config = GameConfig.from_dict(d["config"])
        g.rng = random.Random()
        g.button = d["button"]
        g.hand_no = d["hand_no"]
        g.blind_level = d["blind_level"]
        g.street = d["street"]
        g.pot = d["pot"]
        g.current_bet = d["current_bet"]
        g.min_raise = d["min_raise"]
        g.to_act = d["to_act"]
        g.hand_over = d["hand_over"]
        g.game_over = d["game_over"]
        g.board = [Card.from_str(c) for c in d["board"]]
        g.deck = Deck(order=d["deck"]) if d["deck"] else None
        g.bb_seat = d.get("bb_seat", 0)
        g.winners_info = []
        g.events = []
        g.hand_record = d.get("hand_record", [])
        g.bookmark_requested = False
        g.players = []
        for pd in d["players"]:
            p = Player(pd["name"], pd["chips"], pd["seat"], pd["is_human"],
                       pd["personality_name"])
            p.hole = [Card.from_str(c) for c in pd["hole"]]
            p.in_hand = pd["in_hand"]
            p.all_in = pd["all_in"]
            p.bet_street = pd["bet_street"]
            p.committed = pd["committed"]
            p.acted = pd["acted"]
            p.last_action = pd["last_action"]
            p.sitting_out = pd["sitting_out"]
            g.players.append(p)
        return g
