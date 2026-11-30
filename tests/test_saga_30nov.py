"""P3s steps 4-5 (30 Nov): story sagas for long videos: the cloud turns a saga channel's next long slot into the next
part (and its spoke Shorts into teaser scenes); every part carries its brief, the same cast looks and Part N packaging;
a dropped part comes again before the next one."""
import json
from datetime import timedelta

from engine import autopilot, saga, weekly

DRAFT = {"title": "Jhalkari Bai ki Gatha", "search_phrase": "Jhalkari Bai", "hero": "Jhalkari Bai",
         "era": "Jhansi, northern India, 1857-1858",
         "cast": {"Jhalkari Bai": "young Koli woman, sharp eyes, braided hair, plain cotton saree, a scar on her left brow",
                  "Rani Lakshmibai": "queen in her twenties, calm face, white turban and armour, a sword at her waist"},
         "parts": [{"n": 1, "title": "Gaon ki ladki", "covers": "Jhalkari grows up in a Koli village and fights a leopard.",
                    "cliffhanger": "The queen sends for her.", "teasers": ["Jhalkari fights a leopard alone", "The wedding"]},
                   {"n": 2, "title": "Durga Dal", "covers": "She joins the queen's women's army.",
                    "cliffhanger": "The British reach Jhansi.", "teasers": ["Training at dawn", "Two look-alikes"]},
                   {"n": 3, "title": "Rani ka roop", "covers": "She dresses as the queen to buy her time.",
                    "cliffhanger": "", "teasers": ["Before General Rose", "The escape"]}]}


class Brain:
    def __init__(self, data=DRAFT):
        self.data, self.calls = data, 0

    def ask_json(self, task, prompt, **k):
        self.calls += 1
        return (self.data(self.calls) if callable(self.data) else json.loads(json.dumps(self.data))), None


def _plan(tmp_path, monkeypatch, items):
    monkeypatch.setattr(weekly, "WEEKS_DIR", tmp_path / "weeks")
    now = autopilot._now()
    start = (now.date() - timedelta(days=now.weekday())).isoformat()
    (tmp_path / "weeks" / start).mkdir(parents=True)
    for it in items:
        it.setdefault("status", "planned")
        it.setdefault("channel", "itihaas_ke_raaz")
        it["publish_at"] = (now + timedelta(hours=it.pop("in_h"))).isoformat()
    (tmp_path / "weeks" / start / "plan.json").write_text(json.dumps({"start": start, "items": items}),
                                                          encoding="utf-8")
    saga.FILE.write_text("channels:\n  itihaas_ke_raaz: {parts: 3}\n", encoding="utf-8")
    monkeypatch.setattr(weekly, "past_topics", lambda cid, limit=80: [])
    return start


def _items(start):
    return {it["id"]: it for it in weekly.load_plan(start)["items"]}


def test_a_drafted_saga_is_checked_before_use():
    assert saga.problems(DRAFT, 3) == []
    bad = json.loads(json.dumps(DRAFT))
    bad["parts"][0]["cliffhanger"] = ""
    bad["cast"]["Jhalkari Bai"] = "a woman"
    probs = saga.problems(bad, 3)
    assert "part 1 has no cliffhanger" in probs and any("too thin" in p for p in probs)
    assert "2 parts instead of 3" in saga.problems(dict(DRAFT, parts=DRAFT["parts"][:2]), 3)


def test_the_next_long_slot_becomes_part_one_and_its_spokes_the_teasers(tmp_path, monkeypatch):
    start = _plan(tmp_path, monkeypatch, [
        {"id": "L1", "kind": "long", "topic": "Old hub topic", "role": "hub", "in_h": 30},
        {"id": "S1", "kind": "short", "topic": "spoke one", "role": "spoke", "hub": "Old hub topic", "in_h": 40},
        {"id": "S2", "kind": "short", "topic": "spoke two", "role": "spoke", "hub": "Old hub topic", "in_h": 50},
        {"id": "S3", "kind": "short", "topic": "other", "in_h": 60},
        {"id": "X1", "kind": "long", "topic": "another channel", "channel": "clutch_tales", "in_h": 30}])
    br = Brain()
    assert saga.top_up(br, log=lambda *a: None) == 1
    its = _items(start)
    long_ = its["L1"]
    assert long_["topic"].startswith("Jhalkari Bai ki Gatha: भाग 1") and long_["saga"]["n"] == 1
    assert long_["saga"]["of"] == 3 and long_["saga"]["so_far"] == [] and long_["planned_topic"] == "Old hub topic"
    assert its["S1"]["saga"]["teaser"] == "Jhalkari fights a leopard alone" and its["S1"]["hub"] == long_["topic"]
    assert its["S2"]["topic"] == "The wedding" and its["S3"]["topic"] == "other" and "saga" not in its["X1"]
    st = json.loads(saga.STATE.read_text(encoding="utf-8"))["itihaas_ke_raaz"]
    assert st["parts"][0]["item"] == "L1"
    assert saga.top_up(br, log=lambda *a: None) == 0 and br.calls == 1        # nothing new: no second saga


