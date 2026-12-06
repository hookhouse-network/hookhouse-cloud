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


def _visual(used, channel, i=1, size=(1080, 1920)):
    return story.find_beat_visual(dict(BEAT), 3.0, [], Path("."), i, "en", "calm", used, size, log=lambda *a: None,
                                  era="wildlife", channel={"id": channel})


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
