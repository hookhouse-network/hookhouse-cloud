"""5 Dec (Itihaas saga part 1, 02:11): each check of a 1,400-word script read ~40 claims and found a new nitpick or two,
so the fixes and the deletion never met a clean check and the saga part stopped (FactsWrong). Within one fix loop a
claim that passed once, in exactly these words, is not asked again; corrected and new claims always are."""
import re

from engine import story

A = "King Chakradhwaj Singha made Lachit Borphukan the commander of the Ahom army in 1667"
B = "The Ahom army retook Guwahati in November 1667"
C = "The Battle of Saraighat was fought on the Brahmaputra in 1671"


class R:
    provider = "fake"


class Brain:
    """checker answers in order; writer answers (fixes, deletions) in order; every checker prompt is kept."""

    def __init__(self, checks, writes=()):
        self.checks, self.writes, self.asked = list(checks), list(writes), []

    def ask_json(self, route, prompt, temperature=0.0, **kw):
        if route == "checker":
            self.asked.append(re.findall(r"^\d+\. (.*)$", prompt, re.M))
            return self.checks.pop(0), R()
        return self.writes.pop(0), R()


def _script(*claims):
    return {"beats": [{"narration": c + "."} for c in claims], "claims": list(claims), "sources": ["Lachit Borphukan"]}


def _refs(monkeypatch):
    monkeypatch.setattr(story, "wikipedia_summaries", lambda titles, focus="", **kw: "reference text")


def test_a_claim_that_passed_is_not_asked_again(monkeypatch):
    _refs(monkeypatch)
    b2 = "The Ahom army retook Guwahati in 1667"
    brain = Brain([{"contradicted": [{"claim": 2, "why": "the reference says November 1667 was the end of the siege"}],
                    "unsupported": []},
                   {"contradicted": [], "unsupported": []}],
                  [{"edits": [{"i": 1, "old": "in November 1667", "new": "in 1667"}], "claims": [A, b2, C]}])
    out = story.check_and_fix(brain, {}, _script(A, B, C), "Lachit", "long", log=lambda m: None)
    assert brain.asked == [[A, B, C], [b2]]                     # the second check reads only the corrected claim
    assert out["_fact_check"]["ok"] and not out["_fact_check"]["problems"]
    assert out["beats"][1]["narration"] == b2 + "."


def test_the_problem_line_names_the_claim_and_the_reference(monkeypatch):
    _refs(monkeypatch)
    known = {}
    brain = Brain([{"contradicted": [{"claim": 3, "why": "the reference says 1671"}], "unsupported": []}])
    v = story.fact_check(brain, _script(A, B, C), known=known)
    assert v["problems"] == [f"{C} - the reference says 1671"] and not v["ok"]
    assert set(known) == {story._claim_key(A), story._claim_key(B)}   # the two others passed as worded


def test_answers_that_cannot_be_tied_to_a_claim_pass_nothing(monkeypatch):
    _refs(monkeypatch)
    known = {}
    v = story.fact_check(Brain([{"contradicted": ["a year is wrong"], "unsupported": []}]), _script(A, B, C),
                         known=known)
    assert v["problems"] == ["a year is wrong"] and known == {}      # which claim? unknown: all are asked again


def test_free_text_and_numbered_answers_still_find_their_claim(monkeypatch):
    _refs(monkeypatch)
    known = {}
    v = story.fact_check(Brain([{"contradicted": [f"{B}: the reference says the siege ended in 1667"],
                                 "unsupported": ["#3: the river is not named"]}]), _script(A, B, C), known=known)
    assert v["problems"] == [f"{B}: the reference says the siege ended in 1667"]
    assert v["warnings"] == [f"{C} - the river is not named"]
    assert known == {story._claim_key(A): "", story._claim_key(C): f"{C} - the river is not named"}


def test_warnings_of_claims_not_asked_again_stay_on_the_verdict(monkeypatch):
    _refs(monkeypatch)
    known = {story._claim_key(A): f"{A} - the month is not given", story._claim_key(C): ""}
    brain = Brain([{"contradicted": [], "unsupported": []}])
    v = story.fact_check(brain, _script(A, B, C), known=known)
    assert brain.asked == [[B]] and v["ok"] and v["warnings"] == [f"{A} - the month is not given"]
    v2 = story.fact_check(Brain([]), _script(A, B, C), known=known)      # nothing new: no call at all
    assert v2["ok"] and v2["checked"] and v2["warnings"] == [f"{A} - the month is not given"]


