"""6 Dec: in the picture outage a photo-library channel's Short is filled from free photo libraries, but the shot
planner still wrote drawing briefs ("a red icon pulses on the blurred screen, casting a crimson glow") and the eyes check
scored real photos against them (Money: 12 beats at 0-3/10, 'the lighting is blue instead of crimson'; 11 word cards),
and a real sign or app screen counted as the AI tell 'writing in the picture'. The planner now plans real photos in the
outage, and a real photo is asked the real-photo question (drawings keep theirs)."""
import json

from engine import story, storyboard
from engine.config import channel as get_channel

BEATS = [{"narration": "Coinbase is charging you four percent on every trade."},
         {"narration": "Four dollars of every hundred stay with the app."}]


class Brain:
    def __init__(self, shots):
        self.shots, self.prompts = shots, []

    def ask_json(self, task, prompt, temperature=0.4):
        self.prompts.append(prompt)
        return {"bible": {"era": "today"}, "shots": self.shots}, None


def _shots():
    return [{"i": 1, "type": "scene", "see": "A person holds a smartphone showing a trading app screen with prices.",
             "cast": [], "action": "push_in"},
            {"i": 2, "type": "number", "see": "A stack of one hundred coins on a kitchen table, four set aside.",
             "cast": [], "action": "drift_up"}]


def test_outage_shots_are_planned_as_real_photos():
    brain = Brain(_shots())
    script = {"title": "Coinbase fees", "beats": [dict(b) for b in BEATS]}
    storyboard.plan(brain, script, get_channel("money_cheat_codes"), "short", log=lambda *a: None, photos=True)
    assert storyboard.PHOTO_RULE in brain.prompts[0] and len(brain.prompts) == 1      # no 'writing' reframe call
    assert [b["shot"] for b in script["beats"]] == ["real", "real"]
    assert [b["visual"] for b in script["beats"]] == ["footage", "footage"]
    assert script[storyboard.PHOTO_SHOTS] == storyboard.PHOTO_PLAN_V


def test_with_ai_pictures_the_plan_is_unchanged():
    brain = Brain(_shots())
    script = {"title": "Coinbase fees", "beats": [dict(b) for b in BEATS]}
    storyboard.plan(brain, script, get_channel("money_cheat_codes"), "short", log=lambda *a: None)
    assert storyboard.PHOTO_RULE not in brain.prompts[0] and storyboard.PHOTO_SHOTS not in script
    assert script["beats"][0]["shot"] == "scene"
    assert len(brain.prompts) == 2                     # the drawn screen with prices is reframed (writing)


# ------------------------------------------------------------------ the eyes question
DRAWING_Q = ('Rate how well the picture shows this moment for a viewer (0-10). Report any visible letters/text/garbled '
             'writing, anything clearly wrong (wrong era, wrong place, extra limbs, wrong object), and whether anyone '
             'is shown in a sexualized or suggestive way (framing centred on buttocks, chest or underwear; a revealing '
             'pose or outfit). JSON only: '
             '{"shows": "8 words", "score": 0, "text": false, "suggestive": false, "wrong": "none"}')


def _ask(monkeypatch, tmp_path, verdict):
    from PIL import Image
    p = tmp_path / "x.jpg"
    Image.new("RGB", (64, 64), "white").save(p)
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    asked = []

    class R:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(verdict)}]}}]}
    monkeypatch.setattr(storyboard, "_eyes_ask", lambda model, key, image, q: asked.append(q) or R())
    return p, asked


def test_a_real_photo_is_asked_the_real_photo_question(monkeypatch, tmp_path):
    p, asked = _ask(monkeypatch, tmp_path, {"shows": "a phone with a trading app", "score": 8, "text": False,
                                            "suggestive": False, "wrong": "none"})
    v = storyboard.eyes(p, "Coinbase charges you", "a person holding a smartphone", "today", real=True)
    assert storyboard.REAL_Q in asked[0] and "exact framing, lighting and colours do not" in asked[0]
    assert v["ok"] and v["score"] == 8


