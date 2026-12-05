"""5 Dec: the Gemma checkers send their thinking first (a "thought" part that often quotes the asked JSON format), then
the ```json answer. Both parts were read as one text, the first-{ to last-} slice failed with "Extra data", and the
picture went out unchecked (368 times in the PC log, mostly while Gemini's daily quota was used up)."""
import json

import pytest
from PIL import Image

from engine import storyboard as sb

ASKED = '{"shows": "8 words", "score": 0, "text": false, "wrong": "none"}'


class R:
    status_code = 200

    def __init__(self, parts):
        self._payload = {"candidates": [{"content": {"parts": parts}}]}
        self.text = json.dumps(self._payload)

    def json(self):
        return self._payload


@pytest.fixture
def pic(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(sb, "_EYES_OUT", {})
    monkeypatch.setattr(sb.time, "sleep", lambda s: None)
    p = tmp_path / "a.jpg"
    Image.new("RGB", (32, 32)).save(p)
    return p


def _answer(monkeypatch, parts):
    monkeypatch.setattr(sb.requests, "post", lambda *a, **k: R(parts))


def test_gemmas_thinking_is_not_read_as_the_answer(pic, monkeypatch):
    thought = {"thought": True, "text": f'The user wants JSON like {ASKED}.\n- The image shows {{a fish}}, glowing.'}
    answer = {"text": '```json\n{"shows": "an anglerfish with a glowing lure", "score": 8, "text": false, '
                      '"wrong": "none"}\n```'}
    _answer(monkeypatch, [thought, answer])
    v = sb.eyes(pic, "n", "s")
    assert v["score"] == 8 and v["ok"] and v["shows"].startswith("an anglerfish")


def test_a_low_score_after_the_thinking_still_counts(pic, monkeypatch):
    _answer(monkeypatch, [{"thought": True, "text": "Not an anglerfish. {"},
                          {"text": '```json\n{"shows": "a camera underwater", "score": 1, "text": false, '
                                   '"wrong": "No anglerfish"}\n```'}])
    v = sb.eyes(pic, "n", "s")
    assert v["score"] == 1 and not v["ok"] and v["wrong"] == "No anglerfish"


@pytest.mark.parametrize("said,score", [
    (f'{ASKED}\nMy answer: {{"shows": "a ship at sea", "score": 7, "text": false, "wrong": "none"}}', 7),
    ('[{"shows": "a ship", "score": 6, "text": true, "wrong": "none"}]', 6),
    ('Sure! {"shows": "a ship", "score": 9, "text": false, "wrong": "none"} Hope this helps {:)}', 9),
    ('{"shows": "8 words", "score": 8, "text": false, "wrong": "none"}', 8),     # placeholder kept, real score
])
def test_the_verdict_is_found_in_untidy_answers(said, score):
    assert sb._verdict(said)["score"] == score


def test_an_answer_with_no_verdict_leaves_the_picture_unchecked_and_says_so(pic, monkeypatch, capsys):
    _answer(monkeypatch, [{"text": f"I cannot rate this. {ASKED}"}])
    v = sb.eyes(pic, "n", "s")
    assert v["score"] == -1 and v["ok"] and "no verdict" in capsys.readouterr().out
