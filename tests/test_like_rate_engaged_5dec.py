"""5 Dec (Heal and Improve): YouTube counts a view at every start or replay (Shorts since 31 Mar 2025, every video
since 24 Aug 2026); its engaged views keep the old count the 2 % like benchmark was made for. On raw views nearly
every Short was a 'few likes' weak point. And the Brain Snack format bandit now scores formats by views on both
platforms (stayed % alone rated the quiz ladder like the physics loops)."""
import json

from engine import analytics, content_tuning as ct, daily_review


def _v(title, views, **kw):
    base = {"id": title, "item": title, "title": title, "topic": title, "kind": "short", "hours": 96, "slot": "22:30",
            "music": "", "seconds": 40, "views": views, "engaged_views": None, "avg_pct_viewed": None,
            "avg_view_s": None, "likes": None, "comments": None, "shares": None, "saves": None, "subs_gained": None}
    base.update(kw)
    return base


def test_youtube_likes_are_measured_per_engaged_view():
    ok = daily_review.judge([_v("loop", 1000, engaged_views=300, likes=8)])          # 2.7 per 100 engaged
    assert not any("few likes" in w for w in ok["weak"])
    weak = daily_review.judge([_v("quiz", 1000, engaged_views=600, likes=6)])        # 1.0 per 100 engaged
    assert any("few likes for the engaged views (1.0%" in w for w in weak["weak"])
    ig = daily_review.judge([_v("reel", 1000, likes=8)])                             # no engaged count: raw views
    assert any("few likes for the views (0.8%" in w for w in ig["weak"])


def _db(tmp_path, rows):
    db = tmp_path / "a.db"
    conn = analytics.connect(db)
    for r in rows:
        analytics.record(conn, **r)
    conn.commit()
    conn.close()
    return db


def test_the_writers_like_signal_uses_engaged_views_too(tmp_path):
    base = {"channel": "bs", "format": "short", "posted_at": 1.0, "hours_after": 96}
    db = _db(tmp_path, [
        {**base, "platform": "youtube", "item_id": "a", "video_id": "A", "views": 1000, "engaged_views": 400,
         "likes": 12},
        {**base, "platform": "instagram", "item_id": "a", "video_id": "a1", "views": 600, "likes": 6}])
    s = ct.signals("bs", db)
    assert round(s["like_rate"], 2) == round(100 * 18 / (400 + 600), 2)


def test_brain_snack_formats_are_scored_by_views_on_both_platforms(tmp_path, monkeypatch):
    labels = {"m1": "multiply", "m2": "multiply", "l1": "ladder", "l2": "ladder", "young": "ladder"}
    f = tmp_path / "snack_formats.json"
    f.write_text(json.dumps(labels))
    monkeypatch.setattr(ct, "FORMATS_FILE", f)
    rows = []
    for iid, yt, ig in (("m1", 1000, 2400), ("m2", 1100, 2000), ("l1", 170, 240), ("l2", 160, 260)):
        rows += [{"channel": "brain_snack", "platform": "youtube", "format": "short", "posted_at": 1.0,
                  "item_id": iid, "video_id": iid.upper(), "hours_after": 72, "views": yt, "stayed_pct": 45.0},
                 {"channel": "brain_snack", "platform": "instagram", "format": "short", "posted_at": 1.0,
                  "item_id": iid, "video_id": iid + "i", "hours_after": 72, "views": ig}]
    rows.append({"channel": "brain_snack", "platform": "youtube", "format": "short", "posted_at": 1.0,
                 "item_id": "young", "video_id": "Y", "hours_after": 6, "views": 5000})     # too young to count
    db = _db(tmp_path, rows)
    sc = ct.format_scores(db=db)
    assert set(sc) == {"multiply", "ladder"} and len(sc["ladder"]) == 2                # the 6-hour video waits
    assert min(sc["multiply"]) > max(sc["ladder"])            # same stayed % (45), very different views
    from engine import bandit
    assert bandit.record(sc) == {"multiply": (2, 0), "ladder": (0, 2)}
