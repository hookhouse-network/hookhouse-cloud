"""5 Dec (Clutch Tales, women's basketball): with "seen from behind" the PC's SD1.5 model drew young women framed on
their backside again and again; the eyes check never asked about it and one such drawing passed every check. The check
now reports suggestive framing: such a drawing is never kept (not as the best of a bad lot, not as a spare), the redraw
asks for a wide shot in loose clothes, and the faceless framing no longer says "from behind"."""
import json
from pathlib import Path

import pytest
from PIL import Image

from engine import story, storyboard as sb

BEAT = {"_prompt": "a point guard driving to the basket", "narration": "She drove to the basket.", "see": "a drive"}


class R:
    status_code = 200

    def __init__(self, text):
        self._payload = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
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


def test_a_suggestive_drawing_fails_the_check_whatever_its_score(pic, monkeypatch):
    monkeypatch.setattr(sb.requests, "post", lambda *a, **k: R(
        '{"shows": "a player from behind", "score": 9, "text": false, "suggestive": true, "wrong": "none"}'))
    v = sb.eyes(pic, "n", "s")
    assert v["suggestive"] and not v["ok"] and v["wrong"] == "suggestive framing"
    assert "suggestive" in sb.ASKED


def test_a_clean_answer_passes_as_before(pic, monkeypatch):
    monkeypatch.setattr(sb.requests, "post", lambda *a, **k: R(
        '{"shows": "a drive to the basket", "score": 8, "text": false, "suggestive": false, "wrong": "none"}'))
    v = sb.eyes(pic, "n", "s")
    assert v["ok"] and not v["suggestive"]


def test_the_asked_format_echoed_back_is_no_verdict_with_or_without_the_new_field():
    new = '{"shows": "8 words", "score": 0, "text": false, "suggestive": false, "wrong": "none"}'
    old = '{"shows": "8 words", "score": 0, "text": false, "wrong": "none"}'
    for echo in (new, old):
        with pytest.raises(ValueError):
            sb._verdict(f"I cannot rate this. {echo}")
    assert sb._verdict(f'{new} answer: {{"shows": "a drive", "score": 7, "text": false, "suggestive": false, '
                       f'"wrong": "none"}}')["score"] == 7


def test_a_suggestive_drawing_is_never_the_kept_one(monkeypatch):
    prompts = []
    paths = iter(Path(f"d{k}.jpg") for k in range(5))
    verdicts = iter([{"score": 9, "text": False, "wrong": "suggestive framing", "suggestive": True, "ok": False},
                     {"score": 6, "text": False, "wrong": "", "suggestive": False, "ok": False},
                     {"score": 5, "text": False, "wrong": "", "suggestive": False, "ok": False}])
    monkeypatch.setattr(sb, "draw", lambda prompt, seed, size, variant=0: prompts.append(prompt) or (next(paths),
                                                                                                     "cloudflare"))
    monkeypatch.setattr(sb, "eyes", lambda *a, **k: next(verdicts))
    got = sb.scene(BEAT, "", (1080, 1920), log=lambda m: None)
    assert got["path"] == Path("d1.jpg")                       # the 6/10 drawing, not the suggestive 9/10 one
    assert sb.MODEST_SUFFIX not in prompts[0] and sb.MODEST_SUFFIX in prompts[1]


def test_when_every_drawing_is_suggestive_nothing_is_kept(monkeypatch):
    monkeypatch.setattr(sb, "draw", lambda prompt, seed, size, variant=0: (Path("d.jpg"), "local_sd"))
    monkeypatch.setattr(sb, "eyes", lambda *a, **k: {"score": 8, "text": False, "wrong": "suggestive framing",
                                                     "suggestive": True, "ok": False})
    said = []
    assert sb.scene(BEAT, "", (1080, 1920), log=said.append) is None
    assert any("suggestive" in s for s in said)


def test_no_channel_picture_style_asks_for_back_views():
    """The two sports styles said 'players seen from behind'; the flagged posted drawing came from one of them."""
    from engine.config import channels
    for ch in channels():
        assert "behind" not in str((ch.get("style") or {}).get("ai_style") or "").lower(), ch["id"]


def test_a_suggestive_drawing_is_never_a_spare_and_the_framing_avoids_back_views():
    v = {"score": 8, "text": False, "suggestive": True, "ok": False}
    assert not story._spare_ok({"source": "ai_scene_local_sd", "kind": "image"}, v)
    assert story._spare_ok({"source": "ai_scene_local_sd", "kind": "image"}, dict(v, suggestive=False))
    assert "behind" not in story.NO_FACE_SUFFIX and "behind" not in sb.MODEST_SUFFIX
    assert "wide shot" in sb.RULES["no_faces"]
