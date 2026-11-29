"""29 Nov: Dailymotion uploads are measured (public API, no login) like YouTube and Instagram, and the platform is
parked ('later') after 41 uploads earned 2 views in a week."""
import json

from engine import stats_fetch as sf


class Resp:
    def __init__(self, status, body):
        self.status_code, self._b = status, body

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class Session:
    def __init__(self, resp):
        self.resp, self.urls = resp, []

    def get(self, url, **k):
        self.urls.append(url)
        return self.resp


def test_dailymotion_uploads_are_measured(monkeypatch, tmp_path):
    log = tmp_path / "publish_log.jsonl"
    log.write_text(json.dumps({"at": 1795000000, "platform": "dailymotion", "channel": "brain_snack",
                               "item_id": "1125_0500_brain_snack_short", "what": "upload reel.mp4", "done": True,
                               "result": {"video_id": "xc0w4ye"}, "details": {}}) + "\n", encoding="utf-8")
    monkeypatch.setattr(sf, "LOG", log)
    vids = sf.posted_videos()
    assert vids and vids[0]["platform"] == "dailymotion" and vids[0]["id"] == "xc0w4ye"
    s = Session(Resp(200, {"views_total": 12, "likes_total": 1, "status": "published"}))
    assert sf._dailymotion(vids[0], s) == {"views": 12, "likes": 1}
    assert s.urls[0].endswith("/video/xc0w4ye")
    assert sf._dailymotion(vids[0], Session(Resp(404, {}))) is None


def test_dailymotion_is_parked():
    from engine import platforms
    assert platforms.mode({"id": "brain_snack", "type": "brainrot"}, "dailymotion") == "later"
