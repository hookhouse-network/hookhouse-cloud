"""6 Dec: YouTube's channel upload limit was filed as a HIGH code fault at 21:08 on 5 Dec, 40 minutes before its rule
was added (21:48). Only a new failure would have corrected the entry; the governor stopped those failures, so the
entry stayed HIGH, topped 'python cli.py heal' and was re-announced on Telegram every day as a code fix needed."""
import json
import time

from engine import heal

NOW = time.time()                  # open_items() sweeps with the real clock
LIMIT = "this channel reached YouTube's upload limit today; it tries again tomorrow"


def _queue(tmp_path, monkeypatch, entries):
    monkeypatch.setattr(heal, "QUEUE", tmp_path / "q.json")
    items = {}
    for sig, error, kind, priority in entries:
        items[sig] = {"area": sig.split(": ")[0], "kind": kind, "step": "Unexplained failure: needs a look at the code.",
                      "first": NOW - 7200, "last": NOW - 3600, "n": 103, "channels": ["brain_snack"],
                      "platforms": ["youtube"], "status": "open", "priority": priority, "error": error}
    (tmp_path / "q.json").write_text(json.dumps({"items": items}), encoding="utf-8")


def _items(tmp_path):
    return json.loads((tmp_path / "q.json").read_text(encoding="utf-8"))["items"]


def test_an_old_code_entry_takes_the_kind_a_later_rule_gives_and_is_never_announced(tmp_path, monkeypatch):
    _queue(tmp_path, monkeypatch, [(f"upload:youtube: {LIMIT}", LIMIT, "code", "high"),
                                   ("story: KeyError: 'beats'", "KeyError: 'beats'", "code", "high")])
    sent = []
    heal.notify_due(send=sent.append, now=NOW)
    items = _items(tmp_path)
    yt = items[f"upload:youtube: {LIMIT}"]
    assert yt["kind"] == "self" and yt["priority"] == "normal" and "upload limit" in yt["step"]
    assert items["story: KeyError: 'beats'"]["priority"] == "high"          # a real code fault stays HIGH
    assert len(sent) == 1 and "KeyError" in sent[0] and "upload limit" not in sent[0]


def test_the_heal_brief_lists_only_real_code_faults_as_high(tmp_path, monkeypatch):
    _queue(tmp_path, monkeypatch, [(f"upload:youtube: {LIMIT}", LIMIT, "code", "high"),
                                   ("upload:youtube: YouTube said: hit its daily upload limit",
                                    "YouTube said: this channel hit its daily upload limit", "code", "high"),
                                   ("story: KeyError: 'beats'", "KeyError: 'beats'", "code", "high")])
    assert [s for s, _ in heal.open_items("high")] == ["story: KeyError: 'beats'"]


def test_old_gate_holds_and_logins_are_refiled_too(tmp_path, monkeypatch):
    _queue(tmp_path, monkeypatch, [("upload:youtube: 🛑 blocked: quality", "🛑 blocked: quality: 9/11 word cards",
                                    "code", "high"),
                                   ("upload:instagram: token expired", "Error validating access token: Session has "
                                    "expired on Friday", "code", "high")])
    heal.sweep(NOW)
    items = _items(tmp_path)
    gate = items["upload:youtube: 🛑 blocked: quality"]
    login = items["upload:instagram: token expired"]
    assert gate["kind"] == "content" and gate["priority"] == "improve"
    assert login["kind"] == "owner" and login["priority"] == "normal" and "reconnect" in login["step"]


def test_a_new_report_corrects_an_entry_filed_as_code_to_an_owner_step(tmp_path, monkeypatch):
    err = "Error validating access token: Session has expired on Friday"
    _queue(tmp_path, monkeypatch, [])
    q = {"items": {heal.signature("upload:instagram", err): {
        "area": "upload:instagram", "kind": "code", "step": "x", "first": NOW, "last": NOW, "n": 5, "channels": [],
        "platforms": [], "status": "open", "priority": "high", "error": err}}}
    (tmp_path / "q.json").write_text(json.dumps(q), encoding="utf-8")
    it = heal.report("upload:instagram", err, channel="clutch_tales", platform="instagram", now=NOW + 60)
    assert it["kind"] == "owner" and it["priority"] == "normal"
