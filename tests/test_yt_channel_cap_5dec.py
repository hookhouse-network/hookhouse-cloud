"""5 Dec: YouTube limits uploads per channel over a rolling 24 h. Brain Snack was refused after 10 uploads (5 Dec 10:07)
and again after Google's Pacific-midnight reset (13:55) with the same 10 uploads in the window. The old guard waited for
that reset and logged a "failed upload" on every run meanwhile (103 heal counts at high priority, 54 in the review)."""
import json
import time
from datetime import datetime, timedelta, timezone

from engine import heal, publish
from engine.core import governor as gv

IST = timezone(timedelta(hours=5, minutes=30))
MORNING = ["06:40", "06:41", "06:45", "06:45", "07:30", "09:03", "10:04", "10:05", "10:05", "10:05"]
REFUSED = "YouTube said: " + publish.YT_REASONS["uploadLimitExceeded"]


def _t(day: int, hm: str) -> float:
    h, m = map(int, hm.split(":"))
    return datetime(2026, 12, day, h, m, tzinfo=IST).timestamp()


def _up(at: float, n: int, channel: str = "brain_snack") -> dict:
    return {"at": at, "platform": "youtube", "channel": channel, "item_id": f"i{n}", "done": True,
            "what": "upload reel.mp4 (scheduled)", "details": {"format": "short"}, "result": {"video_id": f"v{n}"}}


def _no(at: float, fmt: str = "short", channel: str = "brain_snack") -> dict:
    return {"at": at, "platform": "youtube", "channel": channel, "item_id": "late", "done": False,
            "what": "upload reel.mp4 (scheduled)", "details": {"format": fmt},
            "result": {"error": REFUSED, "reason": "uploadLimitExceeded"}}


def _write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_the_5_dec_evening_waits_until_the_first_morning_upload_ages_out(tmp_path):
    rows = [_up(_t(5, hm), n) for n, hm in enumerate(MORNING)] + [_no(_t(5, "10:07")), _no(_t(5, "13:55"))]
    rows.append(dict(_up(_t(5, "08:00"), 99), what="reschedule v1"))          # not an upload: not counted
    log = _write(tmp_path / "log.jsonl", rows)
    g = gv.Governor(log, now=_t(5, "21:20"), youtube_ok=lambda: True)
    ok, retry_at, why = g.check("youtube", "brain_snack")
    assert not ok and "10 in 24 h" in why
    assert retry_at == _t(5, "06:40") + gv.DAY_S + 60                         # 6 Dec 06:41, not Pacific midnight
    assert g.check("youtube", "deep_blue_files")[0]                           # other channels are not touched
    assert gv.Governor(log, now=_t(6, "06:42"), youtube_ok=lambda: True).check("youtube", "brain_snack")[0]


def test_right_after_a_refusal_it_waits_even_when_the_count_does_not_explain_it(tmp_path):
    log = _write(tmp_path / "log.jsonl", [_no(1000.0, channel="c")])
    ok, retry_at, why = gv.Governor(log, now=1000.0 + 3600, youtube_ok=lambda: True).check("youtube", "c")
    assert not ok and retry_at == 1000.0 + gv.YT_REFUSED_WAIT_S and "refused" in why
    assert gv.Governor(log, now=1001.0 + gv.YT_REFUSED_WAIT_S, youtube_ok=lambda: True).check("youtube", "c")[0]


def test_a_refusal_teaches_a_lower_cap_for_a_day(tmp_path):
    now = 2_000_000_000.0
    rows = [_up(now - 20 * 3600 + i * 60, i, "c") for i in range(4)] + [_no(now - 19 * 3600, channel="c")]
    g = gv.Governor(_write(tmp_path / "log.jsonl", rows), now=now, youtube_ok=lambda: True)
    assert g.youtube_cap("c") == 4 and not g.check("youtube", "c")[0]
    assert g.youtube_cap("other") == gv.YT_CHANNEL_CAP


def test_a_long_videos_refusal_and_our_own_wait_do_not_stop_the_shorts(tmp_path):
    log = _write(tmp_path / "log.jsonl", [_no(1000.0, fmt="long", channel="c")])
    g = gv.Governor(log, now=1000.0 + 60, youtube_ok=lambda: True)
    assert g.check("youtube", "c")[0]                     # a 15+ min video can be refused for "verify the channel"
    assert g.refusal("youtube", "c", REFUSED, fmt="long") is False
    assert g.refusal("youtube", "c", "waiting: YouTube's upload limit for this channel (10 in 24 h) reached") is False
    assert g.check("youtube", "c")[0]
    assert g.refusal("youtube", "c", REFUSED) is True and not g.check("youtube", "c")[0]


def test_the_uploader_waits_without_calling_youtube_or_logging_a_failure(tmp_path, monkeypatch):
    now = time.time()
    log = _write(tmp_path / "log.jsonl", [_up(now - 3600 * (i + 1), i) for i in range(gv.YT_CHANNEL_CAP)])
    monkeypatch.setattr(publish, "LOG", log)
    monkeypatch.setattr(publish, "QUOTA_FILE", tmp_path / "q.json")
    monkeypatch.setattr(publish, "yt_access_token", lambda c, s=None: "tok")
    monkeypatch.setattr(gv, "_youtube_quota_ok", lambda: True)
    calls = []

    class S:
        def post(self, *a, **k):
            calls.append(a)
            raise AssertionError("YouTube must not be asked")
    v = tmp_path / "v.mp4"
    v.write_bytes(b"x")
    before = log.read_text(encoding="utf-8")
    a = publish.youtube_upload("brain_snack", v, {"title": "T"}, "2099-01-01T05:00:00+05:30", session=S(), dry_run=False)
    assert calls == [] and a.result["wait"] and "upload limit" in a.result["error"]
    assert abs(a.result["retry_at"] - (now - 3600 * gv.YT_CHANNEL_CAP + gv.DAY_S + 60)) < 5
    assert log.read_text(encoding="utf-8") == before                        # a wait is not a "failed upload"


def test_the_limit_is_a_wait_in_the_heal_queue_not_a_code_fault(tmp_path, monkeypatch):
    monkeypatch.setattr(heal, "QUEUE", tmp_path / "q.json")
    assert heal.classify(REFUSED)[0] == "self"
    old = "this channel reached YouTube's upload limit today; it tries again tomorrow"
    sig = heal.signature("upload:youtube", old)
    (tmp_path / "q.json").write_text(json.dumps({"items": {sig: {
        "area": "upload:youtube", "kind": "code", "step": "Unexplained failure: needs a look at the code.", "first": 1.0,
        "n": 103, "channels": ["brain_snack"], "platforms": ["youtube"], "status": "open", "priority": "high"}}}))
    it = heal.report("upload:youtube", old, channel="brain_snack", platform="youtube")
    assert it["kind"] == "self" and it["priority"] == "normal" and "upload limit" in it["step"]
