"""Study mode tests: lessons, grading, random generation, review
reconstruction and stats persistence (engine only, no UI)."""
import json
import os
import random
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("XDG_DATA_HOME", tempfile.mkdtemp(prefix="pokerstudy_"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from poker import ai, saves, study, study_scenarios
from poker.advisor import Recommendation
from poker.game import Game, GameConfig, FOLD, CHECK, CALL, RAISE, ALL_IN


def test_lessons():
    for i, lesson in enumerate(study_scenarios.LESSONS):
        spot = study_scenarios.build(lesson, random.Random(i))
        g = spot.game
        assert g.to_act == 0 and g.legal_actions(0), lesson.title
        assert [c.to_str() for c in g.player(0).hole] == list(lesson.hero)
        study.prepare(spot, random.Random(i))
        assert spot.recs and all(r.reasons for r in spot.recs), lesson.title
        assert study.history_lines(spot.events), lesson.title
    cats = {l.category for l in study_scenarios.LESSONS}
    assert cats == {k for k, _ in study.CATEGORIES}, "every category has a lesson"
    print(f"lessons: OK ({len(study_scenarios.LESSONS)} built + advisor)")


def test_lesson_best_actions():
    """Spots with an unambiguous best line must grade that way."""
    by = {l.title: l for l in study_scenarios.LESSONS}

    def best(title, seed=1):
        spot = study_scenarios.build(by[title], random.Random(seed))
        study.prepare(spot, random.Random(seed))
        return spot.recs[0]

    assert best("Premium pair under the gun").action in (RAISE, ALL_IN)
    assert best("Junk facing a raise").action == FOLD
    assert best("Missed it all on the river").action == FOLD
    assert best("Top pair: bet for value").action in (RAISE, ALL_IN)
    assert best("Blind defence vs a shove").action == CALL
    print("lesson best actions: OK")


def _rec(action, amount, score):
    return Recommendation(action, amount, "x", score, ["because"])


def test_grading():
    recs = [_rec(RAISE, 600, 80), _rec(CALL, 0, 70), _rec(RAISE, 1500, 55),
            _rec(ALL_IN, 5000, 40), _rec(FOLD, 0, 20)]
    assert study.grade(recs, RAISE, 600).tier == "best"
    g = study.grade(recs, CALL, 0)
    assert g.tier == "good" and g.correct
    assert study.grade(recs, RAISE, 700).picked.amount == 600   # nearest size
    assert study.grade(recs, RAISE, 1400).picked.amount == 1500
    assert study.grade(recs, ALL_IN, 5000).picked.action == ALL_IN
    f = study.grade(recs, FOLD, 0)
    assert f.tier == "mistake" and not f.correct
    print("grading: OK")


def test_random_generation():
    rng = random.Random(7)
    for cat, _label in study.CATEGORIES:
        spot = study.generate_random_spot(rng, cat)
        assert spot is not None, cat
        g = spot.game
        assert g.to_act == 0 and g.legal_actions(0), cat
        assert spot.category == cat, f"wanted {cat}, got {spot.category}"
        assert spot.events and spot.events[0]["type"] == "hand_start"
        assert study.classify(g, 0) == spot.category, cat
    spot = study.generate_random_spot(rng)   # no category filter
    assert spot is not None and spot.game.to_act == 0
    print("random generation: OK (all categories)")


def test_review_reconstruction():
    """Reconstructed games must match the live game at every hero decision."""
    checked = 0
    for seed in range(10):
        rng = random.Random(seed)
        cfg = GameConfig(mode="cash", num_players=3 + seed % 4,
                         starting_chips=4000, small_blind=25, big_blind=50,
                         difficulty="Easy")
        g = Game(cfg, rng)
        g.start_hand()
        expected = []   # (idx, pot, chips, current_bet, la_keys, call, raise_info)
        guard = 0
        while not g.hand_over and g.to_act is not None and guard < 300:
            guard += 1
            seat = g.to_act
            if seat == 0:
                la = g.legal_actions(0)
                expected.append((len(g.hand_record) - 1, g.pot,
                                 [p.chips for p in g.players], g.current_bet,
                                 sorted(la), la.get("call"), la.get("raise")))
            act, amt = ai.decide(g, g.player(seat), rng)
            g.apply_action(seat, act, amt)

        record = json.loads(json.dumps(g.hand_record))  # like a saved hand
        idxs = study.decision_points(record)
        assert idxs == [e[0] for e in expected], f"seed {seed}: {idxs}"
        for idx, pot, chips, cb, la_keys, call_amt, rinfo in expected:
            r = study.reconstruct_at(record, idx)
            assert r.to_act == 0
            assert r.pot == pot, f"seed {seed} idx {idx}: pot {r.pot} != {pot}"
            assert [p.chips for p in r.players] == chips, f"seed {seed} idx {idx}"
            assert r.current_bet == cb, f"seed {seed} idx {idx}"
            la2 = r.legal_actions(0)
            assert sorted(la2) == la_keys, f"seed {seed} idx {idx}: {la2}"
            if call_amt is not None:
                assert la2["call"] == call_amt, f"seed {seed} idx {idx}"
            if rinfo:
                assert la2["raise"]["min_to"] == rinfo["min_to"], f"seed {seed} idx {idx}"
                assert la2["raise"]["max_to"] == rinfo["max_to"], f"seed {seed} idx {idx}"
            checked += 1
    assert checked >= 8, f"only {checked} decision points exercised"
    print(f"review reconstruction: OK ({checked} decision points)")


def test_review_spots():
    rng = random.Random(3)
    record = None
    for seed in range(20):
        rng = random.Random(seed)
        cfg = GameConfig(num_players=4, starting_chips=3000, small_blind=25,
                         big_blind=50, difficulty="Easy")
        g = Game(cfg, rng)
        g.start_hand()
        guard = 0
        while not g.hand_over and g.to_act is not None and guard < 300:
            guard += 1
            act, amt = ai.decide(g, g.player(g.to_act), rng)
            g.apply_action(g.to_act, act, amt)
        if study.decision_points(g.hand_record):
            record = json.loads(json.dumps(g.hand_record))
            break
    assert record is not None, "no hand with a hero decision in 20 seeds"
    doc = {"meta": {"hand_no": 1}, "events": record}
    spots = study.review_spots(doc)
    assert spots, "review produced no spots"
    graded = 0
    for s in spots:
        assert s.game.to_act == 0 and s.source == "review"
        assert s.past is not None
        study.prepare(s, rng)
        assert s.recs
        if study.grade(s.recs, *s.past) is not None:
            graded += 1
    assert graded > 0, "no past action could be graded"
    print(f"review spots: OK ({len(spots)} spots, {graded} past actions graded)")


def test_stats():
    saves.save_study_stats({"categories": {}, "best_streak": 0})  # reset
    saves.record_study_result("preflop", True, 1)
    saves.record_study_result("preflop", False, 0)
    saves.record_study_result("draws", True, 3)
    s = saves.load_study_stats()
    assert s["categories"]["preflop"] == {"asked": 2, "correct": 1}
    assert s["categories"]["draws"] == {"asked": 1, "correct": 1}
    assert s["best_streak"] == 3
    print("study stats: OK")


if __name__ == "__main__":
    test_lessons()
    test_lesson_best_actions()
    test_grading()
    test_random_generation()
    test_review_reconstruction()
    test_review_spots()
    test_stats()
    print("ALL STUDY TESTS PASSED")
