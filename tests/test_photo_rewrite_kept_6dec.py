"""6 Dec: during the picture outage the PC resumed scripts kept from tries made while AI pictures could draw (Wild
Instinct 'Gorillas Living Ladder Escape', kept 17 h): their shots were planned for drawings, no library photo showed
them, 16/16 beats became word cards (~23 minutes and ~40 picture checks) and the Short waited for the reset. On
5 Dec the three Shorts written for real photos during the outage all passed."""
import pytest

from engine import story, weekly

WILD = {"id": "wild_instinct", "name": "Wild Instinct", "type": "story"}
ITEM = {"id": "1207_0630_wild_instinct_short", "channel": "wild_instinct", "kind": "short", "status": "planned",
        "topic": "Gorillas build a living ladder to escape", "angle": "the teamwork"}
DRAWN = {"title": "Gorillas Living Ladder Escape", "beats": [{"narration": "a", "see": "gorillas stacked", "_prompt": "x"}],
         "_fact_check": {"ok": True}}


def test_only_an_unmarked_short_script_meets_the_rewrite(monkeypatch):
    monkeypatch.setattr(story, "_photos_only_now", lambda ch: True)
    assert story.kept_needs_photo_rewrite(WILD, DRAWN)
    assert not story.kept_needs_photo_rewrite(WILD, dict(DRAWN, **{story.FOR_PHOTOS: True}))
    assert not story.kept_needs_photo_rewrite(WILD, DRAWN, fmt="long")
    monkeypatch.setattr(story, "_photos_only_now", lambda ch: False)
    assert not story.kept_needs_photo_rewrite(WILD, DRAWN)                  # AI pictures can draw: resumed as is


