"""5 Dec: on a sports channel a drawn face was found only after the eyes check and its redraws had picked the shot; then
one more faceless draw followed and, when that showed a face too, the beat became a word card (Clutch Tales 02:37: three
PC draws, 464 s, a word card). A drawing that shows a face is now dropped at once and the next one is framed faceless."""
from pathlib import Path

import pytest

from engine import story, storyboard

OK = {"score": 8, "text": False, "wrong": "", "ok": True}
BEAT = {"_prompt": "basketball player dunking in a packed arena", "narration": "He dunked.", "see": "a dunk"}


@pytest.fixture
def drawing(monkeypatch):
    calls = {"prompts": [], "eyes": 0}
    paths = iter(Path(f"draw{k}.jpg") for k in range(10))

    def draw(prompt, seed, size, variant=0):
        calls["prompts"].append(prompt)
        return next(paths), calls.get("src", "cloudflare")

    def eyes(path, narration, see, era="", real=False):
        calls["eyes"] += 1
        return dict(OK)
    monkeypatch.setattr(storyboard, "draw", draw)
    monkeypatch.setattr(storyboard, "eyes", eyes)
    return calls


def test_a_face_is_dropped_before_the_eyes_check_and_the_next_draw_is_faceless(drawing, monkeypatch):
    monkeypatch.setattr(story, "_big_face", lambda p: Path(p).name == "draw0.jpg")
    got = storyboard.scene(BEAT, "", (1080, 1920), log=lambda m: None, faceless=story.NO_FACE_SUFFIX)
    assert got["path"] == Path("draw1.jpg") and got["source"] == "ai_scene_cloudflare"
    assert drawing["eyes"] == 1                                    # the face picture never cost an eyes check
    assert not drawing["prompts"][0].endswith(story.NO_FACE_SUFFIX)
    assert story.NO_FACE_SUFFIX in drawing["prompts"][1]


def test_when_every_drawing_shows_a_face_no_picture_is_kept(drawing, monkeypatch):
    drawing["src"] = "local_sd"
    monkeypatch.setattr(story, "_big_face", lambda p: True)
    said = []
    got = storyboard.scene(BEAT, "", (1080, 1920), log=said.append, faceless=story.NO_FACE_SUFFIX)
    assert got is None and len(drawing["prompts"]) == storyboard.LOCAL_TRIES     # the PC's slow draws stay capped
    assert drawing["eyes"] == 0 and any("every drawing showed a face" in s for s in said)


def test_other_channels_never_run_the_face_check(drawing, monkeypatch):
    monkeypatch.setattr(story, "_big_face", lambda p: pytest.fail("no face check outside the sports channels"))
    got = storyboard.scene(BEAT, "", (1080, 1920), log=lambda m: None)
    assert got["path"] == Path("draw0.jpg")


def test_only_the_sports_channels_draw_faceless():
    assert story._faceless({"id": "clutch_tales"}) == story.NO_FACE_SUFFIX
    assert story._faceless({"id": "cricket_ke_kisse"}) == story.NO_FACE_SUFFIX
    assert story._faceless({"id": "itihaas_ke_raaz"}) == "" and story._faceless(None) == ""
