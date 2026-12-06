"""6 Dec 17:30: in the outage the library was searched with the writer's query ('empty bank vault door') while the eyes
check judged the photo against the planner's shot ('a pile of shiny coins next to a white paper coffee cup'): 'gold bars
instead of coins and no coffee cup', Money 15/15 word cards. The photo rule also sat before the drawing rules (18-40
words, a camera angle), which the planner followed. Photo shots get their own prompt (the search words and the
one-subject photo they find) and the library is searched with those words."""
from engine import storyboard
from engine.config import channel as get_channel

BEATS = [{"narration": "Yet Starbucks pays zero percent interest on every cent.", "query": "empty bank vault door"},
         {"narration": "Most people leave a dollar forgotten on an old card.", "query": "stack of plastic gift cards"}]
SHOTS = [{"i": 1, "query": "  pile of   coins ", "see": "A pile of coins on a wooden table.", "cast": [],
          "action": "push_in"},
         {"i": 2, "query": "", "see": "A plastic gift card in a leather wallet.", "cast": [], "action": "drift_up"}]


class Brain:
    def __init__(self, shots):
        self.shots, self.prompts = shots, []

    def ask_json(self, task, prompt, temperature=0.4):
        self.prompts.append(prompt)
        return {"bible": {"era": "today"}, "shots": self.shots}, None


def _plan(photos):
    brain = Brain([dict(s) for s in SHOTS])
    script = {"title": "Starbucks bank", "beats": [dict(b) for b in BEATS]}
    storyboard.plan(brain, script, get_channel("money_cheat_codes"), "short", log=lambda *a: None, photos=photos)
    return brain.prompts[0], script["beats"]


def test_photo_shots_are_searched_with_the_planners_words():
    prompt, beats = _plan(True)
    assert beats[0]["query"] == "pile of coins"                     # the photo that is checked is the one searched
    assert beats[1]["query"] == "stack of plastic gift cards"       # no words given: the writer's query stays
    assert '"query": "2-5 search words"' in prompt and prompt.endswith(storyboard.PHOTO_RULE)


def test_the_photo_prompt_carries_no_drawing_rules():
    prompt, _ = _plan(True)
    assert "18-40 words" not in prompt and "camera angle" not in prompt and "scene|real|number" not in prompt


def test_drawn_shots_keep_the_writers_query_and_the_drawing_prompt():
    prompt, beats = _plan(False)
    assert [b["query"] for b in beats] == ["empty bank vault door", "stack of plastic gift cards"]
    assert 'Rules for "see" (English, 18-40 words)' in prompt and storyboard.PHOTO_RULE not in prompt
    assert '"query": "2-5 search words"' not in prompt
