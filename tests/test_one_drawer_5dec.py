"""5 Dec: a storyboard beat past its AI budget first drew a square FLUX-schnell picture (172.8 neurons) through the
library order, and when the eyes check refused it the scene drawer drew the beat again (klein): 74 of 109 such pictures
in the PC log were refused. A storyboard beat is now drawn only by the scene drawer, as the last resort."""
from pathlib import Path

from engine import story, storyboard
from engine.media import visuals

BEAT = {"visual": "scene", "_prompt": "a gorilla climbing a fence", "see": "gorilla on a fence",
        "query": "gorilla fence", "narration": "Two gorillas built a living ladder."}


def _setup(monkeypatch):
    calls = []
    monkeypatch.setattr(storyboard, "scene", lambda beat, era, size, log, i, tries=3, **kw: calls.append("scene") or
                        {"kind": "image", "path": f"ai{i}.png", "source": "ai_scene_cloudflare"})
    monkeypatch.setattr(storyboard, "reuse", lambda *a, **k: None)
    monkeypatch.setattr(story, "_photo_candidates", lambda q: calls.append("library") or [])
    monkeypatch.setattr(story, "_pick_photo", lambda cands, text, used, bar, must=None: None)
    monkeypatch.setattr(storyboard, "photo_verdict", lambda got, beat, era, real=False: {"ok": False, "score": 3})
    monkeypatch.setattr(story.footage, "search", lambda q, o: [])
    monkeypatch.setattr(visuals, "ai_image", lambda *a, **k: calls.append("flux") or
                        visuals.Visual(Path("cf.jpg"), "ai_flux_cloudflare", "AI-generated image", "Own"))
    return calls


def _visual(beat, used, size=(1080, 1920)):
    return story.find_beat_visual(dict(beat), 3.0, [], Path("."), 7, "en", "calm", used, size, log=lambda *a: None,
                                  era="wildlife", channel={"id": "clutch_tales"})


def test_a_storyboard_beat_past_its_budget_is_drawn_once_by_the_scene_drawer(monkeypatch):
    calls = _setup(monkeypatch)
    used = {f"{story.AI_MARK}{k}" for k in range(story.AI_BUDGET)}
    got = _visual(BEAT, used)
    assert "flux" not in calls and calls.count("scene") == 1 and got["source"] == "ai_scene_cloudflare"
    assert calls.index("library") < calls.index("scene")                       # libraries first, drawing last


def test_a_storyboard_photo_beat_also_skips_the_square_flux_picture(monkeypatch):
    calls = _setup(monkeypatch)
    got = _visual(dict(BEAT, visual="photo"), set())
    assert "flux" not in calls and got["source"] == "ai_scene_cloudflare"


def test_beats_without_a_shot_plan_still_use_the_direct_picture(monkeypatch):
    calls = _setup(monkeypatch)
    plain = {k: v for k, v in BEAT.items() if k != "_prompt"}
    got = _visual(dict(plain, visual="ai"), set())
    assert calls[0] == "flux" and got["source"] == "ai_flux_cloudflare"
