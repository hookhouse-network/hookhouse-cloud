"""5 Dec (Clutch Tales 1205_0500, held at 79/100): the draft was cut to 141 words for 115-150, then the fact fixes made it
180 (longer "safe statements"), -7 points at the gate and a remake. The length is checked again after the edits; the
trim only removes or shortens, so the fact verdict of the unchanged claims list carries over."""
from engine import story

CH = {"id": "clutch_tales", "spec": {"short_words": "115-150 words (about 42-55 seconds)"}}
OK = {"checked": True, "ok": True, "problems": [], "warnings": ["the score is not in the reference"]}


def _script(words_per_beat, n_beats=12, fc=OK):
    return {"title": "Aliyah Boston's Duke Upset", "claims": ["c1", "c2"], "_fact_check": dict(fc) if fc is not None else None,
            "beats": [{"narration": " ".join(["word"] * words_per_beat)} for _ in range(n_beats)]}


class TrimBrain:
    """Answers the trim prompt by cutting every beat to 10 words."""

    def __init__(self):
        self.prompts = []

    def ask_json(self, task, prompt, temperature=0.3, **kw):
        self.prompts.append(prompt)
        return {"keep": [{"i": i, "narration": " ".join(["word"] * 10)} for i in range(12)]}, None


def test_a_short_the_fixes_made_too_long_is_tightened_and_keeps_its_verdict():
    brain, said = TrimBrain(), []
    out = story._trim_after_fixes(brain, CH, _script(15), log=said.append)     # 180 words
    assert sum(len(b["narration"].split()) for b in out["beats"]) == 120
    assert out["_fact_check"] == OK and out["claims"] == ["c1", "c2"]
    assert any("180 words after the edits" in s for s in said) and len(brain.prompts) == 1


def test_a_short_in_range_is_left_alone():
    brain = TrimBrain()
    s = _script(11)                                                             # 132 words
    assert story._trim_after_fixes(brain, CH, s) is s and brain.prompts == []


def test_a_script_whose_facts_failed_is_not_trimmed():
    brain = TrimBrain()
    s = _script(15, fc={"checked": True, "ok": False, "problems": ["wrong year"]})
    assert story._trim_after_fixes(brain, CH, s) is s and brain.prompts == []


def test_words_over():
    assert story._words_over(CH, _script(15)) == (180, CH["spec"]["short_words"])
    assert story._words_over(CH, _script(12)) is None                          # 144
    assert story._words_over({"id": "x"}, _script(30)) is None                 # no researched range
