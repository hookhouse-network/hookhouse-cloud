"""29 Nov (plan 5.10 layer 1): after AI_BUDGET drawn scenes in a Short, a scene beat tries the real libraries first and
draws only when none fits (never more word cards than before); mythology and long videos keep drawing first."""
from pathlib import Path

from engine import story, storyboard


def _setup(monkeypatch, drawn, photo=None):
    calls = []
    monkeypatch.setattr(storyboard, "scene", lambda beat, era, size, log, i, tries=3, **kw: calls.append("scene") or
                        {"kind": "image", "path": f"ai{i}.png", "source": "ai_scene_flux"})
    monkeypatch.setattr(storyboard, "reuse", lambda *a, **k: None)
    monkeypatch.setattr(story, "_photo_candidates", lambda q: calls.append("library") or [])
    monkeypatch.setattr(story, "_pick_photo", lambda cands, text, used, bar, must=None: photo)
    monkeypatch.setattr(storyboard, "photo_verdict", lambda got, beat, era, real=False: {"ok": True, "score": 8})
    monkeypatch.setattr(story.footage, "search", lambda q, o: [])
    used = {f"{story.AI_MARK}{k}" for k in range(drawn)}
    return calls, used


BEAT = {"visual": "scene", "_prompt": "a diver near a wreck", "see": "diver", "query": "diver wreck",
        "narration": "A diver finds the wreck."}


def _visual(used, era="ocean", size=(1080, 1920), i=7):
    return story.find_beat_visual(dict(BEAT), 3.0, [], Path("."), i, "en", "calm", used, size, log=lambda *a: None,
                                  era=era)


def test_under_the_budget_the_scene_is_drawn_first(monkeypatch):
    calls, used = _setup(monkeypatch, drawn=2)
    got = _visual(used)
    assert calls == ["scene"] and got["source"] == "ai_scene_flux" and f"{story.AI_MARK}7" in used


def test_past_the_budget_libraries_first_then_the_draw(monkeypatch):
    calls, used = _setup(monkeypatch, drawn=story.AI_BUDGET)
    got = _visual(used)
    assert calls.index("library") < calls.index("scene")          # libraries tried before drawing
    assert got["source"] == "ai_scene_flux"                       # none fit: still drawn, never a word card


def test_past_the_budget_a_fitting_library_photo_saves_a_picture(monkeypatch):
    calls, used = _setup(monkeypatch, drawn=story.AI_BUDGET,
                         photo={"kind": "image", "path": "p.jpg", "source": "pixabay"})
    got = _visual(used)
    assert got["source"] == "pixabay" and "scene" not in calls


def test_mythology_keeps_drawing_and_long_videos_get_a_bigger_budget(monkeypatch):
    calls, used = _setup(monkeypatch, drawn=story.AI_BUDGET)
    assert _visual(used, era="ancient")["source"] == "ai_scene_flux" and calls[0] == "scene"
    calls2, used2 = _setup(monkeypatch, drawn=story.AI_BUDGET)              # a long video: still under its budget
    assert _visual(used2, size=(1920, 1080))["source"] == "ai_scene_flux" and calls2[0] == "scene"
    calls3, used3 = _setup(monkeypatch, drawn=story.AI_BUDGET_LONG)         # 29 Nov: past it, libraries first
    _visual(used3, size=(1920, 1080))
    assert calls3.index("library") < calls3.index("scene")


def test_long_mythology_has_a_budget_and_no_long_video_draws_past_its_cap(monkeypatch):
    # 30 Nov (P3s saga pilot): an Itihaas long part (era 'ancient') drew every one of its 140-200 shots
    calls, used = _setup(monkeypatch, drawn=story.AI_BUDGET_LONG)
    _visual(used, era="ancient", size=(1920, 1080))
    assert calls.index("library") < calls.index("scene")              # long mythology: libraries first too
    calls2, used2 = _setup(monkeypatch, drawn=story.AI_CAP_LONG)
    got = _visual(used2, era="ancient", size=(1920, 1080))
    assert "scene" not in calls2 and got["kind"] == "reuse"            # capped: an earlier picture, never a new one
    calls3, used3 = _setup(monkeypatch, drawn=story.AI_CAP_LONG,
                           photo={"kind": "image", "path": "p.jpg", "source": "wikimedia"})
    assert _visual(used3, era="ocean", size=(1920, 1080))["source"] == "wikimedia" and "scene" not in calls3
    calls4, used4 = _setup(monkeypatch, drawn=story.AI_CAP_LONG)       # Shorts have no cap (6 is their budget)
    assert _visual(used4, era="ancient")["source"] == "ai_scene_flux"


def test_past_the_cap_a_picture_of_the_last_version_is_still_used(monkeypatch):
    calls, used = _setup(monkeypatch, drawn=story.AI_CAP_LONG)
    monkeypatch.setattr(storyboard, "reuse", lambda *a, **k: {"kind": "image", "path": "old.png", "source": "bank"})
    got = story.find_beat_visual(dict(BEAT), 3.0, [], Path("."), 7, "en", "calm", used, (1920, 1080),
                                 log=lambda *a: None, era="ocean", bank=[{"see": "x", "path": "old.png"}])
    assert got["source"] == "bank" and "scene" not in calls
