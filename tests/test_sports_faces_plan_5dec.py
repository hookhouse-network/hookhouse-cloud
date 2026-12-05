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


def test_a_rewrite_that_still_shows_a_face_is_not_taken():
    br, s = Brain(PLAN, {"shots": [{"i": 1, "see": "The star's determined face under the lights"}]}), _script()
    sb.plan(br, s, CH, log=lambda *a: None)
    assert s["beats"][0]["see"].startswith("A close-up of the star's face")     # the draw-time face check guards it


def test_other_channels_keep_their_cast_and_ask_nothing_more():
    br, s = Brain(PLAN), _script()
    sb.plan(br, s, dict(CH, id="itihaas_ke_raaz"), log=lambda *a: None)
    assert len(br.prompts) == 1 and "ponytail" in s["beats"][0]["_prompt"]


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
                "the coach's tense expression on the bench", "close-up of a young rookie at the line"):
        assert sb.FACE_SHOT.search(see), see
    for see in ("Close-up of the batsman's gloves on the handle", "A wide shot of the stadium at dusk",
                "Tiny distant silhouettes against bright floodlights", "close-up of the ball spinning off the pitch"):
        assert not sb.FACE_SHOT.search(see), see
