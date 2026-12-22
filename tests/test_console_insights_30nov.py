"""P10 'includes' (30 Nov): the Control Center's top chart per platform, what changed in each channel, the viewers'
comments in one place and who does what."""
import sqlite3

import pytest

pytest.importorskip("starlette")                  # the Control Center is PC-only; CI installs the cloud requirements
from starlette.testclient import TestClient  # noqa: E402

from engine.console import app as console  # noqa: E402
from engine.console import insights  # noqa: E402

NOW = 1_800_000_000.0


def _db(path):
    c = sqlite3.connect(str(path))
    c.execute("CREATE TABLE video_metrics (item_id TEXT, channel TEXT, platform TEXT, video_id TEXT, topic TEXT, "
              "posted_at REAL, views REAL)")
    c.executemany("INSERT INTO video_metrics VALUES (?,?,?,?,?,?,?)", [
        ("a", "brain_snack", "youtube", "YT1", "Read this fast", NOW - 86400, 900),
        ("a", "brain_snack", "youtube", "YT1", "Read this fast", NOW - 86400, 1300),   # newer snapshot: max counts
        ("b", "clutch_tales", "youtube", "YT2", "Kobe 81", NOW - 2 * 86400, 200),
        ("c", "brain_snack", "instagram", "IG1", "Orb maze", NOW - 86400, 2500),
        ("d", "brain_snack", "youtube", "YT3", "Too old", NOW - 30 * 86400, 99999)])
    c.execute("CREATE TABLE comments (n INTEGER PRIMARY KEY, platform TEXT, comment_id TEXT, channel TEXT, "
              "video_id TEXT, item_id TEXT, author TEXT, text TEXT, published REAL, likes INTEGER, kind TEXT, "
              "idea TEXT, draft TEXT, status TEXT, fetched_at REAL)")
    c.executemany("INSERT INTO comments (platform, channel, author, text, published, kind, draft, status) "
                  "VALUES (?,?,?,?,?,?,?,?)", [
                      ("youtube", "brain_snack", "Ana", "so unfair", NOW - 3600, "complaint", "Fair point!", "new"),
                      ("instagram", "clutch_tales", "Raj", "do Dhoni next", NOW - 60, "idea", "", "new")])
    c.commit()
    c.close()


def test_top_videos_per_platform(tmp_path):
    _db(tmp_path / "a.db")
    tops = insights.top_videos(tmp_path / "a.db", now=NOW)
    assert [p["platform"] for p in tops] == ["Instagram", "YouTube"]          # most-viewed platform first
    yt = next(p for p in tops if p["platform"] == "YouTube")["rows"]
    assert [r["views"] for r in yt] == [1300, 200] and yt[0]["link"] == "https://youtu.be/YT1"
    assert all(r["title"] != "Too old" for r in yt)
    assert insights.top_videos(tmp_path / "missing" / "x.db") == []           # unreadable: empty, never an error


def test_what_changed_in_each_channel(tmp_path):
    state = {"clutch_tales": {"active": {"signal": "shares", "start": NOW - 2.5 * 86400},
                              "kept": ["rule"], "history": [{"signal": "hook", "verdict": "keep"}]},
             "bloop_and_friends": {"days": [{"day": "2026-11-29", "why": "only 0 video(s) with 50+ views"}]}}
    listed = tmp_path / "exp.yaml"
    listed.write_text('manual:\n  - {id: hs, channel: itihaas_ke_raaz, what: "human story on", '
                      'since: "2026-11-30 14:30"}\n', encoding="utf-8")
    rows = {r["channel"]: r for r in insights.channel_changes(state, listed, now=NOW)}
    clutch = rows["Clutch Tales"]
    assert "testing a fix for shares" in clutch["now"] and "day 3" in clutch["now"] and clutch["kept"] == 1
    assert clutch["last"] == "hook: keep" and rows["Bloop & Friends"]["now"].startswith("no change: only 0")
    assert rows["Itihaas Ke Raaz"]["manual"] == ["human story on (since 30 Nov; measured 07 Dec)"]


def test_comments_newest_first(tmp_path):
    _db(tmp_path / "a.db")
    got = insights.recent_comments(tmp_path / "a.db")
    assert [c["author"] for c in got] == ["Raj", "Ana"] and got[1]["draft"] == "Fair point!"
    assert got[0]["platform"] == "Instagram" and got[0]["channel"] == "Clutch Tales"


def test_who_does_what(monkeypatch):
    from engine import platforms
    monkeypatch.setattr(platforms, "registry", lambda: {"youtube": {"post": "auto"}, "x": {"post": "winners"},
                                                        "dailymotion": {"post": "later"}})
    rows = {r["task"]: r for r in insights.who_does_what()}
    assert rows["Posting"]["how"] == "YouTube" and rows["Posting our best videos"]["who"] == "You"
    assert "Dailymotion" in rows["Parked platforms"]["how"] and rows["Terms, payments, KYC"]["who"] == "You"
    assert rows["Approving finished videos"]["who"] in ("System", "You")
    monkeypatch.setattr("engine.config.settings", lambda: {"campaigns": {"auto_join": True}})
    assert {r["task"]: r for r in insights.who_does_what()}["Joining a campaign"]["who"] == "System"
    monkeypatch.setattr("engine.config.settings", lambda: {"campaigns": {"auto_join": False}})
    assert {r["task"]: r for r in insights.who_does_what()}["Joining a campaign"]["who"] == "You, then System"


def test_the_screens_render(tmp_path, monkeypatch):
    _db(tmp_path / "a.db")
    monkeypatch.setattr(insights, "DB", tmp_path / "a.db")
    monkeypatch.setattr(console, "_dash", lambda: "")
    monkeypatch.setattr(console, "_weekly_views", lambda weeks=4: ([], []))
    c = TestClient(console.app, raise_server_exceptions=False)
    g = c.get("/growth")
    assert g.status_code == 200 and "What changed in each channel" in g.text and "Top videos per platform" in g.text
    cm = c.get("/comments")
    assert cm.status_code == 200 and "so unfair" in cm.text and 'aria-current="page"' in cm.text
    s = c.get("/settings")
    assert s.status_code == 200 and "Who does what" in s.text


def test_untitled_metrics_take_the_posted_title(tmp_path, monkeypatch):
    import json
    from engine import publish
    db = tmp_path / "b.db"
    c = sqlite3.connect(str(db))
    c.execute("CREATE TABLE video_metrics (item_id TEXT, channel TEXT, platform TEXT, video_id TEXT, topic TEXT, "
              "posted_at REAL, views REAL)")
    c.execute("INSERT INTO video_metrics VALUES ('i1', 'brain_snack', 'youtube', 'Y1', '', ?, 50)", (NOW - 100,))
    c.commit()
    c.close()
    log = tmp_path / "publish_log.jsonl"
    log.write_text(json.dumps({"platform": "youtube", "item_id": "i1", "what": "upload reel.mp4", "done": True,
                               "details": {"title": "One ball doubles every bounce"}}) + "\n", encoding="utf-8")
    monkeypatch.setattr(publish, "LOG", log)
    rows = insights.top_videos(db, now=NOW)[0]["rows"]
    assert rows[0]["title"] == "One ball doubles every bounce"
