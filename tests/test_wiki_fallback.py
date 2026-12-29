"""21 Nov: a Hindi script named 'Dwarka (mythology)' (no exact Wikipedia title) -> 'No sources found' -> the video was
held for 'fact-check missing'. A title that doesn't exist is resolved with Wikipedia's search."""
from engine import story


class R:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def test_missing_title_is_resolved_with_wikipedia_search(monkeypatch):
    calls = []

    def fake_get(url, timeout=30, params=None):
        calls.append(dict(params))
        if params.get("list") == "search":
            return R({"query": {"search": [{"title": "Dwarka"}]}})
        if params.get("titles") == "Dwarka":
            return R({"query": {"pages": {"1": {"extract": "Dwarka is an ancient city. S. R. Rao found walls."}}}})
        return R({"query": {"pages": {"-1": {"missing": ""}}}})
    monkeypatch.setattr(story.visuals, "_get", fake_get)
    txt = story.wikipedia_summaries(["Dwarka (mythology)"], focus="Rao walls")
    assert txt.startswith("[Dwarka]") and "Rao" in txt
    assert any(c.get("list") == "search" for c in calls)


def test_the_opening_of_a_long_article_always_reaches_the_check():
    """29 Dec: of Stephen Curry's article (91,000 characters) only one of six opening paragraphs was passed on, so the
    check called '402 threes', '73 wins' and 'the first unanimous MVP' unsupported and the story lost them."""
    games = "\n".join(f"Curry scored {n} points against Oklahoma City with a three in the last seconds of game {n}." for n in range(300))
    text = f"Stephen Curry is a guard.\nHe made a record 402 threes that season.\n{'x' * 9000}\n== Career ==\n{games}"
    got = story._relevant(text, "Curry scored 46 points against Oklahoma City in the last seconds of the game. 38 feet.", 12000)
    assert got.startswith("Stephen Curry is a guard.\nHe made a record 402 threes that season.\n") and "Curry scored" in got
    assert len(got) <= 12000 + got.count("\n") and "x" * 9000 not in got
