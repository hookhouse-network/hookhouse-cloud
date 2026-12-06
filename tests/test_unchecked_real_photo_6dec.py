"""6 Dec: 23 eyes checks got no answer (503 on all three models) and their pictures went in unchecked, ~10 of them
library photos, while only ~5 % of the library photos checked that day fitted the moment. A real photo is never used
unchecked (next source); a drawing of the planned shot keeps the old rule; with no checker at all nothing changes."""
from pathlib import Path

from engine import story, storyboard

BEAT = {"visual": "photo", "_prompt": "a black bear beside a parked car", "see": "a black bear beside a parked car",
        "query": "black bear car", "narration": "This week a black bear learned to open car doors."}
SKIPPED = {"score": -1, "text": False, "wrong": "", "ok": True, "skipped": True}


def _setup(monkeypatch, verdict):
    calls = []
    monkeypatch.setattr(storyboard, "scene", lambda beat, era, size, log, i, tries=3, **kw: calls.append("scene") or
                        {"kind": "image", "path": f"ai{i}.png", "source": "ai_scene_cloudflare"})
    monkeypatch.setattr(storyboard, "reuse", lambda *a, **k: None)
    monkeypatch.setattr(story, "_photo_candidates", lambda q: [])
    monkeypatch.setattr(story, "_pick_photo", lambda cands, text, used, bar, must=None:
                        {"kind": "image", "path": "p.jpg", "source": "pixabay"} if "p.jpg" not in used else None)
    monkeypatch.setattr(storyboard, "photo_verdict", lambda got, beat, era, real=False: calls.append(real) or verdict)
    monkeypatch.setattr(story.footage, "search", lambda q, o: [])
    return calls


def _visual(logs):
    return story.find_beat_visual(dict(BEAT), 3.0, [], Path("."), 2, "en", "calm", set(), (1080, 1920),
                                  log=logs.append, era="wildlife", channel={"id": "wild_instinct"})


def test_a_library_photo_the_checker_could_not_see_is_not_used(monkeypatch):
    calls, logs = _setup(monkeypatch, SKIPPED), []
    got = _visual(logs)
    assert got["source"] == "ai_scene_cloudflare"                  # drawn instead (unchecked drawings stay allowed)
    assert calls[:2] == [True, "scene"] and any("never used unchecked" in m for m in logs)


def test_without_a_checker_at_all_the_photo_is_used_as_before(monkeypatch):
    calls = _setup(monkeypatch, dict(storyboard.UNCHECKED))         # no key / no intended shot: not a skipped check
    assert _visual([])["source"] == "pixabay" and "scene" not in calls


def test_a_checked_fitting_photo_is_used(monkeypatch):
    calls = _setup(monkeypatch, {"score": 8, "text": False, "wrong": "", "ok": True})
    assert _visual([])["source"] == "pixabay" and calls == [True]


def test_the_checker_marks_a_skipped_answer(monkeypatch, tmp_path):
    from PIL import Image
    p = tmp_path / "x.jpg"
    Image.new("RGB", (32, 32), "white").save(p)
    monkeypatch.setenv("GEMINI_API_KEY", "test")

    class Busy:
        status_code, text = 503, "high demand"
    monkeypatch.setattr(storyboard, "_eyes_ask", lambda model, key, image, q: Busy())
    v = storyboard.eyes(p, "n", "s", "e", real=True)
    assert v["skipped"] and v["ok"] and v["score"] == -1
    monkeypatch.delenv("GEMINI_API_KEY")
    assert "skipped" not in storyboard.eyes(p, "n", "s", "e", real=True)
