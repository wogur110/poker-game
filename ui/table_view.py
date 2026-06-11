"""Shared poker table renderer + event-driven view state.

TableState consumes engine events (live game or saved replay) and keeps the
displayed table in sync, scheduling card/chip animations. TableRenderer draws
the felt, seats, cards, chips, pot and banners from a TableState.
"""
from __future__ import annotations

import math
import time

import pygame

from poker.cards import Card
from poker import evaluator
from . import theme, cardgfx, sounds

CX, CY = 590, 350          # table center
RX, RY = 405, 230          # seat ellipse radii
DECK_POS = (CX, CY - 130)  # where dealt cards fly from
HERO_CARD_W = 88
AI_CARD_W = 46
BOARD_CARD_W = 74


def seat_pos(seat: int, n: int) -> tuple[int, int]:
    a = math.radians(90 + seat * 360 / n)
    return (int(CX + RX * math.cos(a)), int(CY + RY * math.sin(a)))


def bet_pos(seat: int, n: int) -> tuple[int, int]:
    x, y = seat_pos(seat, n)
    return (int(CX + (x - CX) * 0.58), int(CY + (y - CY) * 0.54))


class SeatView:
    def __init__(self, seat, name="", chips=0, present=False, human=False,
                 personality=""):
        self.seat = seat
        self.name = name
        self.chips = chips
        self.present = present
        self.human = human
        self.personality = personality
        self.bet = 0
        self.hole: list[str] = []
        self.face_up = False
        self.dealt = False          # cards visible at all
        self.folded = False
        self.all_in = False
        self.sitting_out = False
        self.last_action = ""
        self.action_kind = ""
        self.hand_name = ""
        self.win_amount = 0
        self.flip_t0 = 0.0          # when face-up flip started


class Anim:
    """Flying card or chip stack."""

    def __init__(self, kind, src, dst, t0, dur, card=None, label=""):
        self.kind, self.src, self.dst = kind, src, dst
        self.t0, self.dur = t0, dur
        self.card, self.label = card, label

    def pos(self, now):
        t = max(0.0, min(1.0, (now - self.t0) / self.dur))
        t = 1 - (1 - t) ** 2.2  # ease-out
        return (self.src[0] + (self.dst[0] - self.src[0]) * t,
                self.src[1] + (self.dst[1] - self.src[1]) * t)

    def done(self, now):
        return now >= self.t0 + self.dur


