"""27 Nov (P8 bandits): Thompson sampling picks the proven option most, still tries untested ones, rarely a loser;
Brain Snack formats learn from their own views."""
import random

from engine import bandit


def test_thompson_prefers_the_winner_and_keeps_testing():
    scores = {"spiral": [90, 80, 85, 95], "race": [10, 20, 15, 5]}
    picks = [bandit.pick(["spiral", "race", "ladder"], scores, rng=random.Random(s))[0] for s in range(200)]
    assert picks.count("spiral") > 100                      # the winner most of the time
    assert picks.count("ladder") > 5                        # untested still tried
    assert picks.count("race") < picks.count("ladder")      # the loser least
    assert bandit.record(scores) == {"spiral": (4, 0), "race": (0, 4)}


def test_why_says_what_it_did():
    o, why = bandit.pick(["a"], {}, rng=random.Random(1))
    assert o == "a" and "testing" in why
    o, why = bandit.pick(["a", "b"], {"a": [9, 9, 9], "b": [1]}, rng=random.Random(1))
    assert "Thompson pick" in why


def test_brain_snack_formats_follow_their_views(monkeypatch, tmp_path):
    from engine import content_tuning as ct
    from engine.snack import maker
    monkeypatch.setattr(ct, "made_as", lambda cid: {f"{p[0]}{i}": p for i in range(4) for p in ("spiral", "race")})
    # 5 Dec: formats are scored by their videos' views (both platforms, 2 days or older), no longer via label_scores
    monkeypatch.setattr(ct, "_rows", lambda cid, db=None: [
        {"item_id": f"{p}{i}", "platform": "youtube", "hours_after": 72, "views": 1000.0, "engaged_views": v}
        for i in range(4) for p, v in (("s", 500.0), ("r", 200.0))])
    assert set(ct.format_scores()) == {"spiral", "race"}
    monkeypatch.setattr(maker, "ready_formats", lambda: {"spiral", "race"})
    monkeypatch.setattr(maker, "FORMATS", ["spiral", "race"])
    random.seed(3)
    got = [maker.choose_format([], made=[]) for _ in range(60)]
    assert got.count("spiral") > got.count("race")