def test_a_drawing_keeps_the_drawing_question_word_for_word(monkeypatch, tmp_path):
    p, asked = _ask(monkeypatch, tmp_path, {"shows": "x", "score": 9, "text": True, "suggestive": False,
                                            "wrong": "none"})
    v = storyboard.eyes(p, "n", "s", "e")
    assert asked[0].endswith(DRAWING_Q) and storyboard.REAL_Q not in asked[0]
    assert not v["ok"]                                  # writing in a drawing still fails it


def test_the_maker_asks_real_photos_and_drawings_their_own_question():
    import inspect
    src = inspect.getsource(story)
    assert 'real = not str(got.get("source") or "").startswith("ai_")' in src
    assert 'photo_verdict(got, beat, beat.get("_era", ""), real=real)' in src


# ------------------------------------------------------------------ a kept drawing plan meets the outage
import pytest  # noqa: E402


@pytest.mark.parametrize("mark, planned_again", [(None, True), (True, True), (storyboard.PHOTO_PLAN_V, False)])
def test_a_kept_shot_plan_is_planned_again_unless_it_is_todays_photo_plan(monkeypatch, tmp_path, mark, planned_again):
    """None: planned for drawings; True: the morning's photo rule inside the drawing prompt (searched for one picture,
    checked another); PHOTO_PLAN_V: today's photo plan, kept as it is."""
    ch = dict(get_channel("money_cheat_codes"), content_rules={})
    kept = {"title": "Coinbase fees", "search_phrase": "coinbase fees", story.FOR_PHOTOS: True,
            "beats": [dict(b, see="a person holding a smartphone", _prompt="x", shot="real") for b in BEATS]}
    if mark is not None:
        kept[storyboard.PHOTO_SHOTS] = mark
    monkeypatch.setattr(story, "_photos_only_now", lambda c: True)
    monkeypatch.setattr(story, "fit_length", lambda brain, c, s, log: s)
    monkeypatch.setattr(story, "script_tells", lambda s: False)
    monkeypatch.setattr(story, "check_words", lambda *a, **k: None)
    monkeypatch.setattr(story, "check_facts", lambda *a, **k: None)
    planned = []

    def plan(brain, script, channel, fmt="short", log=print, chunk=40, photos=False):
        planned.append(photos)
        return True
    monkeypatch.setattr(storyboard, "plan", plan)
    monkeypatch.setattr(story, "ROOT", tmp_path)
    monkeypatch.setattr(story, "render", lambda *a, **k: (_ for _ in ()).throw(StopIteration))
    with pytest.raises(StopIteration):
        story.make(object(), ch, topic="t", script=kept, log=lambda *a: None)
    assert planned == ([True] if planned_again else [])


def test_a_kept_shot_plan_for_drawings_is_planned_again_as_photos(monkeypatch, tmp_path):
    ch = dict(get_channel("money_cheat_codes"), content_rules={})
    kept = {"title": "Coinbase fees", "search_phrase": "coinbase fees", story.FOR_PHOTOS: True,
            "beats": [dict(b, see="A red icon pulses, casting a crimson glow", _prompt="x", shot="scene")
                      for b in BEATS]}
    monkeypatch.setattr(story, "_photos_only_now", lambda c: True)
    monkeypatch.setattr(story, "fit_length", lambda brain, c, s, log: s)
    monkeypatch.setattr(story, "script_tells", lambda s: False)
    monkeypatch.setattr(story, "check_words", lambda *a, **k: None)
    monkeypatch.setattr(story, "check_facts", lambda *a, **k: None)
    planned = []

    def plan(brain, script, channel, fmt="short", log=print, chunk=40, photos=False):
        planned.append((photos, [b.get("see") for b in script["beats"]]))
        for b in script["beats"]:
            b["see"] = "a person holding a smartphone"
        script[storyboard.PHOTO_SHOTS] = True
        return True
    monkeypatch.setattr(storyboard, "plan", plan)
    monkeypatch.setattr(story, "ROOT", tmp_path)
    monkeypatch.setattr(story, "render", lambda *a, **k: (_ for _ in ()).throw(StopIteration))
    import pytest
    with pytest.raises(StopIteration):
        story.make(object(), ch, topic="t", script=kept, log=lambda *a: None)
    assert planned == [(True, [None, None])]           # the drawing briefs were dropped before planning
