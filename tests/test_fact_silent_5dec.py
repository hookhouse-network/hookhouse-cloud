"""5 Dec: every video the fact gate held (Itihaas 1118, Deep Blue 1122, the finished Deep Blue 1203 Atlantis long) was
held for a "contradicted" entry whose reason only said the reference is silent. By the checker's own rules that is an
unsupported detail (a warning); a reason naming what the reference says instead still blocks."""
from engine import story

H1 = "Plato planned a third dialogue, Hermocrates, named after the last guest at the table, but it was never written"
H2 = "So the man waiting to speak after Atlantis was the very commander who had beaten Athens at sea"
R3 = "Marine archaeologist S.R. Rao excavated off Dwarka and Bet Dwarka between 1983 and 1990"


class R:
    provider = "fake"


class Brain:
    def __init__(self, answer):
        self.answer = answer

    def ask_json(self, route, prompt, temperature=0.0, **kw):
        return self.answer, R()


def _check(monkeypatch, answer, claims):
    monkeypatch.setattr(story, "wikipedia_summaries", lambda titles, focus="", **kw: "reference text")
    script = {"beats": [{"narration": c + "."} for c in claims], "claims": list(claims), "sources": ["Atlantis"]}
    return story.fact_check(Brain(answer), script)


def test_the_atlantis_long_reasons_are_warnings_not_blocks(monkeypatch):
    v = _check(monkeypatch, {"contradicted": [
        {"claim": 1, "why": "The reference does not mention a planned third dialogue named Hermocrates."},
        {"claim": 2, "why": "The reference does not mention Hermocrates as a speaker or his identity as the commander "
                            "who beat Athens."}], "unsupported": []}, [H1, H2])
    assert v["ok"] and not v["problems"] and len(v["warnings"]) == 2 and "bad_claims" not in v


def test_a_silent_reason_with_the_claims_own_years_is_still_a_warning(monkeypatch):
    v = _check(monkeypatch, {"contradicted": [{"claim": 1, "why": "Contradicted because the reference mentions S.R. Rao "
                                                                  "finding a wall at Bet Dwarka, but doesn't state the "
                                                                  "excavations ran from 1983 to 1990"}]}, [R3])
    assert v["ok"] and v["warnings"]


def test_a_reason_that_names_what_the_reference_says_still_blocks(monkeypatch):
    for why in ("The reference does not mention 2004; it says MBARI first filmed one in 2008",
                "Not stated as 4 days: the reference gives 'days later'",
                "The reference does not mention 1979 - the excavation started in 1981",
                "Wrong year: the reference has 1667"):
        v = _check(monkeypatch, {"contradicted": [{"claim": 1, "why": why}], "unsupported": []}, [R3])
        assert not v["ok"] and v["problems"], why


def test_free_text_entries_are_read_the_same_way(monkeypatch):
    assert story._only_silent(f"{H1} (The reference does not mention a planned third dialogue.)", H1)
    assert story._only_silent("#2: not mentioned in the reference", H2)
    assert not story._only_silent("#2: the reference says Gylippus led the Syracusan fleet", H2)


def test_a_sponsors_brief_is_read_with_the_articles_and_never_instead_of_them(monkeypatch):
    asked = []

    class B(Brain):
        def ask_json(self, route, prompt, temperature=0.0, **kw):
            asked.append(prompt)
            return self.answer, R()
    script = {"beats": [{"narration": "The app reads the message."}], "claims": ["The app reads the message"],
              "sources": ["Phishing"], "_brief": "The app checks a message before you tap."}
    monkeypatch.setattr(story, "wikipedia_summaries", lambda *a, **k: "")
    monkeypatch.setattr(story.time, "sleep", lambda s: None)
    assert story.fact_check(B({}), dict(script))["ok"] is False and not asked
    monkeypatch.setattr(story, "wikipedia_summaries", lambda *a, **k: "article text")
    assert story.fact_check(B({"contradicted": [], "unsupported": []}), dict(script))["ok"]
    assert "sponsor's own brief" in asked[0] and "article text" in asked[0]
