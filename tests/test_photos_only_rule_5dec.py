"""5 Dec: Shorts made while every AI picture source was out stopped one word card over the limit, mostly on text-only
lines and dropped charts. While AI pictures are out, a photo-library channel's Short is written for real photos."""
from engine import patterns, series, storyboard, story


def _plan(monkeypatch, channel_id, blocked):
    monkeypatch.setattr(storyboard, "images_blocked", lambda: blocked)
    monkeypatch.setattr(series, "pick", lambda cid: None)
    monkeypatch.setattr(series, "rule", lambda ser: "")
    monkeypatch.setattr(patterns, "pick", lambda cid: None)
    monkeypatch.setattr(patterns, "rule", lambda pat: "")
    said = []
    plan = story._writing_plan({"id": channel_id, "content_rules": {}}, "P-22 crosses the freeway", "short",
                               log=said.append)
    return plan, said


def test_a_library_channel_writes_for_photos_while_ai_pictures_are_out(monkeypatch):
    plan, said = _plan(monkeypatch, "wild_instinct", blocked=True)
    assert story.PHOTOS_ONLY_RULE in plan["extra"] and "no charts" in plan["extra"]
    assert any("written for real photos" in s for s in said)


def test_with_pictures_or_on_other_channels_nothing_changes(monkeypatch):
    plan, _ = _plan(monkeypatch, "wild_instinct", blocked=False)
    assert story.PHOTOS_ONLY_RULE not in plan["extra"]
    plan2, _ = _plan(monkeypatch, "itihaas_ke_raaz", blocked=True)      # drawn channels never get the rule
    assert story.PHOTOS_ONLY_RULE not in plan2["extra"]


def test_long_videos_never_get_it(monkeypatch):
    monkeypatch.setattr(storyboard, "images_blocked", lambda: True)
    monkeypatch.setattr(series, "pick", lambda cid: None)
    monkeypatch.setattr(series, "rule", lambda ser: "")
    monkeypatch.setattr(patterns, "pick", lambda cid: None)
    monkeypatch.setattr(patterns, "rule", lambda pat: "")
    plan = story._writing_plan({"id": "wild_instinct", "content_rules": {}}, "x", "long", log=lambda m: None)
    assert story.PHOTOS_ONLY_RULE not in plan["extra"]
