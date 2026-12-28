"""5 Dec (Clutch Tales 02:19): the planner wrote "a close-up of the star's face" for a sports Short despite the no-faces
rule and put the star's look into 10 of 11 shots; all 22 drawings showed a face, 8 beats became word cards. On the sports
channels such shots are reframed once before drawing, and the people's looks stay out of the picture prompts."""
from engine import storyboard as sb

CH = {"id": "clutch_tales", "name": "Clutch Tales", "language": "en", "style": {"ai_style": "cinematic anime"}}
PLAN = {"bible": {"era": "Durham 2021", "cast": {"star": "a female basketball player with a high ponytail"}},
        "shots": [{"i": 1, "type": "scene", "see": "A close-up of the star's face, showing sweat and intensity",
                   "cast": ["star"]},
                  {"i": 2, "type": "scene", "see": "Close-up of the star's hands gripping the ball at the line",
                   "cast": ["star"]},
                  {"i": 3, "type": "scene", "see": "A wide shot of the packed arena, the scoreboard glowing red",
                   "cast": []}]}


class Brain:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def ask_json(self, task, prompt, **k):
        self.prompts.append(prompt)
        return self.answers.pop(0), None


def _script():
    return {"title": "Upset", "beats": [{"narration": f"line {k}"} for k in range(3)]}


def test_a_face_shot_is_reframed_before_drawing_and_looks_stay_out():
    fix = {"shots": [{"i": 1, "see": "Sweat dripping from the star's wrist band onto the ball, tight on her hands"}]}
    br, s = Brain(PLAN, fix), _script()
    assert sb.plan(br, s, CH, log=lambda *a: None)
    b0, b1, b2 = s["beats"]
    assert len(br.prompts) == 2 and "1. A close-up of the star's face" in br.prompts[1]
    assert "jersey numbers" in br.prompts[1]          # a number is "text in picture" to the eyes check: a redraw
    assert "2. Close-up" not in br.prompts[1]                     # hands close-up: no face, not asked again
    assert b0["see"].startswith("Sweat dripping") and b1["see"].startswith("Close-up of the star's hands")
    assert all("ponytail" not in b["_prompt"] for b in (b0, b1, b2))


def test_sports_prompts_name_cast_ids_in_plain_words():
    """Without its description a bare cast ID ("STAR_PLAYER") would reach the image model as a lettering-like token."""
    beat = {"see": "Wide silhouette of STAR_PLAYER at the line as BLUE_DEFENDER waits", "cast": ["STAR_PLAYER"]}
    bible = {"cast": {"STAR_PLAYER": "a tall guard with braids", "BLUE_DEFENDER": "a defender in navy"}}
    p = sb.prompt_for(beat, bible, {}, people=False)
    assert "star player" in p and "blue defender" in p and "STAR_PLAYER" not in p and "braids" not in p
    assert "STAR_PLAYER: a tall guard with braids" in sb.prompt_for(beat, bible, {})     # other channels: as before


def test_a_rewrite_that_still_shows_a_face_is_not_taken():
    br, s = Brain(PLAN, {"shots": [{"i": 1, "see": "The star's determined face under the lights"}]}), _script()
    sb.plan(br, s, CH, log=lambda *a: None)
    assert s["beats"][0]["see"].startswith("A close-up of the star's face")     # the draw-time face check guards it


def test_other_channels_keep_their_cast_and_only_writing_is_reframed():
    br, s = Brain(PLAN, {"shots": []}), _script()
    sb.plan(br, s, dict(CH, id="itihaas_ke_raaz"), log=lambda *a: None)
    assert "ponytail" in s["beats"][0]["_prompt"]                        # no face rule outside the sports channels
    assert "3. A wide shot of the packed arena, the scoreboard glowing red [writing]" in br.prompts[1]
    assert "1. A close-up of the star's face" not in br.prompts[1]


def test_shots_with_writing_are_reframed_on_every_channel():
    """5 Dec: 67 % of Cloudflare's redraws were 'text in picture'; 12 % of planned shots named a thing with writing."""
    plan = {"bible": {"era": "NASA, 2026"}, "shots": [
        {"i": 1, "type": "scene", "see": "Close up of lines of green programming code scrolling down a computer screen"},
        {"i": 2, "type": "number", "see": "a big number on screen"},                   # a number card is not drawn
        {"i": 3, "type": "scene", "see": "Wide shot of the Deep Space Network dish under the stars"}]}
    fix = {"shots": [{"i": 1, "see": "An engineer's hands typing fast on a keyboard, the monitor a soft blue blur behind"}]}
    br, s = Brain(plan, fix), _script()
    sb.plan(br, s, dict(CH, id="cosmos_unboxed", name="Cosmos Unboxed"), log=lambda *a: None)
    assert "1. Close up of lines of green programming code scrolling down a computer screen [writing]" in br.prompts[1]
    assert "2. a big number" not in br.prompts[1] and "3. Wide shot" not in br.prompts[1]
    assert s["beats"][0]["see"].startswith("An engineer's hands")


def test_writing_patterns():
    for see in ("A monitor showing plunging pressure statistics", "Plato writing on a long scroll",
                "Close-up of a scoreboard at a cricket ground", "Greek letters carved into a stone tablet"):
        assert sb.TEXT_SHOT.search(see), see
    for see in ("A wide shot of the stadium at dusk", "An astronaut floating in the cramped cabin",
                "The probe drifting past Jupiter's clouds"):
        assert not sb.TEXT_SHOT.search(see), see


def test_a_person_as_the_subject_needs_a_framing_that_hides_the_face():
    """The 02:19 script's own shots: wide shots and hand close-ups stay, unframed person shots are reframed."""
    keep = ("A wide shot of a crowded basketball arena. The star stands at the free-throw line",
            "A detail shot of the star's hands grabbing a basketball above the rim. She pulls it down",
            "A close-up of the digital scoreboard clock ticking down. The point difference narrows",
            "A wide shot of the arena from the rafters. The star is surrounded by teammates")
    redo = ("A low-angle shot from behind the star. She attempts to pass the ball to a teammate",
            "The star drives hard into the paint, lowering her shoulder into a defender",
            "The final buzzer sounds. The star stands at center court, arms raised in victory")
    assert not any(sb.needs_reframe(s) for s in keep)
    assert all(sb.needs_reframe(s) for s in redo)


def test_face_shot_patterns():
    for see in ("A close-up of the star's face", "Medium shot of the captain raising the trophy",
                "the coach's tense expression on the bench", "close-up of a young rookie at the line",
                "A medium shot of a golfer raising a trophy", "Low angle medium shot of teammates slapping hands",
                "A medium tracking shot of a kicker walking onto the turf", "Medium close-up of a pitcher"):
        assert sb.FACE_SHOT.search(see), see
    for see in ("Close-up of the batsman's gloves on the handle", "A wide shot of the stadium at dusk",
                "Tiny distant silhouettes against bright floodlights", "close-up of the ball spinning off the pitch",
                "A wide shot of a medium sized stadium"):
        assert not sb.FACE_SHOT.search(see), see
