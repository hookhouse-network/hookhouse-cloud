"""5 Dec: on the library-first channels a Short draws only its opening; every later scene tries the free photo
libraries first and is drawn only when no photo fits (never more word cards). Other channels keep their budget."""
from pathlib import Path

from engine import story, storyboard

BEAT = {"visual": "scene", "_prompt": "a mountain lion crossing a road at night", "see": "mountain lion on a road",
        "query": "mountain lion road", "narration": "P-22 crossed two freeways to reach Griffith Park."}


def _setup(monkeypatch, drawn, photo=None):
    calls = []
    monkeypatch.setattr(storyboard, "scene", lambda beat, era, size, log, i, tries=3, **kw: calls.append("scene") or
                        {"kind": "image", "path": f"ai{i}.png", "source": "ai_scene_flux"})
    monkeypatch.setattr(storyboard, "reuse", lambda *a, **k: None)
    monkeypatch.setattr(story, "_photo_candidates", lambda q: calls.append("library") or [])
    monkeypatch.setattr(story, "_pick_photo", lambda cands, text, used, bar, must=None: photo)
    monkeypatch.setattr(storyboard, "photo_verdict", lambda got, beat, era, real=False: {"ok": True, "score": 8})
    monkeypatch.setattr(story.footage, "search", lambda q, o: [])
    return calls, {f"{story.AI_MARK}{k}" for k in range(drawn)}


def _visual(used, channel, i=1, size=(1080, 1920), style=None):
    return story.find_beat_visual(dict(BEAT), 3.0, [], Path("."), i, "en", "calm", used, size, log=lambda *a: None,
                                  era="wildlife", channel={"id": channel, "style": style or {}})


def test_after_the_opening_a_fitting_library_photo_is_used_instead_of_a_drawing(monkeypatch):
    calls, used = _setup(monkeypatch, drawn=1, photo={"kind": "image", "path": "p.jpg", "source": "pixabay"})
    got = _visual(used, "wild_instinct")
    assert got["source"] == "pixabay" and "scene" not in calls


def test_no_fitting_photo_still_draws_never_a_word_card(monkeypatch):
    calls, used = _setup(monkeypatch, drawn=1)
    got = _visual(used, "wild_instinct")
    assert calls.index("library") < calls.index("scene") and got["source"] == "ai_scene_flux"


def test_the_opening_is_still_drawn_and_other_channels_keep_their_budget(monkeypatch):
    calls, used = _setup(monkeypatch, drawn=0, photo={"kind": "image", "path": "p.jpg", "source": "pixabay"})
    assert _visual(used, "wild_instinct", i=0)["source"] == "ai_scene_flux" and calls[0] == "scene"
    calls2, used2 = _setup(monkeypatch, drawn=1, photo={"kind": "image", "path": "p.jpg", "source": "pixabay"})
    assert _visual(used2, "clutch_tales")["source"] == "ai_scene_flux" and calls2 == ["scene"]


def test_a_channel_can_draw_every_scene_and_do_without_library_clips(monkeypatch):
    photo = {"kind": "image", "path": "p.jpg", "source": "pixabay"}
    calls, used = _setup(monkeypatch, drawn=8, photo=photo)
    assert _visual(used, "clutch_tales")["source"] == "pixabay"
    assert _visual(used, "deep_blue_files", style={"only_subject": True})["source"] == "ai_scene_flux"
    assert storyboard.clips_on({"id": "deep_blue_files"})
    assert not storyboard.clips_on({"id": "deep_blue_files", "style": {"only_subject": True}})


def test_cosmos_draws_less_and_its_mission_words_reach_nasa():
    """5 Dec evening: Cosmos Unboxed is library-first too; "Europa Clipper probe" never reached NASA's library."""
    from engine.config import settings
    assert "cosmos_unboxed" in (settings().get("library_first_channels") or [])
    for q in ("Europa Clipper probe", "Gemini 7 spacecraft", "Perseverance rover tracks", "ISS spacewalk"):
        assert story.SPACE_WORDS.search(q), q
    assert not story.SPACE_WORDS.search("star striker scores a stunning goal")


def test_the_setting_names_the_channels():
    from engine.config import settings
    chans = settings().get("library_first_channels") or []
    assert "wild_instinct" in chans and "money_cheat_codes" not in chans      # Money: topic verdict first (7 Dec)
    assert story._library_first({"id": "wild_instinct"}) and not story._library_first({"id": "itihaas_ke_raaz"})


def _library(monkeypatch, tmp_path, scores):
    from PIL import Image
    from engine.media import visuals
    calls, used = _setup(monkeypatch, drawn=1)
    shots = []
    for n in range(3):
        p = tmp_path / f"p{n}.jpg"
        Image.new("RGB", (60, 90), "gray").save(p)
        shots.append((visuals.Visual(p, "pixabay", "c", "l", {"text": "mountain lion road"}), 0.9 - n / 100))
    asked = []
    monkeypatch.setattr(story, "_rank_photos", lambda *a, **k: shots)
    monkeypatch.setattr(storyboard, "compare", lambda paths, *a: asked.append(len(paths)) or scores)
    return calls, used, shots, asked


def test_library_pictures_are_compared_in_one_look_and_the_best_one_is_checked_in_full(monkeypatch, tmp_path):
    calls, used, shots, asked = _library(monkeypatch, tmp_path, [2, 9, 7])
    full = []
    monkeypatch.setattr(storyboard, "photo_verdict", lambda got, beat, era, real=False:
                        full.append(got["path"]) or {"ok": len(full) > 1, "score": 9 if len(full) > 1 else 3})
    got = _visual(used, "wild_instinct")
    assert asked == [3] and full == [shots[1][0].path, shots[2][0].path] and got["path"] == shots[2][0].path


def test_when_none_fits_the_one_by_one_search_is_skipped_and_the_scene_is_drawn(monkeypatch, tmp_path):
    calls, used, shots, asked = _library(monkeypatch, tmp_path, [0, 1, 2])
    monkeypatch.setattr(story, "_pick_photo", lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked again")))
    assert _visual(used, "wild_instinct")["source"] == "ai_scene_flux" and asked == [3]


def test_no_answer_to_the_comparison_keeps_the_old_search(monkeypatch, tmp_path):
    calls, used, shots, asked = _library(monkeypatch, tmp_path, None)
    monkeypatch.setattr(story, "_pick_photo", lambda *a, **k: {"kind": "image", "path": "p.jpg", "source": "pixabay"})
    assert _visual(used, "wild_instinct")["path"] == "p.jpg"
