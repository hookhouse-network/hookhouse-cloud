"""6 Dec: a beat's kept drawing was the highest score alone, so a redraw ordered for garbled writing (or a wrong
detail) that came back clean but a point lower lost to the flawed first draw, and the flawed picture went into the
video: 26 beats in the PC log redrew a first draw scored 9 and none scored higher. A checked draw that passes now beats
any flagged one, then a draw without writing, then the score."""
from pathlib import Path

from engine import storyboard as sb

BEAT = {"_prompt": "a keeper's logbook open on a desk", "narration": "He wrote one last line.", "see": "a logbook"}


def V(score, text=False, wrong=""):
    return {"score": score, "text": text, "wrong": wrong, "suggestive": False,
            "ok": score >= sb.PASS and not text and (not wrong or score >= 8)}


def _run(monkeypatch, verdicts, src="cloudflare"):
    paths = iter(Path(f"d{k}.jpg") for k in range(9))
    answers = iter(verdicts)
    drawn = []
    monkeypatch.setattr(sb, "draw", lambda prompt, seed, size, variant=0: drawn.append(variant) or (next(paths), src))
    monkeypatch.setattr(sb, "eyes", lambda *a, **k: next(answers))
    said = []
    return sb.scene(BEAT, "", (1080, 1920), log=said.append), said, drawn


def test_a_clean_redraw_beats_a_higher_scored_draw_with_writing(monkeypatch):
    got, said, drawn = _run(monkeypatch, [V(9, text=True), V(8)])
    assert got["path"] == Path("d1.jpg") and got["eyes"]["ok"] and drawn == [0, 1]
    assert any("eyes scores 9 -> 8 (cloudflare, kept #2)" in s for s in said)


def test_a_passing_redraw_beats_a_wrong_detail_at_the_same_score(monkeypatch):
    got, _, _ = _run(monkeypatch, [V(7, wrong="modern clothes in 1850"), V(7)])
    assert got["path"] == Path("d1.jpg")


def test_when_none_passes_a_drawing_without_writing_is_kept(monkeypatch):
    got, said, drawn = _run(monkeypatch, [V(6, text=True), V(5), V(4, text=True)])
    assert got["path"] == Path("d1.jpg") and not got["eyes"]["text"] and drawn == [0, 1, 2]
    assert any("kept #2" in s for s in said)


def test_the_score_still_decides_between_drawings_flagged_alike(monkeypatch):
    got, _, _ = _run(monkeypatch, [V(5, wrong="x"), V(6, wrong="y"), V(4, wrong="z")])
    assert got["path"] == Path("d1.jpg")


def test_an_unchecked_drawing_does_not_beat_a_checked_one_without_writing(monkeypatch):
    unchecked = {"score": -1, "text": False, "wrong": "", "ok": True}      # the checker was down: kept unchecked
    got, _, _ = _run(monkeypatch, [V(6, wrong="a modern car"), unchecked])
    assert got["path"] == Path("d0.jpg")


def test_a_first_draw_that_passes_is_still_the_only_one(monkeypatch):
    got, said, drawn = _run(monkeypatch, [V(8)])
    assert got["path"] == Path("d0.jpg") and drawn == [0] and not any("eyes scores" in s for s in said)
