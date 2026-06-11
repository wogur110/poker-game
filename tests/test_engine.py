"""Engine smoke tests: evaluator correctness + full random games."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from poker.cards import Card
from poker import evaluator
from poker.game import Game, GameConfig, FOLD, CHECK, CALL, RAISE, ALL_IN
from poker import ai


def C(*ss):
    return [Card.from_str(s) for s in ss]


def test_evaluator():
    royal = evaluator.evaluate(C("As", "Ks", "Qs", "Js", "Ts", "2d", "3c"))
    assert royal[0] == 8 and royal[1] == 14
    assert evaluator.hand_name(royal) == "Royal Flush"

    wheel_sf = evaluator.evaluate(C("As", "2s", "3s", "4s", "5s", "Kd", "Kc"))
    assert wheel_sf == (8, 5)

    quads = evaluator.evaluate(C("9s", "9h", "9d", "9c", "As", "2d", "3c"))
    assert quads == (7, 9, 14)

    fh = evaluator.evaluate(C("Ks", "Kh", "Kd", "Tc", "Ts", "2d", "3c"))
    assert fh == (6, 13, 10)
    # two trips -> full house with higher pair
    fh2 = evaluator.evaluate(C("Ks", "Kh", "Kd", "Tc", "Ts", "Td", "3c"))
    assert fh2 == (6, 13, 10)

    flush = evaluator.evaluate(C("As", "Js", "9s", "7s", "2s", "Kd", "Kc"))
    assert flush[0] == 5 and flush[1] == 14

    wheel = evaluator.evaluate(C("Ah", "2s", "3d", "4c", "5s", "Kd", "Kc"))
    assert wheel == (4, 5)

    straight = evaluator.evaluate(C("9h", "8s", "7d", "6c", "5s", "Ad", "Ac"))
    assert straight == (4, 9)

    trips = evaluator.evaluate(C("9s", "9h", "9d", "Ac", "Ks", "2d", "3c"))
    assert trips == (3, 9, 14, 13)

    tp = evaluator.evaluate(C("9s", "9h", "Kd", "Kc", "As", "2d", "3c"))
    assert tp == (2, 13, 9, 14)
    # three pairs -> best two + best kicker
    tp3 = evaluator.evaluate(C("9s", "9h", "Kd", "Kc", "As", "Ad", "3c"))
    assert tp3 == (2, 14, 13, 9)

    pair = evaluator.evaluate(C("9s", "9h", "Kd", "Qc", "Js", "2d", "3c"))
    assert pair == (1, 9, 13, 12, 11)

    hc = evaluator.evaluate(C("As", "Kh", "Qd", "Jc", "9s", "2d", "3c"))
    assert hc == (0, 14, 13, 12, 11, 9)

    # comparison sanity
    assert royal > quads > fh > flush > straight > trips > tp > pair > hc
    print("evaluator: OK")


def test_equity_sanity():
    rng = random.Random(42)
    aa = ai.estimate_equity(C("As", "Ah"), [], 1, 600, rng)
    seventwo = ai.estimate_equity(C("7s", "2h"), [], 1, 600, rng)
    assert aa > 0.78, f"AA equity {aa}"
    assert seventwo < 0.45, f"72o equity {seventwo}"
    # made nuts on board
    nuts = ai.estimate_equity(C("As", "Ks"), C("Qs", "Js", "Ts"), 3, 400, rng)
    assert nuts > 0.9, f"royal equity {nuts}"
    print(f"equity: OK (AA={aa:.2f}, 72o={seventwo:.2f}, royal={nuts:.2f})")


def play_random_game(seed: int, mode: str, n_players: int, max_hands: int = 60):
    rng = random.Random(seed)
    cfg = GameConfig(mode=mode, num_players=n_players, starting_chips=2000,
                     small_blind=25, big_blind=50, blind_up_hands=4,
                     difficulty="Easy")
    g = Game(cfg, random.Random(seed))
    total_start = sum(p.chips for p in g.players)
    hands = 0
    while not g.game_over and hands < max_hands:
        if not g.can_start_hand():
            break
        g.start_hand()
        hands += 1
        guard = 0
        while not g.hand_over:
            guard += 1
            assert guard < 500, "betting loop did not terminate"
            seat = g.to_act
            assert seat is not None, "no actor but hand not over"
            p = g.player(seat)
            la = g.legal_actions(seat)
            assert la, f"empty legal actions for actor {seat}"
            # mix of random and AI actions to fuzz the engine
            if rng.random() < 0.5:
                act, amt = ai.decide(g, p, rng)
            else:
                choices = []
                choices.append((FOLD, 0))
                if "check" in la:
                    choices.append((CHECK, 0))
                if "call" in la:
                    choices.append((CALL, 0))
                if "raise" in la:
                    t = rng.randint(la["raise"]["min_to"], la["raise"]["max_to"])
                    choices.append((RAISE, t))
                choices.append((ALL_IN, 0))
                act, amt = rng.choice(choices)
            g.apply_action(seat, act, amt)
        g.events.clear()
        # chip conservation (cash mode rebuys change totals at start_hand only)
        if mode == "tournament":
            assert sum(p.chips for p in g.players) == total_start, "chips leaked"
        for p in g.players:
            assert p.chips >= 0, f"negative chips for {p.name}"
    return hands


def test_random_games():
    total = 0
    for seed in range(20):
        total += play_random_game(seed, "tournament", 2 + seed % 7)
    for seed in range(10):
        total += play_random_game(1000 + seed, "cash", 2 + seed % 7)
    print(f"random games: OK ({total} hands played)")


def test_serialization():
    rng = random.Random(7)
    cfg = GameConfig(mode="cash", num_players=4, starting_chips=3000)
    g = Game(cfg, rng)
    g.start_hand()
    # play two actions then round-trip
    for _ in range(2):
        if g.to_act is None or g.hand_over:
            break
        act, amt = ai.decide(g, g.player(g.to_act), rng)
        g.apply_action(g.to_act, act, amt)
    d = g.to_dict()
    import json
    g2 = Game.from_dict(json.loads(json.dumps(d)))
    assert g2.pot == g.pot and g2.to_act == g.to_act and g2.street == g.street
    assert [p.chips for p in g2.players] == [p.chips for p in g.players]
    # restored game must be playable to completion
    guard = 0
    while not g2.hand_over and guard < 200:
        guard += 1
        act, amt = ai.decide(g2, g2.player(g2.to_act), rng)
        g2.apply_action(g2.to_act, act, amt)
    assert g2.hand_over
    print("serialization: OK")


def test_advisor():
    from poker import advisor
    rng = random.Random(3)
    cfg = GameConfig(num_players=4, starting_chips=5000)
    g = Game(cfg, rng)
    g.start_hand()
    # advance until it's hero's turn
    guard = 0
    while g.to_act != 0 and not g.hand_over and guard < 100:
        guard += 1
        act, amt = ai.decide(g, g.player(g.to_act), rng)
        g.apply_action(g.to_act, act, amt)
    if g.to_act == 0:
        recs = advisor.recommend(g, 0, rng)
        assert recs, "advisor returned nothing"
        assert all(r.reasons for r in recs)
        assert recs == sorted(recs, key=lambda r: r.score, reverse=True)
        print(f"advisor: OK ({len(recs)} options, top: {recs[0].label} [{recs[0].score}])")
    else:
        print("advisor: skipped (hero never to act)")


if __name__ == "__main__":
    test_evaluator()
    test_equity_sanity()
    test_random_games()
    test_serialization()
    test_advisor()
    print("ALL ENGINE TESTS PASSED")
