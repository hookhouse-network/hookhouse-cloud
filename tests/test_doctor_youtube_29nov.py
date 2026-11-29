"""29 Nov heal: the YouTube check reported 'login works but no channel (HTTP 403)' for a live channel. A used-up daily
API quota is now a warning with its reason; any other refusal names YouTube's reason."""
from engine import doctor


class Resp:
    def __init__(self, status, body):
        self.status_code, self._b = status, body

    def json(self):
        return self._b


class Session:
    def __init__(self, resp):
        self.resp = resp

    def get(self, *a, **k):
        return self.resp


def _check(monkeypatch, tmp_path, resp):
    (tmp_path / "youtube_picture_abhi_baaki_hai.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(doctor, "SECRETS", tmp_path)
    monkeypatch.setenv("YOUTUBE_CLIENT_ID", "x")
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRET", "y")
    import engine.publish as pub
    monkeypatch.setattr(pub, "yt_access_token", lambda cid, s: "t")
    return [r for r in doctor.youtube(Session(resp)) if r["area"] == "YouTube picture_abhi_baaki_hai"][0]


def test_a_used_up_quota_is_a_warning(monkeypatch, tmp_path):
    r = _check(monkeypatch, tmp_path, Resp(403, {"error": {"errors": [{"reason": "quotaExceeded"}]}}))
    assert r["status"] == "warn" and "quota" in r["seen"]


def test_another_refusal_names_youtubes_reason(monkeypatch, tmp_path):
    r = _check(monkeypatch, tmp_path, Resp(403, {"error": {"errors": [{"reason": "forbidden"}]}}))
    assert r["status"] == "bad" and "HTTP 403, forbidden" in r["seen"]
