"""The rubric text for clips states rules only."""
from engine import potential_gate as pg


def test_clip_verdicts_follow_the_rubric_text_and_carry_no_history():
    """26 Nov: a dated note in brief_fit was read as a directive ('drop the gameplay per the 26 Nov directive') and the
    misjudged verdicts stayed cached; the rubric states rules only and the clip tag follows its texts."""
    assert "26 Nov" not in pg.CRITERIA_HELP["brief_fit"] and "drop" not in pg.CRITERIA_HELP["brief_fit"]
    assert pg.judge_tag("clips", {"id": "x"}) != ""


def test_the_daily_review_survives_a_video_without_a_title():
    """26 Nov: '21:00 daily review: NoneType object is not subscriptable' (a plan item with topic: null)."""
    from engine import daily_review
    rep = daily_review.judge([{"title": None, "kind": "short", "slot": "05:00", "views": 10, "hours": 30.0},
                              {"title": "A", "kind": "short", "slot": "06:30", "views": 0, "hours": 30.0}])
    assert isinstance(rep, dict)


def _answer(**no):
    from engine import clip_judge as cj
    return {k: {"ok": k not in no, "why": no.get(k, "seen")} for k in cj.CHECKS}


def test_a_campaign_clip_goes_out_only_when_every_check_is_yes(tmp_path, monkeypatch):
    from engine import clip_judge as cj
    from engine.core import ledger
    led = ledger.Ledger(tmp_path / "l.db")
    (tmp_path / "clip_01.srt").write_text("1\n00:00:00,200 --> 00:00:02,000\nHello there\n", encoding="utf-8")
    it = {"id": "i", "kind": "clip", "out_dir": str(tmp_path), "file": "clip_01.mp4", "made_at": 1}
    meta = {"campaign": "c", "hook": "h"}
    monkeypatch.setattr(cj, "watch", lambda *a: {"checks": _answer(), "model": "m"})
    assert cj.problems(it, meta, led) == []
    monkeypatch.setattr(cj, "watch", lambda *a: {"checks": _answer(hook_true="nobody says it"), "model": "m"})
    assert cj.problems(it, meta, led) == []
    out = cj.problems(dict(it, made_at=2), meta, led)
    assert len(out) == 1 and "hook_true" in out[0] and "nobody says it" in out[0]


def test_no_answer_or_a_frozen_caption_never_passes(tmp_path, monkeypatch):
    import pytest
    from engine import clip_judge as cj
    from engine.core import ledger
    led = ledger.Ledger(tmp_path / "l.db")
    it = {"id": "i", "kind": "clip", "out_dir": str(tmp_path), "file": "clip_01.mp4", "made_at": 1}

    def broken(*a):
        raise ValueError("resting")
    monkeypatch.setattr(cj, "watch", broken)
    assert "not judged yet" in cj.problems(it, {"campaign": "c", "hook": "h"}, led)[0]
    (tmp_path / "clip_01.srt").write_text("1\n00:00:00,340 --> 00:00:20,730\nThe man must\n", encoding="utf-8")
    assert "a caption stays on screen for 20 s" in cj.problems(it, {"campaign": "c", "hook": "h"}, led)[0]
    with pytest.raises(ValueError):
        cj.read_answer('{"checks": {"hook_true": {"ok": true}}}')
    import json
    assert cj.read_answer("thinking {x} " + json.dumps({"checks": _answer()}))["hook_true"]["ok"]


def test_captions_break_at_a_long_silence(tmp_path):
    from engine.clips import write_clip_srt
    from engine.media.captions import Word
    p = write_clip_srt([Word("One", 0, 0.4), Word("two", 0.5, 0.9), Word("three", 9.0, 9.4)], 0, 12, tmp_path / "c.srt")
    text = p.read_text(encoding="utf-8")
    assert text.count("-->") == 2 and "00:00:09,000" in text


def test_words_the_brief_forbids_are_found_without_a_model(tmp_path, monkeypatch):
    from engine import clip_judge as cj, db
    from engine.core import ledger
    brief = 'Never say the film is "based on" or "inspired by" the book.\nDo not call it a live-action film.\nTry "A 1902 story".'
    assert cj.forbidden(brief) == ["based on", "inspired by", "live action"]
    monkeypatch.setattr(db, "get_campaign", lambda *a: {"brief": brief})
    monkeypatch.setattr(cj, "watch", lambda *a: {"checks": _answer(), "model": "m"})
    it = {"id": "i", "kind": "clip", "out_dir": str(tmp_path), "file": "clip_01.mp4", "made_at": 1}
    led = ledger.Ledger(tmp_path / "l.db")
    assert "based on, live action" in cj.problems(it, {"campaign": "c", "hook": "h", "title": "The Live-Action film based on a book"}, led)[0]
    assert cj.problems(it, {"campaign": "c", "hook": "h", "title": "A 1902 story"}, led) == []


def test_the_judge_reads_the_hook_from_the_clip_record(tmp_path, monkeypatch):
    import json
    from engine import clip_judge as cj
    from engine.core import ledger
    (tmp_path / "clips.json").write_text(json.dumps([{"file": "clip_01.mp4", "hook": "A true fact", "title": "old"}]), encoding="utf-8")
    it = {"id": "i", "kind": "clip", "out_dir": str(tmp_path), "file": "clip_01.mp4", "made_at": 1}
    got = {}
    monkeypatch.setattr(cj, "watch", lambda video, meta, brief, speech: got.update(meta) or {"checks": _answer(), "model": "m"})
    led = ledger.Ledger(tmp_path / "l.db")
    assert cj.problems(it, {"campaign": "c", "title": "posted title"}, led) == []
    assert got["hook"] == "A true fact" and got["title"] == "posted title"
    (tmp_path / "clips.json").write_text(json.dumps([{"file": "clip_01.mp4"}]), encoding="utf-8")
    assert "not judged yet" in cj.problems(dict(it, made_at=2), {"campaign": "c"}, led)[0]


def test_a_new_hook_is_judged_again():
    from engine import clip_judge as cj
    assert cj.tag({"hook": "a", "title": "t"}) != cj.tag({"hook": "b", "title": "t"})


def test_a_number_nobody_said_is_found():
    from engine import clip_judge as cj
    assert cj.unsupported_numbers("Coach RAC brings 90 mph heat", "Create hype edits. 9:16") == ["90"]
    assert cj.unsupported_numbers("He made $1,500 at 15", "it paid 1500 dollars when I was 15") == []


def test_our_own_campaign_video_is_watched_as_a_cartoon():
    from engine import clip_judge as cj
    own, cut = cj.checks_for({"own_work": True}), cj.checks_for({})
    assert set(own) == set(cut) == set(cj.CHECKS) and "Ad" in own["clean_picture"] and cut is cj.CHECKS
    assert cj.tag({"own_work": True, "hook": "h", "title": "t"}) != cj.tag({"hook": "h", "title": "t"})


def test_every_campaign_video_goes_to_the_judge_that_watches(monkeypatch):
    from engine import clip_judge as cj, potential_gate as pg
    monkeypatch.setattr(pg, "deterministic", lambda *a: [])
    monkeypatch.setattr(cj, "problems", lambda it, meta, led: ["potential: the clip judge said no to hook_true"])
    got = pg.problems({"id": "w", "kind": "short"}, {"id": "money_cheat_codes", "type": "story"},
                      {"campaign": "c", "own_work": True}, led=object())
    assert got == ["potential: the clip judge said no to hook_true"]
