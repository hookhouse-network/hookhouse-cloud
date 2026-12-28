"""P3r creativity (S8 A1): every fresh story video uses one proven structure, in rotation, saved on the script."""
import pytest
import yaml

from engine import humanize, patterns, story
from engine.config import channel


def test_library_is_complete_and_sounds_human():
    d = yaml.safe_load(patterns.FILE.read_text(encoding="utf-8"))
    assert len(d["patterns"]) >= 6 and {"bloop_and_friends", "brain_snack"} <= set(d["skip"])
    for p in d["patterns"]:
        assert p["name"] and len(p["shape"]) > 40
        assert not humanize.tells(p["shape"]), p["name"]


def test_a_script_reads_winners_but_no_daily_guesses():
    asked = {}

    class Stop(Exception):
        pass

    class Memory:
        def context_block(self, query, channel, kinds=("playbook",), k_each=4):
            asked["kinds"] = kinds
            return "- a hook that won"

    class Brain:
        routes = {}

        def ask_json(self, role, prompt, **k):
            asked["prompt"] = prompt
            raise Stop
    with pytest.raises(Stop):
        story.write_script(Brain(), channel("clutch_tales"), "Hail Mary", memory=Memory())
    assert "viral_example" in asked["kinds"] and "playbook" not in asked["kinds"] and "a hook that won" in asked["prompt"]
    assert "never a question to the viewer" in asked["prompt"] and "beats 2, 3 and 4 stay in that instant" in asked["prompt"]
    assert story.LOOKS_BACK.search("Ten minutes earlier, they were down 24.") and not story.LOOKS_BACK.search("He threw it back.")


def test_rotation_rule_and_apply():
    names = [patterns.pick("cosmos_unboxed")["name"] for _ in range(8)]
    n = len(yaml.safe_load(patterns.FILE.read_text(encoding="utf-8"))["patterns"])
    assert len(set(names[:n])) == n and names[n] == names[0]                  # every pattern once, then again
    assert patterns.pick("bloop_and_friends") is None and patterns.rule(None) == ""
    assert patterns.pick("deep_blue_files") is None
    p = patterns.pick("wild_instinct")
    assert p["name"] in patterns.rule(p) and "hook in the first second comes first" in patterns.rule(p)
    assert patterns.apply({"title": "T"}, p) == {"title": "T", "pattern": p["name"]}
    assert patterns.apply({"title": "T"}, None) == {"title": "T"}
