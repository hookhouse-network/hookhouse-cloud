"""5 Dec (Itihaas saga part 1, 03:44): a 1,463-word long script touched a never-topic ('self_harm') and was written again
from scratch, but the rewrite skipped the growing step: 357 words -> ThinScript, the try lost. A few flagged lines of a
long script are now removed instead; a rewritten long script is grown to its length again."""
import pytest

from engine import story

PLAN = {"ser": None, "pat": None, "ref": {"titles": []}, "extra": ""}


def _long(n=30, flagged=(10,), title="लचित बोरफुकन: भाग 1"):
    beats = [{"narration": f"line {i} of the story", "chapter": ""} for i in range(n)]
    beats[0]["chapter"], beats[10]["chapter"] = "Intro", "The fort"
    for i in flagged:
        beats[i]["narration"] = "उसने आत्महत्या कर ली"
    return {"title": title, "hook_text": "", "beats": beats, "claims": ["c"]}


def test_a_few_flagged_lines_of_a_long_script_are_removed(monkeypatch):
    monkeypatch.setattr(story, "write_script", lambda *a, **k: pytest.fail("the grown script must stay"))
    said = []
    out = story._never_topics_out(object(), {"id": "itihaas_ke_raaz"}, _long(), "Lachit", "long", None, said.append,
                                  PLAN, "")
    assert len(out["beats"]) == 29 and out["_policy_flags"] == []
    assert out["beats"][10]["narration"] == "line 11 of the story" and out["beats"][10]["chapter"] == "The fort"
    assert any("1 line(s) of the long script (self_harm); those lines removed" in s for s in said)


def test_a_flagged_title_or_many_lines_rewrite_and_grow_again(monkeypatch):
    written, grown = [], []
    monkeypatch.setattr(story, "write_script",
                        lambda brain, ch, topic, fmt, memory, extra_rules="": written.append(topic) or
                        {"title": "Lachit Part 1", "beats": [{"narration": "short draft"}], "claims": []})
    monkeypatch.setattr(story, "expand_long", lambda brain, s, **k: grown.append("expand") or
                        dict(s, beats=s["beats"] * 50))
    monkeypatch.setattr(story, "add_chapters", lambda brain, s, wpm=175, log=print: grown.append("chapters") or s)
    out = story._never_topics_out(object(), {"id": "itihaas_ke_raaz", "spec": {"long_words": "1400-2000"}},
                                  _long(title="Lachit and the suicide of a general"), "Lachit", "long", None,
                                  lambda m: None, PLAN, "")
    assert "Do not touch these subjects at all: self_harm" in written[0]
    assert grown == ["expand", "chapters"] and len(out["beats"]) == 50 and out["_policy_flags"] == []
    many = story._drop_flagged_beats(_long(flagged=range(1, 9)))         # 8 of 30 lines: too many to cut
    assert many is None


def test_shorts_are_still_written_again(monkeypatch):
    written = []
    monkeypatch.setattr(story, "write_script",
                        lambda brain, ch, topic, fmt, memory, extra_rules="": written.append(topic) or
                        {"title": "t", "beats": [{"narration": "clean"}]})
    out = story._never_topics_out(object(), {"id": "x"}, _long(n=12, flagged=(5,)), "topic", "short", None,
                                  lambda m: None, PLAN, "")
    assert written and out["beats"] == [{"narration": "clean"}]


def test_the_hook_line_or_the_last_line_is_never_just_cut():
    assert story._drop_flagged_beats(_long(flagged=(0,))) is None
    assert story._drop_flagged_beats(_long(flagged=(29,))) is None