class TableState:
    def __init__(self, reveal_hidden=False):
        self.seats: dict[int, SeatView] = {}
        self.n = 2
        self.board: list[str] = []
        self.board_flips: dict[int, float] = {}   # index -> flip start time
        self.pot = 0
        self.button = 0
        self.turn_seat: int | None = None
        self.hand_no = 0
        self.sb = self.bb = 0
        self.mode = "cash"
        self.banner = ""
        self.banner_t0 = 0.0
        self.highlight_cards: set[str] = set()
        self.reveal_hidden = reveal_hidden
        self.anims: list[Anim] = []
        self.game_over_text = ""

    def now(self):
        return time.time()

    # ----------------------------------------------------------- event apply

    def apply(self, ev: dict, animate=True) -> float:
        """Update state from one engine event; returns suggested delay (s)."""
        t = ev["type"]
        now = self.now()
        handler = getattr(self, f"_ev_{t}", None)
        if handler is None:
            return 0.0
        return handler(ev, now, animate)

    def _ev_hand_start(self, ev, now, animate):
        self.seats = {}
        players = ev["players"]
        self.n = len(players)
        for pd in players:
            sv = SeatView(pd["seat"], pd["name"], pd["chips"], True,
                          pd["human"], pd.get("personality", ""))
            sv.sitting_out = not pd["in_hand"]
            self.seats[pd["seat"]] = sv
        self.board = []
        self.board_flips = {}
        self.pot = 0
        self.button = ev["button"]
        self.turn_seat = None
        self.hand_no = ev["hand_no"]
        self.sb, self.bb = ev["sb"], ev["bb"]
        self.mode = ev.get("mode", "cash")
        self.banner = ""
        self.highlight_cards = set()
        self.anims = []
        return 0.25 if animate else 0

    def _ev_blind(self, ev, now, animate):
        sv = self.seats[ev["seat"]]
        sv.bet = ev["total"]
        sv.chips = ev["chips"]
        sv.last_action = f"{ev['label']} {ev['amount']}"
        sv.action_kind = "call"
        if animate:
            sounds.play("chips")
            self.anims.append(Anim("chips", seat_pos(sv.seat, self.n),
                                   bet_pos(sv.seat, self.n), now, 0.28))
            return 0.3
        return 0

    def _ev_deal_hole(self, ev, now, animate):
        delay = 0.0
        holes = {int(k): v for k, v in ev["holes"].items()}  # JSON keys are strings
        order = sorted(holes)
        for i, seat in enumerate(order):
            sv = self.seats[seat]
            sv.hole = holes[seat]
            sv.dealt = True
            sv.face_up = sv.human or self.reveal_hidden
            if animate:
                for j in range(2):
                    self.anims.append(Anim(
                        "card", DECK_POS, seat_pos(seat, self.n),
                        now + (i * 2 + j) * 0.07, 0.22))
                delay = (len(order) * 2) * 0.07 + 0.25
        if animate:
            sounds.play("deal")
        return delay

    def _ev_turn(self, ev, now, animate):
        self.turn_seat = ev["seat"]
        return 0

    def _ev_action(self, ev, now, animate):
        sv = self.seats[ev["seat"]]
        kind = ev["action"]
        sv.chips = ev["chips"]
        sv.bet = ev["total"]
        sv.action_kind = kind
        if kind == "fold":
            sv.folded = True
            sv.last_action = "Fold"
            if animate:
                sounds.play("fold")
        else:
            amt = ev["amount"]
            label = {"check": "Check", "call": f"Call {amt}", "bet": f"Bet {amt}",
                     "raise": f"Raise {amt}", "all_in": f"ALL-IN {amt}"}[kind]
            sv.last_action = label
            if kind == "all_in":
                sv.all_in = True
            if animate:
                if kind == "check":
                    sounds.play("check")
                else:
                    sounds.play("allin" if kind == "all_in" else "chips")
                    self.anims.append(Anim("chips", seat_pos(sv.seat, self.n),
                                           bet_pos(sv.seat, self.n), now, 0.28))
        return 0.45 if animate else 0

    def _ev_street_end(self, ev, now, animate):
        moved = False
        for sv in self.seats.values():
            if sv.bet > 0:
                if animate:
                    self.anims.append(Anim("chips", bet_pos(sv.seat, self.n),
                                           (CX, CY + 6), now, 0.3))
                sv.bet = 0
                moved = True
            sv.last_action = "" if not sv.folded else "Fold"
        self.pot = ev["pot"]
        if animate and moved:
            sounds.play("chips")
            return 0.4
        return 0

    def _ev_board(self, ev, now, animate):
        start = len(self.board)
        self.board = list(ev["board"])
        if animate:
            for i in range(start, len(self.board)):
                self.board_flips[i] = now + (i - start) * 0.25
            sounds.play("flip")
            return (len(self.board) - start) * 0.25 + 0.45
        return 0

    def _ev_reveal_all(self, ev, now, animate):
        for seat, hole in ev["holes"].items():
            sv = self.seats[int(seat)]
            sv.hole = hole
            if not sv.face_up:
                sv.face_up = True
                sv.flip_t0 = now
        if animate:
            sounds.play("flip")
            return 0.7
        return 0

    def _ev_showdown(self, ev, now, animate):
        for seat, hole in ev["holes"].items():
            sv = self.seats[int(seat)]
            sv.hole = hole
            if not sv.face_up:
                sv.face_up = True
                sv.flip_t0 = now
        for seat, name in ev.get("names", {}).items():
            self.seats[int(seat)].hand_name = name
        if animate:
            sounds.play("flip")
            return 0.9
        return 0

    def _ev_win(self, ev, now, animate):
        lines = []
        hero_won = False
        for w in ev["winners"]:
            sv = self.seats[w["seat"]]
            sv.win_amount += w["amount"]
            hero_won |= sv.human
            if w.get("hand"):
                lines.append(f"{sv.name} wins {theme.fmt_chips(w['amount'])} with {w['hand']}")
                # highlight winning five cards
                hole = [Card.from_str(c) for c in sv.hole]
                board = [Card.from_str(c) for c in self.board]
                for c in evaluator.best_five(hole + board):
                    self.highlight_cards.add(c.to_str())
            else:
                lines.append(f"{sv.name} wins {theme.fmt_chips(w['amount'])}")
        self.banner = "  |  ".join(lines)
        self.banner_t0 = now
        self.pot = 0
        self.turn_seat = None
        if animate:
            for w in ev["winners"]:
                self.anims.append(Anim("chips", (CX, CY + 6),
                                       seat_pos(w["seat"], self.n), now, 0.5))
            sounds.play("win" if hero_won else ("lose" if ev.get("showdown") else "chips"))
            return 1.2
        return 0

    def _ev_eliminated(self, ev, now, animate):
        self.seats[ev["seat"]].sitting_out = True
        return 0

    def _ev_hand_end(self, ev, now, animate):
        for seat, chips in ev["chips"].items():
            if int(seat) in self.seats:
                self.seats[int(seat)].chips = chips
        self.turn_seat = None
        return 0

    def _ev_game_over(self, ev, now, animate):
        w = ev.get("winner")
        if w is not None and w in self.seats:
            name = self.seats[w].name
            self.game_over_text = ("You win the tournament!" if self.seats[w].human
                                   else f"{name} wins the tournament")
        else:
            self.game_over_text = "You have been eliminated"
        return 0.5