def test_part_two_follows_a_made_part_one_and_a_dropped_part_comes_again(tmp_path, monkeypatch):
    start = _plan(tmp_path, monkeypatch, [{"id": "L1", "kind": "long", "topic": "t", "in_h": 30},
                                         {"id": "L2", "kind": "long", "topic": "t2", "in_h": 120}])
    br = Brain()
    saga.top_up(br, log=lambda *a: None)
    autopilot.update_item(start, "L1", status="made")
    saga.top_up(br, log=lambda *a: None)
    two = _items(start)["L2"]["saga"]
    assert two["n"] == 2 and two["so_far"] == [DRAFT["parts"][0]["covers"]] and two["prev_items"] == {"1": "L1"}
    autopilot.update_item(start, "L2", status="missed")               # part 2 dropped (its slot passed unmade)
    plan = weekly.load_plan(start)
    plan["items"].append({"id": "L3", "kind": "long", "topic": "t3", "channel": "itihaas_ke_raaz", "status": "planned",
                          "publish_at": (autopilot._now() + timedelta(hours=170)).isoformat()})
    weekly.save_plan(plan)
    saga.top_up(br, log=lambda *a: None)
    assert _items(start)["L3"]["saga"]["n"] == 2 and br.calls == 1    # the same saga, part 2 again


def test_an_unusable_draft_is_asked_once_more_and_never_names_a_franchise(tmp_path, monkeypatch):
    _plan(tmp_path, monkeypatch, [{"id": "L1", "kind": "long", "topic": "t", "in_h": 30}])
    franchise = dict(DRAFT, title="Naruto ki Gatha")
    br = Brain(lambda n: json.loads(json.dumps(franchise if n == 1 else DRAFT)))
    monkeypatch.setattr(weekly, "franchise_names", lambda t: ["naruto"] if "Naruto" in t["topic"] else [])
    assert saga.top_up(br, log=lambda *a: None) == 1 and br.calls == 2
    br2 = Brain(lambda n: {"title": "x"})                                # never usable: the slot keeps its topic
    saga.STATE.unlink()
    assert saga.plan_new(br2, {"id": "itihaas_ke_raaz", "name": "Itihaas"}, log=lambda *a: None) is None


def test_writer_brief_seed_and_packaging(tmp_path, monkeypatch):
    sg = dict(DRAFT, id="s1", parts=[dict(p, item=None) for p in DRAFT["parts"]])
    one = saga.info(sg, sg["parts"][0])
    text = saga.writer_text(one)
    assert "part 1 of 3" in text and "never resolve it: The queen sends for her." in text and "recap" not in text
    three = saga.info(sg, sg["parts"][2])
    assert "final part" in saga.writer_text(three) and "recap of 2-3 narrator lines" in saga.writer_text(three)
    teaser = saga.info(sg, sg["parts"][0], teaser="Jhalkari fights a leopard alone")
    assert "SAGA SCENE" in saga.writer_text(teaser) and saga.writer_text(None) == ""
    script = {"title": "Jhalkari ka bachpan", "bible": {"era": "x", "cast": {"Leopard": "a big spotted leopard"}}}
    s = saga.seed(script, one, "hi")
    assert s["title"] == "Jhalkari ka bachpan | भाग 1" and saga.seed(s, one, "hi")["title"] == s["title"]
    assert s["bible"]["era"] == DRAFT["era"] and set(s["bible"]["cast"]) == {"Leopard", "Jhalkari Bai", "Rani Lakshmibai"}
    assert saga.seed({"title": "Scene"}, teaser, "hi")["title"] == "Scene"          # Shorts keep their title
    assert saga.seed(script, None) is script


def test_a_part_links_its_earlier_parts(tmp_path, monkeypatch):
    start = _plan(tmp_path, monkeypatch, [{"id": "L1", "kind": "long", "topic": "t", "in_h": 30}])
    autopilot.update_item(start, "L1", youtube_id="abc123XYZ00")
    script = {"saga": {"id": "s1", "title": "Jhalkari Bai ki Gatha", "n": 2, "of": 3, "teaser": None,
                       "prev_items": {"1": "L1"}}}
    lines = saga.description_lines(script, "hi")
    assert lines[0] == "Jhalkari Bai ki Gatha: भाग 2 / 3" and "▶ भाग 1: https://youtu.be/abc123XYZ00" in lines
    assert saga.description_lines({"saga": dict(script["saga"], teaser="x")}) == []


def test_a_saga_slot_is_never_swapped_for_a_trend(tmp_path, monkeypatch):
    from engine import fresh_topics
    start = _plan(tmp_path, monkeypatch, [{"id": "S1", "kind": "short", "topic": "scene", "in_h": 5,
                                           "saga": {"id": "s1", "teaser": "scene"}}])
    asked = []

    class B:
        def ask_json(self, *a, **k):
            asked.append(1)
            return {"decision": "switch", "topic": "a trend"}, None
    fresh_topics.freshen_due(B(), hints={"itihaas_ke_raaz": ["a big trend"]}, log=lambda *a: None)
    assert not asked and _items(start)["S1"]["topic"] == "scene"


def test_part_two_waits_for_part_one_to_be_made(tmp_path, monkeypatch):
    start = _plan(tmp_path, monkeypatch, [{"id": "L1", "kind": "long", "topic": "t", "in_h": 30},
                                         {"id": "L2", "kind": "long", "topic": "t2", "in_h": 120}])
    br = Brain()
    saga.top_up(br, log=lambda *a: None)
    assert "saga" not in _items(start)["L2"]                         # part 1 not made yet: L2 keeps its own topic
    plan = weekly.load_plan(start)
    plan["items"][0]["status"] = "failed"                            # one failed try: the maker retries it
    weekly.save_plan(plan)
    assert saga.top_up(br, log=lambda *a: None) == 0                 # never part 1 twice, never part 2 before it
    assert "saga" not in _items(start)["L2"] and _items(start)["L1"]["saga"]["n"] == 1
    plan = weekly.load_plan(start)
    plan["items"][0]["status"] = "made"
    weekly.save_plan(plan)
    saga.top_up(br, log=lambda *a: None)
    assert _items(start)["L2"]["saga"]["n"] == 2
