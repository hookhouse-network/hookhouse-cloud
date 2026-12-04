"""4 Dec: 'Flight 19's Green Flash: the Navy's forgotten note' (an invented premise from the topic picker) was written
three times in one try, every draft held by the fact-check, and the slot came back an hour later to write the same
premise again. A Short whose last try failed its facts now takes another topic."""
from engine import weekly
from engine.cloud import runner

CH = {"id": "unsolved_after_dark", "name": "Creepy Case Club", "type": "story"}


def _item(**kw):
    return {"id": "1205_0100_unsolved_after_dark_short", "channel": "unsolved_after_dark", "kind": "short",
            "status": "planned", "topic": "Flight 19's Green Flash", **kw}


def test_a_failed_topic_is_swapped_and_its_kept_script_dropped(monkeypatch):
    calls, cleared = [], []

    def refresh(plan, item, ch, brain, memory=None, log=print, offer_planned=True):
        calls.append(offer_planned)
        item["topic"] = "The Mary Celeste's untouched cargo"
    monkeypatch.setattr(weekly, "_refresh_topic", refresh)
    monkeypatch.setattr(weekly, "clear_checkpoint", lambda item: cleared.append(item["id"]))
    for it in (_item(facts_failed=True), _item(error="FactsWrong: the facts still fail after the fixes (...)")):
        assert weekly.swap_failed_topic({"items": [it]}, it, CH, brain=object(), log=lambda *a: None)
        assert it["topic"] == "The Mary Celeste's untouched cargo" and it["refreshed"] and "facts_failed" not in it
    assert calls == [False, False] and len(cleared) == 2          # the planned topic is never offered again


def test_saga_parts_longs_remakes_and_other_failures_keep_their_topic(monkeypatch):
    monkeypatch.setattr(weekly, "_refresh_topic", lambda *a, **k: (_ for _ in ()).throw(AssertionError("swapped")))
    monkeypatch.setattr(weekly, "clear_checkpoint", lambda item: None)
    keep = [_item(facts_failed=True, saga={"id": "lachit", "part": 1}), _item(facts_failed=True, kind="long"),
            _item(facts_failed=True, status="redo"), _item(error="NoPictures: 6/15 shots would be word cards"),
            _item()]
    for it in keep:
        assert not weekly.swap_failed_topic({"items": [it]}, it, CH, brain=object(), log=lambda *a: None)
        assert it["topic"] == "Flight 19's Green Flash" and "facts_failed" not in it
    it = _item(facts_failed=True)
    assert not weekly.swap_failed_topic({"items": [it]}, it, dict(CH, type="kids"), brain=object(), log=lambda *a: None)


def test_the_pc_passes_its_own_fact_failure_to_the_maker(monkeypatch):
    seen = {}
    plan = {"items": [_item()]}
    monkeypatch.setattr("engine.autopilot.default_brain", lambda: (None, None))
    monkeypatch.setattr(weekly, "load_plan", lambda start: plan)
    monkeypatch.setattr(weekly, "make_item", lambda plan, item, brain, memory=None, log=print: seen.update(item))
    monkeypatch.setattr(runner, "_pc_fails", lambda: {"1205_0100_unsolved_after_dark_short": {
        "n": 1, "error": "FactsWrong: the facts still fail after the fixes (Taylor reported ...)"}})
    runner.make_one("2026-11-30", {"id": "1205_0100_unsolved_after_dark_short"}, log=lambda *a: None)
    assert seen.get("facts_failed") is True
    seen.clear()
    plan["items"] = [_item()]
    monkeypatch.setattr(runner, "_pc_fails", lambda: {"1205_0100_unsolved_after_dark_short": {
        "n": 1, "error": "NoPictures: 6/15 shots would be word cards"}})
    runner.make_one("2026-11-30", {"id": "1205_0100_unsolved_after_dark_short"}, log=lambda *a: None)
    assert "facts_failed" not in seen
