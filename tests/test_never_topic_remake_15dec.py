"""15 Dec: an approved video blocked on its own words ("text touches a never-topic") was retried every tick forever.
It is now remade with the note (bounded by auto_redo_max, then set aside); a flagged topic is never remade."""
from engine import content_gate


def test_words_in_the_text_are_fixed_by_a_remake_but_a_flagged_topic_is_not():
    assert content_gate.fixable_by_remake(["text touches a never-topic: gambling"])
    assert not content_gate.fixable_by_remake(["touches a never-topic: gambling"])
    assert not content_gate.fixable_by_remake(["text touches a never-topic: gambling", "touches a never-topic: x"])


def test_an_approved_video_blocked_on_its_words_goes_to_redo(monkeypatch):
    from engine import autopilot
    seen = {}
    monkeypatch.setattr(autopilot, "update_item", lambda start, i, **f: seen.update(f) or f)
    monkeypatch.setattr(autopilot, "_channel", lambda c: {"id": c})
    monkeypatch.setattr(content_gate, "rules_for", lambda ch: {"auto_redo_max": 2})
    it = {"id": "1214_0500_ending_decoded_short", "channel": "ending_decoded", "status": "approved"}
    assert autopilot._redo_if_blocked("2026-12-14", it, "🛑 blocked: text touches a never-topic: gambling")
    assert seen["status"] == "redo" and "gambling" in seen["gate_note"] and seen["gate_redos"] == 1
