"""29 Nov heal: the preflight raised a HIGH item for Stream Clips' broken Instagram login although its campaign brief
never lets it post to Instagram. A channel/platform whose recent tries were all refused by the rules is not tested."""
from engine import preflight

BLOCK = {"channel": "stream_clips", "platform": "instagram", "done": False, "what": "BLOCKED by the content gate",
         "details": {"problems": ["not allowed on instagram (channel, kids or campaign rules)"]}}


def test_all_rule_blocked_means_no_login_test():
    assert preflight.rule_blocked("stream_clips", "instagram", rows=[BLOCK, BLOCK, BLOCK])


def test_one_success_or_another_reason_keeps_the_test():
    ok = dict(BLOCK, done=True, what="publish Reel", details={})
    assert not preflight.rule_blocked("stream_clips", "instagram", rows=[BLOCK, ok, BLOCK])
    quality = dict(BLOCK, details={"problems": ["quality: score 80/100"]})
    assert not preflight.rule_blocked("stream_clips", "instagram", rows=[BLOCK, quality])
    assert not preflight.rule_blocked("stream_clips", "instagram", rows=[BLOCK])        # too little history
    assert not preflight.rule_blocked("brain_snack", "instagram", rows=[BLOCK, BLOCK])  # another channel


def test_a_rule_blocked_pair_closes_its_old_alarm(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from engine import autopilot, heal, platforms
    now = datetime(2026, 11, 29, 6, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    it = {"id": "1129_0700_stream_clips_short", "channel": "stream_clips", "status": "approved",
          "publish_at": "2026-11-29T07:00:00+05:30"}
    monkeypatch.setattr(autopilot, "items", lambda back, ahead: [("s", it)])
    monkeypatch.setattr(autopilot, "_now", lambda: now)
    monkeypatch.setattr(platforms, "by_mode", lambda ch, mode: ["youtube", "instagram"])
    monkeypatch.setattr(preflight, "rule_blocked", lambda ch, p, rows=None, last=6: p == "instagram")
    closed = []
    monkeypatch.setattr(heal, "resolve", lambda prefix: closed.append(prefix))
    targets = preflight.due_targets(now)
    assert "instagram" not in targets and targets["youtube"] == {"stream_clips"}
    assert closed == ["preflight:Instagram stream_clips:"]
