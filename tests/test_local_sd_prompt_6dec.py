"""6 Dec: SD1.5 reads its prompt through CLIP, which has no "no": the storyboard's "no text, no letters, no words, no
captions, no signs, no logos, no watermark" asked the PC's model for writing seven more times (cfg 1.0, so there is no
negative prompt either). The PC's prompt leaves out the items that only say what not to draw."""
import re

from engine import ip_guard, storyboard
from engine.media import local_sd

from tests.test_local_sd import pc  # noqa: F401 - the fixture: a PC that can draw

BEAT = ("Low angle, tracking shot. The heavy lime-colored smoke rolls across the bedroom floor, swallowing a discarded "
        "backpack., Modern day Brooklyn, New York, inside a teenager's cluttered urban bedroom., noir detective "
        "aesthetic, evidence board and paper textures, hard side lighting, deep shadows, original characters only, "
        f"vertical composition, {storyboard.NO_TEXT}")


def _says(word: str, text: str) -> bool:
    return re.search(r"\b" + word + r"\b", text) is not None          # whole words: 'paper textures' is the look


def test_the_pc_prompt_keeps_the_scene_and_the_look_and_drops_the_nos():
    p = local_sd.for_clip(BEAT)
    assert p.startswith("Low angle, tracking shot. The heavy lime-colored smoke") and "hard side lighting" in p
    assert "vertical composition" in p and "noir detective aesthetic" in p and "paper textures" in p
    for word in ("text", "letters", "words", "captions", "signs", "logos", "watermark", "characters"):
        assert not _says(word, p), word


def test_a_scrubbed_prompts_original_design_clause_and_never_rules_go_too():
    clean, _ = ip_guard.scrub("a masked hero from Spider-Man on a rooftop at night")
    p = local_sd.for_clip(clean + ", neon synthwave look, never game screenshots, never Rockstar logos or characters")
    assert "rooftop at night" in p and "neon synthwave look" in p
    for word in ("cartoon", "comic", "game", "likeness", "logos", "characters"):
        assert not _says(word, p), word


def test_a_scene_that_starts_with_no_is_still_drawn():
    p = local_sd.for_clip("No one walks the empty street at night in the rain, wet cobblestones, no text")
    assert p == "No one walks the empty street at night in the rain, wet cobblestones"


def test_the_pc_model_is_given_the_cleaned_prompt(pc):  # noqa: F811
    _conf, runs = pc
    assert local_sd.draw(BEAT, 7, (1080, 1920))
    args, _k = runs[0]
    sent = args[args.index("-p") + 1]
    assert not _says("watermark", sent) and "lime-colored smoke" in sent
