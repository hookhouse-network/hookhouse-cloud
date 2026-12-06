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


class TwoAnswers:
    """The plan answer, then the rewrite answer."""
    def __init__(self, plan, rewrite):
        self.answers, self.prompts = [plan, rewrite], []

    def ask_json(self, task, prompt, temperature=0.4):
        self.prompts.append(prompt)
        return (self.answers.pop(0) if self.answers else {}), None


FLAWED = {"bible": {"era": "today"}, "shots": [
    {"i": 1, "query": "sign no insurance", "see": 'A wooden sign on a wall reading "No FDIC Insurance".', "cast": []},
    {"i": 2, "query": "coins", "see": "A green upward arrow graphic over a pile of coins.", "cast": []}]}


def test_photo_shots_no_library_holds_are_rewritten_once():
    """6 Dec 17:57: the PC's re-plan planned signs with words, a labelled chart, an arrow graphic: 12/15 word cards."""
    rewrite = {"shots": [{"i": 1, "query": "bank vault door", "see": "A heavy steel bank vault door standing open."},
                         {"i": 2, "query": "arrow coins", "see": "An arrow graphic pointing at coins."}]}
    brain = TwoAnswers(FLAWED, rewrite)
    script = {"title": "Starbucks bank", "beats": [dict(b) for b in BEATS]}
    storyboard.plan(brain, script, get_channel("money_cheat_codes"), "short", log=lambda *a: None, photos=True)
    assert len(brain.prompts) == 2 and "no library photo holds" in brain.prompts[1]
    assert BEATS[0]["narration"] in brain.prompts[1]                # the rewrite sees what the beat says
    b1, b2 = script["beats"]
    assert (b1["query"], b1["see"]) == ("bank vault door", "A heavy steel bank vault door standing open.")
    assert "arrow graphic" in b2["see"] and b2["query"] == "coins"  # a rewrite with the same flaw is not taken


def test_drawn_shots_never_get_the_photo_rewrite():
    brain = TwoAnswers(FLAWED, {"shots": []})
    script = {"title": "Starbucks bank", "beats": [dict(b) for b in BEATS]}
    storyboard.plan(brain, script, get_channel("money_cheat_codes"), "short", log=lambda *a: None)
    assert not any("no library photo holds" in p for p in brain.prompts)


def test_the_flaw_pattern_on_the_two_real_plans_of_6_dec():
    flawed = ['A paper coffee cup with a yellow sticky note reading "0% interest" attached.',
              'An open ledger page with the term "Breakage" highlighted in red.',
              "A frosted glass pane with a large white question mark etched onto it.",
              "A close-up of a blank plastic card with a simple coffee cup illustration."]
    fine = ["A grand stone bank building facade with tall white pillars under a clear sky.",
            "A black bear's paw near a car door handle.", "A hand holding a black modern smartphone showing a "
            "digital payment app screen with balance numbers."]
    assert all(storyboard.PHOTO_FLAW.search(s) for s in flawed)
    assert not any(storyboard.PHOTO_FLAW.search(s) for s in fine)


def test_drawn_shots_keep_the_writers_query_and_the_drawing_prompt():
    prompt, beats = _plan(False)
    assert [b["query"] for b in beats] == ["empty bank vault door", "stack of plastic gift cards"]
    assert 'Rules for "see" (English, 18-40 words)' in prompt and storyboard.PHOTO_RULE not in prompt
    assert '"query": "2-5 search words"' not in prompt