# ======================================================================= draw

class TableRenderer:
    def __init__(self):
        self.felt = None

    def _build_felt(self):
        surf = pygame.Surface((theme.W, theme.H))
        surf.fill(theme.BG)
        # subtle carpet dots
        for x in range(0, theme.W, 26):
            for y in range(0, theme.H, 26):
                if (x // 26 + y // 26) % 2 == 0:
                    pygame.draw.circle(surf, (20, 25, 35), (x, y), 1)
        # wooden rail
        rail = pygame.Rect(0, 0, RX * 2 + 170, RY * 2 + 170)
        rail.center = (CX, CY)
        pygame.draw.ellipse(surf, theme.RAIL_DARK, rail)
        pygame.draw.ellipse(surf, theme.RAIL, rail.inflate(-14, -14))
        # felt with simple radial shading
        felt = rail.inflate(-44, -44)
        pygame.draw.ellipse(surf, theme.FELT_DARK, felt)
        for i in range(8):
            f = felt.inflate(-i * 26, -i * 18)
            if f.w <= 0 or f.h <= 0:
                break
            c = [int(theme.FELT_DARK[j] + (theme.FELT[j] - theme.FELT_DARK[j]) * i / 7)
                 for j in range(3)]
            pygame.draw.ellipse(surf, c, f)
        # betting line
        line = felt.inflate(-150, -110)
        pygame.draw.ellipse(surf, (44, 130, 80), line, 2)
        pygame.draw.ellipse(surf, (12, 50, 30), felt, 3)
        return surf

    # ------------------------------------------------------------------ seats

    def draw(self, surf, st: TableState, hero_seat=0, hide_hero_cards=False):
        if self.felt is None:
            self.felt = self._build_felt()
        surf.blit(self.felt, (0, 0))
        now = st.now()
        st.anims = [a for a in st.anims if not a.done(now)]

        self._draw_center(surf, st, now)
        for seat in sorted(st.seats):
            self._draw_seat(surf, st, st.seats[seat], now, hero_seat, hide_hero_cards)
        self._draw_anims(surf, st, now)
        self._draw_banner(surf, st, now)

    def _draw_center(self, surf, st, now):
        # blinds / hand info (top-left, away from the seats)
        info = f"Hand #{st.hand_no}    Blinds {st.sb}/{st.bb}"
        if st.mode == "tournament":
            info += "    TOURNAMENT"
        theme.text(surf, info, 24, (130, 200, 160), (18, 16), bold=True)
        # pot
        if st.pot > 0:
            label = f"Pot: {theme.fmt_chips(st.pot)}"
            r = theme.font(28, True).size(label)
            box = pygame.Rect(0, 0, r[0] + 28, 34)
            box.center = (CX, CY - 64)
            theme.rounded(surf, box, (14, 60, 36), 17)
            theme.rounded(surf, box, (60, 150, 100), 17, 1)
            theme.text(surf, label, 28, theme.YELLOW, box.center, align="center", bold=True)
        # board cards
        n = len(st.board)
        if n:
            w = BOARD_CARD_W
            total = 5 * w + 4 * 12
            x0 = CX - total // 2
            for i, cs in enumerate(st.board):
                flip_start = st.board_flips.get(i)
                ft = None
                if flip_start is not None:
                    ft = (now - flip_start) / 0.35
                    if ft < 0:
                        continue
                    ft = min(1.0, ft)
                card = Card.from_str(cs)
                cardgfx.draw_card(surf, card, (x0 + i * (w + 12), CY - 36), w,
                                  face_up=True, flip_t=ft,
                                  highlight=cs in st.highlight_cards,
                                  dim=bool(st.highlight_cards) and cs not in st.highlight_cards)

    def _draw_seat(self, surf, st, sv: SeatView, now, hero_seat, hide_hero_cards):
        if not sv.present:
            return
        x, y = seat_pos(sv.seat, st.n)
        is_hero = sv.seat == hero_seat
        col = theme.SEAT_COLORS[sv.seat % len(theme.SEAT_COLORS)]
        ghost = sv.folded or sv.sitting_out

        # cards behind avatar so the plate overlaps them
        if sv.dealt and not sv.folded and sv.hole:
            face_up = sv.face_up or (st.reveal_hidden and sv.hole)
            cw = HERO_CARD_W if is_hero else AI_CARD_W
            gap = 10 if is_hero else 6
            if is_hero:
                # hero's hand sits to the left of the avatar, like cards in front of you
                cx0, cy0 = x - 2 * cw - gap - 50, y - 116
            else:
                cx0, cy0 = x - cw - gap // 2, y - 92
            for i, cs in enumerate(sv.hole):
                card = Card.from_str(cs)
                ft = None
                if sv.face_up and sv.flip_t0 > 0:
                    ft = min(1.0, (now - sv.flip_t0) / 0.35)
                hl = cs in st.highlight_cards
                cardgfx.draw_card(surf, card, (cx0 + i * (cw + gap), cy0), cw,
                                  face_up=face_up and not (is_hero and hide_hero_cards),
                                  flip_t=ft if face_up else None,
                                  highlight=hl,
                                  dim=bool(st.highlight_cards) and not hl and sv.face_up)

        # turn glow
        if st.turn_seat == sv.seat:
            pulse = 4 + int(2 * math.sin(now * 6))
            pygame.draw.circle(surf, theme.GOLD, (x, y - 6), 40 + pulse, 3)

        # avatar
        avcol = tuple(c // 3 for c in col) if ghost else col
        pygame.draw.circle(surf, avcol, (x, y - 6), 34)
        pygame.draw.circle(surf, (16, 18, 24), (x, y - 6), 34, 3)
        theme.text(surf, sv.name[:1].upper(), 38, theme.WHITE, (x, y - 7),
                   align="center", bold=True)

        # name plate
        plate = pygame.Rect(0, 0, 138, 46)
        plate.midtop = (x, y + 24)
        theme.rounded(surf, plate, (12, 14, 20) if not ghost else (10, 11, 14), 9)
        border = theme.GOLD if st.turn_seat == sv.seat else (70, 76, 90)
        theme.rounded(surf, plate, border, 9, 2)
        ncol = theme.GREY_DARK if ghost else theme.WHITE
        theme.text(surf, sv.name, 22, ncol, (plate.centerx, plate.top + 12),
                   align="center", bold=True)
        chips_s = "OUT" if sv.sitting_out else theme.fmt_chips(sv.chips)
        theme.text(surf, chips_s, 22, theme.GREY_DARK if ghost else theme.GOLD,
                   (plate.centerx, plate.bottom - 12), align="center")
        if not sv.human and sv.personality and not ghost:
            theme.text(surf, sv.personality, 17, (110, 120, 140),
                       (plate.centerx, plate.bottom + 10), align="center")

        # dealer button
        if st.button == sv.seat and not sv.sitting_out:
            bx = x + (40 if x <= CX else -40)
            by = y - 36
            pygame.draw.circle(surf, (240, 240, 235), (bx, by), 13)
            pygame.draw.circle(surf, (120, 110, 80), (bx, by), 13, 2)
            theme.text(surf, "D", 20, (60, 50, 20), (bx, by), align="center", bold=True)

        # bet chips in front of seat
        if sv.bet > 0:
            bxy = bet_pos(sv.seat, st.n)
            self._chip_stack(surf, bxy, sv.bet)
            theme.text(surf, theme.fmt_chips(sv.bet), 21, theme.WHITE,
                       (bxy[0], bxy[1] - 22), align="center", bold=True)

        # action tag
        if sv.last_action and not sv.sitting_out:
            kind = sv.action_kind or "call"
            color = theme.ACTION_COLORS.get(kind, theme.GREY)
            tag = theme.font(20, True).render(sv.last_action, True, theme.WHITE)
            box = tag.get_rect(midtop=(x, plate.bottom + (22 if not sv.human and sv.personality else 4)))
            bg = box.inflate(16, 8)
            theme.rounded(surf, bg, tuple(int(c * 0.5) for c in color), 8)
            theme.rounded(surf, bg, color, 8, 2)
            surf.blit(tag, box)

        # winner flash
        if sv.win_amount > 0:
            wob = math.sin(now * 5) * 3
            theme.text(surf, f"+{theme.fmt_chips(sv.win_amount)}", 30, theme.YELLOW,
                       (x, y - 64 + wob), align="center", bold=True)

        # hand name at showdown
        if sv.hand_name and sv.face_up and not sv.folded:
            theme.text(surf, sv.hand_name, 19, (200, 210, 160),
                       (x, y + (96 if not sv.human else 84)), align="center")

    def _chip_stack(self, surf, pos, amount):
        x, y = int(pos[0]), int(pos[1])
        denoms = [(1000, (40, 40, 46)), (500, (150, 80, 170)),
                  (100, (30, 30, 30)), (25, (40, 120, 60)), (5, (170, 60, 60)),
                  (1, (210, 210, 210))]
        # normalize color list: high chips dark blue/black
        denoms = [(1000, (50, 60, 90)), (500, (120, 70, 160)), (100, (35, 35, 40)),
                  (25, (35, 110, 60)), (5, (160, 60, 60)), (1, (200, 200, 205))]
        stacks = []
        rest = amount
        for d, c in denoms:
            cnt = min(rest // d, 6)
            rest -= cnt * d
            if cnt:
                stacks.append((cnt, c))
        if not stacks:
            stacks = [(1, (160, 60, 60))]
        sx = x - (len(stacks) - 1) * 9
        for cnt, c in stacks[:3]:
            for i in range(cnt):
                yy = y - i * 4
                pygame.draw.ellipse(surf, c, (sx - 11, yy - 5, 22, 11))
                pygame.draw.ellipse(surf, (235, 235, 235), (sx - 11, yy - 5, 22, 11), 1)
            sx += 18

    def _draw_anims(self, surf, st, now):
        for a in st.anims:
            if now < a.t0:
                continue
            x, y = a.pos(now)
            if a.kind == "card":
                img = cardgfx.card_back(AI_CARD_W)
                surf.blit(img, (x - img.get_width() // 2, y - img.get_height() // 2))
            else:
                self._chip_stack(surf, (x, y), 100)

    def _draw_banner(self, surf, st, now):
        if not st.banner:
            return
        age = now - st.banner_t0
        alpha = 255 if age < 4 else max(0, int(255 * (1 - (age - 4) / 1.5)))
        if alpha <= 0:
            return
        img = theme.font(30, True).render(st.banner, True, theme.WHITE)
        box = img.get_rect(center=(CX, CY + 96))
        bg = box.inflate(36, 18)
        panel = pygame.Surface(bg.size, pygame.SRCALPHA)
        theme.rounded(panel, panel.get_rect(), (8, 10, 14, min(220, alpha)), 12)
        theme.rounded(panel, panel.get_rect(), (*theme.GOLD, alpha), 12, 2)
        img.set_alpha(alpha)
        surf.blit(panel, bg)
        surf.blit(img, box)