def test_a_deleted_detail_lets_the_check_come_out_clean(monkeypatch):
    """The saga's own path: two corrections of one claim fail, the deletion removes it, the rest passed already."""
    _refs(monkeypatch)
    wrong = {"contradicted": [{"claim": 1, "why": "the reference says he was appointed before the march"}],
             "unsupported": []}
    first = {"contradicted": [{"claim": 1, "why": "the reference says he was appointed before the march"}],
             "unsupported": [{"claim": 3, "why": "the river is not named"}]}
    a1, a2 = A.replace("in 1667", "that year"), A.replace("in 1667", "before the march")
    brain = Brain([first, wrong, wrong],
                  [{"edits": [{"i": 0, "old": "in 1667", "new": "that year"}], "claims": [a1, B, C]},
                   {"edits": [{"i": 0, "old": "that year", "new": "before the march"}], "claims": [a2, B, C]},
                   {"edits": [{"i": 0, "old": a2 + ".", "new": ""}], "claims": [B, C]}])
    out = story.check_and_fix(brain, {}, _script(A, B, C), "Lachit", "long", log=lambda m: None)
    assert brain.asked == [[A, B, C], [a1], [a2]]                  # the deletion needed no fourth check
    assert out["_fact_check"]["ok"] and [b["narration"] for b in out["beats"]] == [B + ".", C + "."]
    assert out["_fact_check"]["warnings"] == [f"{C} - the river is not named"]


def test_a_miscounted_claim_number_passes_nothing(monkeypatch):
    """The explanation clearly belongs to claim 3 (Saraighat, Brahmaputra) but names claim 2: tied to nothing, so the
    claim really meant can never be passed by mistake."""
    _refs(monkeypatch)
    known = {}
    v = story.fact_check(Brain([{"contradicted": [{"claim": 2, "why": "the Battle of Saraighat on the Brahmaputra was "
                                                                      "fought in 1671, not 1672"}],
                                 "unsupported": []}]), _script(A, B, C), known=known)
    assert not v["ok"] and known == {}
    assert story._claim_no({"claim": 3, "why": "the battle was fought in 1671"}, [A, B, C]) == 2   # agrees: kept
    hindi = "मीर जुमला के हमलों ने अहोम साम्राज्य को अंदर से तोड़ दिया था"      # an English explanation of a Hindi
    assert story._claim_no({"claim": 2, "why": "the reference says Mir Jumla's invasion left the Ahom army and "
                                               "Lachit Borphukan weakened"}, [A, hindi, C]) == 1   # claim: kept


def test_a_fixer_that_rewords_the_whole_list_only_adds_the_correction(monkeypatch):
    """The fixer never saw the claims list and used to send a new one in new words, so every untouched claim was read
    (and nitpicked) again. With the checker's wrong claims known, the others stay word for word."""
    _refs(monkeypatch)
    b2 = "The Ahom army retook Guwahati in 1667"
    a_reworded = "In 1667 King Chakradhwaj Singha named Lachit Borphukan commander of the Ahom army"
    c_reworded = "The Saraighat battle took place on the Brahmaputra river in 1671"
    brain = Brain([{"contradicted": [{"claim": 2, "why": "the reference gives only the year 1667"}], "unsupported": []},
                   {"contradicted": [], "unsupported": []}],
                  [{"edits": [{"i": 1, "old": "in November 1667", "new": "in 1667"}],
                    "claims": [a_reworded, b2, c_reworded]}])
    out = story.check_and_fix(brain, {}, _script(A, B, C), "Lachit", "long", log=lambda m: None)
    assert brain.asked == [[A, B, C], [b2]] and out["claims"] == [A, C, b2] and out["_fact_check"]["ok"]


def test_the_verdict_names_its_wrong_claims_only_when_every_answer_is_tied(monkeypatch):
    _refs(monkeypatch)
    v = story.fact_check(Brain([{"contradicted": [{"claim": 2, "why": "x"}, {"claim": 2, "why": "y"}],
                                 "unsupported": []}]), _script(A, B, C))
    assert v["bad_claims"] == [B]
    v2 = story.fact_check(Brain([{"contradicted": ["a year is wrong"], "unsupported": []}]), _script(A, B, C))
    assert "bad_claims" not in v2                         # untied: the fixer writes the whole list as before


def test_a_fix_that_leaves_nothing_checkable_never_wins(monkeypatch):
    """Every claim wrong and no corrected claim sent back: the claims list is empty, the re-check says 'checked: False'
    with one problem line, which used to beat the checked verdict's two problems on the count."""
    _refs(monkeypatch)
    two = {"contradicted": [{"claim": 1, "why": "x"}, {"claim": 2, "why": "y"}], "unsupported": []}
    brain = Brain([two], [{"edits": [{"i": 0, "old": "1667", "new": "that year"}], "claims": []},
                          {"edits": [{"i": 0, "old": "that year", "new": "then"}], "claims": []},
                          {"edits": [{"i": 0, "old": "then", "new": ""}], "claims": []}])
    out = story.check_and_fix(brain, {}, _script(A, B), "Lachit", "long", log=lambda m: None)
    assert out["_fact_check"]["checked"] and len(out["_fact_check"]["problems"]) == 2   # honest: the gate holds it
    assert out["claims"] == [A, B]                                                     # the checked draft was kept


def test_the_checker_is_asked_for_numbered_answers():
    assert "numbered claim" in story.CHECKER_PROMPT and '"claim": 1' in story.CHECKER_PROMPT
    assert story._claim_key("  The Ahom army retook Guwahati.  ") == story._claim_key("the ahom army  retook guwahati")