@pytest.fixture
def maker(monkeypatch):
    from engine import config
    monkeypatch.setattr(config, "channel", lambda cid: dict(WILD, id=cid))
    monkeypatch.setattr(weekly, "clip_slot", lambda ch, it: False)
    monkeypatch.setattr(weekly, "story_paused", lambda ch: None)
    monkeypatch.setattr(weekly, "_refresh_topic", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no refresh")))
    calls = []

    def make(brain, ch, topic=None, fmt="short", script=None, memory=None, log=print, on_script=None, bank=None,
             saga=None):
        calls.append({"topic": topic, "script": script})
        raise StopIteration                                                 # stop before rendering
    monkeypatch.setattr(story, "make", make)
    return calls


def _make(item, logs):
    try:
        weekly.make_item({"items": [item]}, item, brain=object(), log=logs.append)
    except StopIteration:
        pass


def test_a_drawn_kept_script_is_rewritten_for_photos_on_the_same_topic(maker, monkeypatch):
    monkeypatch.setattr(story, "_photos_only_now", lambda ch: True)
    weekly.save_checkpoint(dict(ITEM), DRAWN)
    item, logs = dict(ITEM), []
    _make(item, logs)
    assert maker[0]["script"] is None and maker[0]["topic"].startswith(ITEM["topic"])
    assert weekly.checkpoint(ITEM) is None and any("written for real photos" in m for m in logs)


def test_a_photo_script_is_resumed_in_the_outage(maker, monkeypatch):
    monkeypatch.setattr(story, "_photos_only_now", lambda ch: True)
    photos = dict(DRAWN, **{story.FOR_PHOTOS: True})
    weekly.save_checkpoint(dict(ITEM), photos)
    _make(dict(ITEM), [])
    assert maker[0]["script"] == photos


def test_a_fresh_script_written_for_photos_is_marked(monkeypatch, tmp_path):
    plan = {"ser": None, "pat": None, "extra": story.PHOTOS_ONLY_RULE, "ref": {}}
    beats = [{"narration": "A silverback gorilla watches the wall of the enclosure.", "visual": "photo",
              "see": "a silverback gorilla"}]
    monkeypatch.setattr(story, "_writing_plan", lambda *a, **k: plan)
    monkeypatch.setattr(story, "_write_fresh", lambda *a, **k: {"title": "t", "beats": beats, "search_phrase": "x"})
    monkeypatch.setattr(story, "_judge_loop", lambda brain, ch, script, *a, **k: script)
    monkeypatch.setattr(story, "check_words", lambda *a, **k: None)
    monkeypatch.setattr(story, "check_facts", lambda *a, **k: None)
    monkeypatch.setattr(story, "ROOT", tmp_path)                            # the make's output folder
    monkeypatch.setattr(story, "render", lambda *a, **k: (_ for _ in ()).throw(StopIteration))
    kept = []

    def on_script(s):
        kept.append(dict(s))
    with pytest.raises(StopIteration):
        story.make(object(), dict(WILD, content_rules={}), topic="gorillas", on_script=on_script)
    assert kept and kept[0].get(story.FOR_PHOTOS) is True
    plan["extra"] = ""
    kept.clear()
    with pytest.raises(StopIteration):
        story.make(object(), dict(WILD, content_rules={}), topic="gorillas", on_script=on_script)
    assert kept and story.FOR_PHOTOS not in kept[0]


# ---------------------------------------------------------------- the stopped item gets its photo try today
def _stopped_today(monkeypatch, tmp_path):
    import json
    import time
    from tests.test_outage_libraries_5dec import _window
    _window(monkeypatch, tmp_path)
    (tmp_path / "make_fails.json").write_text(json.dumps({"1206_0500_wild_instinct_short": {
        "n": 1, "day": time.strftime("%Y-%m-%d"), "until": time.time() - 60,
        "error": "NoPictures: 16/16 shots would be word cards (the gate allows 20%): local pictures dropped out"}}))
    return {"id": "1206_0500_wild_instinct_short", "channel": "wild_instinct", "kind": "short"}


def test_a_short_stopped_on_a_drawn_script_is_tried_again_with_a_photo_script(monkeypatch, tmp_path):
    from engine.cloud import runner
    it = _stopped_today(monkeypatch, tmp_path)
    weekly.save_checkpoint(it, DRAWN)
    due = {x["id"] for _s, x in runner._due_to_make(None, set(), outage_ok=True)}
    assert due == {"1206_0500_wild_instinct_short"}


def test_the_due_list_only_looks_at_the_kept_script(monkeypatch, tmp_path):
    """6 Dec 11:08: the PC's due list read the checkpoint every round, which counts a resume; two rounds used up the
    two resumes and deleted the kept scripts of the items stopped that day."""
    from engine.cloud import runner
    it = _stopped_today(monkeypatch, tmp_path)
    weekly.save_checkpoint(it, DRAWN)
    for _ in range(5):                                                      # every PC round reads the due list
        assert runner._due_to_make(None, set(), outage_ok=True)
    rec = weekly._read_checkpoint(it)
    assert rec and int(rec.get("resumed") or 0) == 0
    assert weekly.checkpoint(it)["resumed"] == 1                            # the make itself still counts its resume


def test_a_drawn_script_that_used_up_its_resumes_still_gets_the_photo_try(monkeypatch, tmp_path):
    """Money 1207_0630: its drawn script was at the resume cap; its next make drops it and writes for photos."""
    import json
    from engine.cloud import runner
    it = _stopped_today(monkeypatch, tmp_path)
    weekly.save_checkpoint(it, DRAWN)
    p = weekly._ck_path(it)
    rec = json.loads(p.read_text(encoding="utf-8"))
    rec["resumed"] = weekly.CHECKPOINT_RESUMES
    p.write_text(json.dumps(rec), encoding="utf-8")
    assert {x["id"] for _s, x in runner._due_to_make(None, set(), outage_ok=True)} == {it["id"]}
    assert p.exists()                                                       # looking never deletes it


def test_a_short_stopped_on_a_photo_script_waits_for_the_pictures(monkeypatch, tmp_path):
    from engine import storyboard
    from engine.cloud import runner
    it = _stopped_today(monkeypatch, tmp_path)
    weekly.save_checkpoint(it, dict(DRAWN, **{story.FOR_PHOTOS: True, storyboard.PHOTO_SHOTS: storyboard.PHOTO_PLAN_V}))
    waiting = set()
    assert runner._due_to_make(None, set(), outage_ok=True, waiting=waiting) == []
    assert "1206_0500_wild_instinct_short" in waiting


def test_a_photo_script_planned_by_the_older_photo_plan_gets_one_more_try(monkeypatch, tmp_path):
    """6 Dec 17:30: the morning's photo plans searched with the writer's words and checked the planner's shot (Money
    15/15 word cards); the new photo plan (its own search words) gave 7/15 on the same script."""
    from engine import storyboard
    from engine.cloud import runner
    it = _stopped_today(monkeypatch, tmp_path)
    weekly.save_checkpoint(it, dict(DRAWN, **{story.FOR_PHOTOS: True, storyboard.PHOTO_SHOTS: True}))
    assert {x["id"] for _s, x in runner._due_to_make(None, set(), outage_ok=True)} == {it["id"]}


def test_a_photo_script_with_drawn_shots_gets_its_shots_planned_again(monkeypatch, tmp_path):
    """6 Dec 12:04: the two photo scripts of the morning still had shots planned for drawings (0-3/10 on library
    photos); one more try plans their shots as real photos."""
    from engine.cloud import runner
    it = _stopped_today(monkeypatch, tmp_path)
    weekly.save_checkpoint(it, dict(DRAWN, **{story.FOR_PHOTOS: True}))
    assert {x["id"] for _s, x in runner._due_to_make(None, set(), outage_ok=True)} == {it["id"]}
