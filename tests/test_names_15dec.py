"""15 Dec: "I love how AI mispronounces everything like La Jolla" (Deep Blue Files). Names the voice's lexicon does not
know are asked once (respelled or 'same'), kept for good, and read that way by every English voice line."""
import json

import pytest

from engine.media import names, say


class Lex:
    golds = {"La": 1, "the": 1, "Honolulu": 1, "dives": 1, "Steph": 1}
    silvers = {}


@pytest.fixture
def book(tmp_path, monkeypatch):
    path = tmp_path / "learned.json"
    monkeypatch.setattr(names, "learned_path", lambda: path)
    monkeypatch.setattr(say, "_dictionary", lambda: {"en": {"Kohli": "/kˈOli/"}})
    return path


def test_only_unknown_unanswered_names_are_asked(book):
    book.write_text(json.dumps({"Norwood": "same"}), encoding="utf-8")
    text = "In La Jolla, Kohli and Norwood met Wembanyama. Honolulu dives. The Wembanyama story."
    assert names.unknown_names(text, Lex()) == ["Jolla", "Wembanyama"]


def test_answers_are_kept_and_read_aloud(book):
    asked = []

    class Brain:
        def ask_json(self, task, prompt, **k):
            asked.append(prompt)
            return {"say": {"Jolla": "hoya", "Brady": "same", "Kuril": "koo-reel", "Zork": "Z@rk!!"}}, None
    logs = []
    new = names.learn(Brain(), "La Jolla, Brady, the Kuril trench and Zork.", log=logs.append, lex=Lex())
    assert new == {"Jolla": "hoya", "Kuril": "koo-reel"}
    assert json.loads(book.read_text(encoding="utf-8")) == {"Jolla": "hoya", "Brady": "same", "Kuril": "koo-reel",
                                                            "Zork": "same"}
    assert any("Jolla -> 'hoya'" in m for m in logs)
    assert names.learn(Brain(), "La Jolla and Brady again.", lex=Lex()) == {} and len(asked) == 1   # asked once ever
    spoken = say.normalise("Divers love La Jolla and the Kuril trench; Kohli too.", "en")
    assert "La hoya" in spoken and "koo-reel" in spoken and "Jolla" not in spoken
    assert "[Kohli](/kˈOli/)" in spoken                                             # the hand-made entry still wins


def test_hindi_text_is_never_respelled(book):
    book.write_text(json.dumps({"Kapil": "kah-pill"}), encoding="utf-8")
    assert "kah-pill" not in say.normalise("Kapil ने कहा", "hi")


def test_no_brain_or_nothing_new_asks_nothing(book):
    assert names.learn(None, "La Jolla", lex=Lex()) == {}

    class Never:
        def ask_json(self, *a, **k):
            raise AssertionError("nothing to ask")
    assert names.learn(Never(), "the dives in Honolulu", lex=Lex()) == {}


def test_the_story_maker_checks_names_before_the_voice():
    import inspect
    from engine import story
    src = inspect.getsource(story.make)
    assert src.index("names.learn(") < src.index("meta = render(channel, script, out_dir")


def test_the_voice_still_shows_its_lexicon(monkeypatch):
    import sys
    from types import SimpleNamespace
    from engine.media import names, voice

    class Sounds:
        lexicon = {"curry": "k"}

        def __call__(self, text):
            return text, [text]
    monkeypatch.setitem(sys.modules, "kokoro", SimpleNamespace(KPipeline=lambda **k: SimpleNamespace(g2p=Sounds())))
    voice._pipeline.cache_clear()
    try:
        assert names._lexicon() is Sounds.lexicon and voice._pipeline("a").g2p("Curry") == ("Curry", ["Curry"])
    finally:
        voice._pipeline.cache_clear()
