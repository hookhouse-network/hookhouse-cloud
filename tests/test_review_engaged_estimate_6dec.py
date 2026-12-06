"""6 Dec (Heal and Improve): YouTube Analytics fills engaged views in 2-3 days late, so the 21:00 review judged a
week's newest videos on raw views (which count every replay: 40-50 % of them are engaged views on most channels) and
nearly every Short became a 'few likes' weak point. Their engaged views are now estimated from the channel's own
measured share. And Instagram rows had no title (Brain Snack's plan items have no topic): the YouTube title names
the same video."""
import time

from engine import analytics, daily_review, stats_fetch

NOW = time.time()


def _v(title, views, **kw):
    base = {"id": title, "item": title, "title": title, "topic": title, "kind": "short", "hours": 30, "slot": "22:30",
            "music": "", "seconds": 40, "views": views, "engaged_views": None, "engaged_est": None,
            "avg_pct_viewed": None, "avg_view_s": None, "likes": None, "comments": None, "shares": None,
            "saves": None, "subs_gained": None}
    base.update(kw)
    return base


def test_a_new_video_is_judged_on_its_estimated_engaged_views():
    ok = daily_review.judge([_v("loop", 1000, engaged_est=450, likes=10)])            # 2.2 per 100 engaged
    assert not any("few likes" in w for w in ok["weak"])
    weak = daily_review.judge([_v("quiz", 1000, engaged_est=450, likes=6)])           # 1.3 per 100 engaged
    assert any("few likes for the engaged views (estimated) (1.3%" in w for w in weak["weak"])
    measured = daily_review.judge([_v("old", 1000, engaged_views=300, engaged_est=900, likes=8)])
    assert not any("few likes" in w for w in measured["weak"])                       # a measured count wins
    raw = daily_review.judge([_v("reel", 1000, likes=8)])                              # nothing known: raw views
    assert any("few likes for the views (0.8%" in w for w in raw["weak"])


def _db(tmp_path, rows):
    db = tmp_path / "a.db"
    conn = analytics.connect(db)
    for r in rows:
        analytics.record(conn, **r)
    conn.commit()
    conn.close()
    return db


def _row(item, views, engaged, hours=168.0, channel="brain_snack", platform="youtube", posted=None):
    return {"channel": channel, "platform": platform, "item_id": item, "video_id": item.upper(), "format": "short",
            "posted_at": posted or NOW - 9 * 86400, "hours_after": hours, "views": views, "engaged_views": engaged}


def test_the_share_comes_from_each_videos_newest_measured_snapshot(tmp_path):
    db = _db(tmp_path, [_row("a", 1000, 400), _row("a", 2000, 1000, hours=192.0),      # newest of 'a': 0.5
                        _row("b", 1000, 450), _row("c", 1000, 400),
                        _row("x", 1000, 300, channel="money_cheat_codes"), _row("y", 1000, 300, channel="money_cheat_codes")])
    ratios = daily_review.engaged_ratios(analytics.connect(db), NOW)
    assert ratios == {("brain_snack", "youtube"): 0.45}                               # 2 videos: not enough to say


def test_review_rows_get_the_estimate_and_instagram_rows_the_youtube_title(tmp_path, monkeypatch):
    db = _db(tmp_path, [_row("a", 1000, 400), _row("b", 1000, 500), _row("c", 1000, 450)])
    real = analytics.connect
    monkeypatch.setattr(analytics, "connect", lambda *a, **k: real(db))
    posted = NOW - 30 * 3600
    monkeypatch.setattr(stats_fetch, "posted_videos", lambda: [
        {"id": "YT1", "item": "new", "platform": "youtube", "channel": "brain_snack", "posted_at": posted,
         "title": "", "format": "short"},
        {"id": "IG1", "item": "new", "platform": "instagram", "channel": "brain_snack", "posted_at": posted,
         "title": "", "format": "short"}])
    monkeypatch.setattr(stats_fetch, "live_stats", lambda: {"videos": {"YT1": {
        "title": "Watch balls double and flood a brain", "views": 800, "likes": 8, "comments": 0}}})
    monkeypatch.setattr(daily_review, "_plan_items", lambda days: {"new": {"id": "new", "youtube_id": "YT1",
                                                                          "topic": None, "kind": "short"}})
    out = daily_review.collect(now=NOW)
    yt, ig = out[("youtube", "brain_snack")][0], out[("instagram", "brain_snack")][0]
    assert yt["engaged_est"] == 360 and yt["engaged_views"] is None                   # 800 views x 0.45
    assert ig["title"] == "Watch balls double and flood a brain" and ig["engaged_est"] is None
    assert not any("few likes" in w for w in daily_review.judge([yt])["weak"])        # 8 / 360 = 2.2 per 100
