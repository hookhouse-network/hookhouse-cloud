"""5 Dec S6 checks: '0.0 -> 0.0 (keep)' passed the old verdict test (0 >= 0 x 1.1), so rules that changed nothing were
kept as proven (Clutch Tales shares 30 Nov, Deep Blue comments 4 Dec); and the engagement signals are counted per
engaged view on YouTube (views there count every replay), while a running experiment keeps the count it started with."""
import sqlite3

from engine import scorecard as sc

DAY = 86400.0
NOW = 1_800_000_000.0


def test_a_keep_needs_a_real_gain():
    assert not sc.gained(0.0, 0.0) and sc.gained(0.0, 0.1)
    assert not sc.gained(0.1, 0.105) and sc.gained(0.1, 0.11) and sc.gained(0.1, 0.18)


def test_old_false_keeps_are_rejudged_and_leave_the_proven_rules():
    shares_old = "Build one 'you have to send this' moment: old wording"
    state = {
        "clutch_tales": {"kept": [shares_old], "history": [
            {"signal": "shares", "rule": shares_old, "baseline": 0.0, "value": 0.0, "verdict": "keep"}]},
        "deep_blue_files": {"kept": [sc.RULES["comments"]], "history": [
            {"signal": "comments", "rule": sc.RULES["comments"], "baseline": 0.0, "value": 0.0, "verdict": "keep"}]},
        "brain_snack": {"kept": [sc.RULES["shares"]], "history": [
            {"signal": "shares", "rule": sc.RULES["shares"], "baseline": 0.1, "value": 0.18, "verdict": "keep"}]}}
    sc.rejudge(state)
    assert state["clutch_tales"]["kept"] == [] and state["deep_blue_files"]["kept"] == []
    assert state["clutch_tales"]["history"][0]["verdict"] == "revert" and "rejudged" in state["clutch_tales"]["history"][0]
    assert state["brain_snack"]["kept"] == [sc.RULES["shares"]]                       # a real gain stays proven
    assert state["brain_snack"]["history"][0]["verdict"] == "keep"
    assert sc.writer_rule("deep_blue_files", state) == ""


def test_the_loaded_state_is_already_corrected(tmp_path, monkeypatch):
    import json
    p = tmp_path / "experiments.json"
    p.write_text(json.dumps({"deep_blue_files": {"kept": [sc.RULES["comments"]], "history": [
        {"signal": "comments", "rule": sc.RULES["comments"], "baseline": 0.0, "value": 0.0, "verdict": "keep"}]}}))
    monkeypatch.setattr(sc, "STATE", p)
    assert sc._load()["deep_blue_files"]["kept"] == []


def _db(path, rows):
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE video_metrics (item_id TEXT, channel TEXT, platform TEXT, posted_at REAL, "
                  "hours_after REAL, views REAL, engaged_views REAL, stayed_pct REAL, avg_pct_viewed REAL, "
                  "shares REAL, saves REAL, comments REAL, likes REAL)")
        c.executemany("INSERT INTO video_metrics VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return path


def _yt(i, posted, views=3000, engaged=1000, likes=20, shares=2):
    return (f"y{i}", "bs", "youtube", posted, 72, views, engaged, 60.0, 70.0, shares, 0, 0, likes)


def test_engagement_is_counted_per_engaged_view_on_youtube(tmp_path):
    db = _db(tmp_path / "a.db", [_yt(i, NOW - 3 * DAY) for i in range(3)])
    seen = sc.measure("bs", NOW - 14 * DAY, db)["signals"]
    raw = sc.measure("bs", NOW - 14 * DAY, db, per="views")["signals"]
    assert seen["likes"] == 20.0 and raw["likes"] == round(1000 * 20 / 3000, 2)       # 2 % of engaged views
    assert seen["hook"] == raw["hook"] == 60.0                                         # percentages unchanged


def test_a_running_experiment_is_judged_on_the_count_it_started_with(tmp_path):
    db = _db(tmp_path / "b.db", [_yt(i, NOW - 3 * DAY) for i in range(3)])
    old = {"bs": {"kept": [], "history": [], "active": {
        "signal": "likes", "rule": sc.RULES["likes"], "start": NOW - 8 * DAY, "baseline": 6.5, "gap": 0.7}}}
    d = sc.decide("bs", NOW, db, old)                    # raw views: 6.67 vs 6.5 -> no 10 % gain
    assert d["verdict"] == "revert"
    new = {"bs": {"kept": [], "history": [], "active": {
        "signal": "likes", "rule": sc.RULES["likes"], "start": NOW - 8 * DAY, "baseline": 15.0, "gap": 0.25,
        "per": "seen"}}}
    assert sc.decide("bs", NOW, db, new)["verdict"] == "keep"                          # engaged: 20 vs 15
    fresh = {}
    sc.decide("bs", NOW, db, fresh)
    assert fresh["bs"]["active"]["per"] == "seen"
