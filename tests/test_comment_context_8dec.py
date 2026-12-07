"""8 Dec: comment replies see the video's own title and description, so "What's the song" is answered from it
(Brain Snack descriptions name the public-domain melody) instead of a promise nobody keeps."""
import time

import pytest

from engine import comments


class R:
    def __init__(self, data=None, code=200):
        self.data, self.status_code = data if data is not None else {}, code

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


@pytest.fixture
def cdb(tmp_path):
    return comments.connect(tmp_path / "c.db")


@pytest.fixture
def yt(monkeypatch):
    import engine.publish as pub
    monkeypatch.setattr(pub, "yt_access_token", lambda cid, s=None: "tok")
    monkeypatch.setattr(pub, "quota_ok", lambda u, bucket="general": True)
    monkeypatch.setattr(pub, "add_quota", lambda u, bucket="general": None)


DESC = ("Shiny sphere races neon rings\nSimulated and rendered from scratch with our own physics engine. Every note "
        "is played by a collision (melody: Beethoven, Für Elise (1810), public domain). https://x.y/z")


def test_fetch_about_reads_title_and_description_without_links(yt):
    class S:
        def get(self, url, params=None, **k):
            assert url.endswith("/videos") and params == {"part": "snippet", "id": "v9"}
            return R({"items": [{"snippet": {"title": "Shiny sphere", "description": DESC}}]})
    about = comments.fetch_about("youtube", "brain_snack", "v9", session=S())
    assert about.startswith("Shiny sphere ") and "Für Elise" in about and "http" not in about and "\n" not in about
    assert len(about) <= comments.ABOUT_CHARS


def test_daily_stores_the_video_text_once_and_the_prompt_carries_it(cdb, yt):
    calls = []

    class S:
        def get(self, url, params=None, **k):
            calls.append(url.rsplit("/", 1)[-1])
            if url.endswith("/commentThreads"):
                return R({"items": [{"snippet": {"topLevelComment": {"id": "c1", "snippet": {
                    "textDisplay": "What's the song", "authorDisplayName": "A", "likeCount": 0,
                    "publishedAt": "2026-12-06T10:00:00Z"}}}}]})
            return R({"items": [{"snippet": {"title": "Shiny sphere", "description": DESC}}]})

    seen = []

    class Brain:
        def ask_json(self, task, prompt, **k):
            seen.append(prompt)
            return {"comments": [{"n": 1, "kind": "question", "reply": "It's Für Elise by Beethoven!"}]}, None

    v = [{"platform": "youtube", "channel": "brain_snack", "id": "v9", "item": "1206_1700_brain_snack_short"}]
    out = comments.daily(brain=Brain(), log=lambda *a: None, session=S(), conn=cdb, send=lambda *a, **k: None, videos=v)
    assert out["new"] == 1 and calls == ["commentThreads", "videos"]
    assert "V1: Shiny sphere" in seen[0] and "Für Elise" in seen[0] and "1. (on V1) What's the song" in seen[0]
    assert "never promise to check" in seen[0]
    assert cdb.execute("SELECT draft FROM comments").fetchone()[0] == "It's Für Elise by Beethoven!"
    calls.clear()
    comments.daily(brain=Brain(), log=lambda *a: None, session=S(), conn=cdb, send=lambda *a, **k: None, videos=v)
    assert calls == ["commentThreads"]                    # nothing new: no second description fetch


def test_no_video_text_still_drafts_and_prompt_has_no_empty_block(cdb):
    comments.store(cdb, [{"platform": "youtube", "comment_id": "c1", "author": "A", "text": "cool",
                          "likes": 0, "published": time.time()}], "brain_snack", "v1")
    seen = []

    class Brain:
        def ask_json(self, task, prompt, **k):
            seen.append(prompt)
            return {"comments": [{"n": 1, "kind": "praise", "reply": "Thanks!"}]}, None
    comments.classify(cdb, brain=Brain())
    assert "Videos (title" not in seen[0] and "1. cool" in seen[0]


def test_failed_description_fetch_does_not_stop_the_run(cdb, yt):
    class S:
        def get(self, url, params=None, **k):
            if url.endswith("/commentThreads"):
                return R({"items": [{"snippet": {"topLevelComment": {"id": "c1", "snippet": {
                    "textDisplay": "nice?", "authorDisplayName": "A", "likeCount": 0,
                    "publishedAt": "2026-12-06T10:00:00Z"}}}}]})
            raise ConnectionError("down")
    logs = []
    v = [{"platform": "youtube", "channel": "brain_snack", "id": "v9"}]
    out = comments.daily(brain=None, log=logs.append, session=S(), conn=cdb, send=lambda *a, **k: None, videos=v)
    assert out["new"] == 1 and out["labelled"] == 1 and any("video text unavailable" in m for m in logs)
