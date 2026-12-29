"""23 Nov: in a week of videos, 9 of 9 beats the writer planned as an animated chart (map, depth dive, size scale,
compare, timeline) were overwritten by the storyboard: 4 became AI pictures, 4 word cards (they count against the
20% word-card limit), 1 a stock photo; none reached the screen. A chart beat now stays a chart (its shot prompt is
kept, so a chart that fails its checks is drawn instead), and a video may show up to three, each of its own type."""
from pathlib import Path

from engine import story, storyboard

CH = {"id": "deep_blue_files", "name": "Deep Blue Files", "language": "en", "style": {"ai_style": "photoreal"}}
DEPTH = {"type": "depth", "title": "Barreleye depth", "items": [{"label": "Hunting zone", "value": 2000,
                                                                 "text": "2,000 feet"}]}


class Brain:
    def __init__(self, types):
        self.types = types

    def ask_json(self, task, prompt, temperature=0.4):
        return {"bible": {"era": "deep ocean, today"},
                "shots": [{"i": k + 1, "see": f"shot {k + 1}", "cast": [], "type": t, "action": ""}
                          for k, t in enumerate(self.types)]}, None


def _script():
    return {"title": "Barreleye", "beats": [
        {"narration": "Meet the barreleye fish.", "visual": "ai"},
        {"narration": "It hunts 2,000 feet down.", "visual": "chart", "chart": DEPTH},
        {"narration": "Its eyes rotate upward.", "visual": "ai"},
        {"narration": "It was filmed alive in 2004.", "visual": "photo"}]}


def test_the_writers_chart_survives_the_storyboard():
    sc = _script()
    assert storyboard.plan(Brain(["scene", "number", "scene", "real"]), sc, CH, log=lambda *a: None)
    b = sc["beats"]
    assert b[1]["visual"] == "chart" and b[1]["chart"] == DEPTH
    assert b[1]["_prompt"]                                   # a failed chart is drawn from its own shot instead
    assert [b[0]["visual"], b[2]["visual"], b[3]["visual"]] == ["scene", "scene", "photo"]   # the rest as before


def test_the_first_shot_of_a_short_is_drawn():
    for kind in ("number", "clip", "real"):
        sc = _script()
        sc["beats"][0]["chart"] = DEPTH
        assert storyboard.plan(Brain([kind, "number", "scene", "real"]), sc, CH, log=lambda *a: None)
        assert sc["beats"][0]["visual"] == "scene" and "chart" not in sc["beats"][0] and sc["beats"][0]["see"] == "shot 1"
        assert sc["beats"][1]["visual"] == "chart"


def test_a_channel_that_shows_only_its_subject_has_no_charts_and_cards_between(monkeypatch):
    monkeypatch.setattr(storyboard, "reference", lambda *a: None)
    monkeypatch.setattr(story, "wikipedia_summaries", lambda *a, **k: "")
    sc = dict(_script(), grounded=["Barreleye", "Fish"])
    sc["beats"][3]["query"] = "strange fish"
    ch = dict(CH, style=dict(CH["style"], only_subject=True))
    assert storyboard.plan(Brain(["scene", "number", "clip", "real"]), sc, ch, log=lambda *a: None)
    b = sc["beats"]
    assert [x["visual"] for x in b] == ["scene", "scene", "scene", "photo"] and "chart" not in b[1]
    assert b[3]["query"] == "Barreleye"


def test_up_to_three_charts_each_of_its_own_type(tmp_path, monkeypatch):
    from engine.media import html_scene
    made = []
    monkeypatch.setattr(html_scene, "chart_video", lambda ch, chart, size, s, out, **k: made.append(chart["type"]) or out)
    monkeypatch.setattr(html_scene, "check_chart", lambda chart, said: (chart, ""))
    used = set()

    def chart(kind):
        return {"visual": "chart", "narration": "n", "chart": {"type": kind, "items": []}}
    assert story._chart_visual(chart("compare"), 3.0, tmp_path, 0, used, (360, 640), CH)["source"] == "chart"
    assert story._chart_visual(chart("compare"), 3.0, tmp_path, 1, used, (360, 640), CH) is None   # same type twice
    assert story._chart_visual(chart("timeline"), 3.0, tmp_path, 2, used, (360, 640), CH) is not None
    assert story._chart_visual(chart("scale"), 3.0, tmp_path, 3, used, (360, 640), CH) is not None
    assert story._chart_visual(chart("depth"), 3.0, tmp_path, 4, used, (360, 640), CH) is None     # a fourth
    assert made == ["compare", "timeline", "scale"]


def test_the_writer_may_plan_up_to_three_charts():
    src = Path(story.__file__).read_text(encoding="utf-8")
    assert '"chart" up to 3 times' in src and '"chart" at most once' not in src


def test_toon_scene_shows_only_what_is_said():
    from engine.media import toon
    line = "Amazon is spending one hundred billion dollars on data centers."
    base = {"place": "factory", "actors": [{"role": "boss", "act": "cheer", "mood": "happy", "look": 9}], "props": ["money", "dragon"]}
    ok = toon.check(dict(base, sign="100 billion"), line)
    assert ok["sign"] == "100 BILLION" and ok["props"] == ["money"] and 0 <= ok["actors"][0]["look"] < toon.LOOKS
    assert toon.check(dict(base, sign="500 billion"), line)["sign"] == ""
    quote = dict(base, actors=[{"role": "boss", "act": "talk", "say": "We cheated everyone"}])
    assert toon.check(quote, line)["actors"][0]["say"] == ""
    said = {x: toon.check(dict(base, actors=[{"role": "boss", "act": "talk", "say": x}]), line)["actors"][0]["say"]
            for x in ("spending", "one hundred billion", "100 billion dollars?", "Data centers!")}
    assert list(said.values()) == ["", "", "100 billion dollars?", "Data centers!"]
    assert toon.check(dict(base, place="moon base"), line) is None
    priced = toon.check(dict(base, sign="2.99", actors=[{"role": "boss", "act": "talk", "say": "2.99"}]), "It costs $2.99.")
    assert priced["sign"] == "$2.99" and priced["actors"][0]["say"] == ""
    alone, pair = dict(ok, actors=ok["actors"][:1], place="shop"), dict(ok, actors=ok["actors"][:1] * 2, place="shop")
    assert len(toon.dull([alone] * 4)) == 2 and not toon.dull([pair, dict(pair, place="home"), pair, alone])
    assert toon.check({"place": "city", "actors": [], "props": []}, line) is None


def test_toon_scene_keeps_to_its_year():
    from engine.media import toon
    line = "Soon his ships hauled winter to India."
    scene = {"year": 1806, "place": "airport", "sign": "haules winter", "event": "snow", "props": ["plane", "truck", "robot", "ice"],
             "actors": [{"role": "gamer", "act": "type"}, {"role": "boss", "act": "carry", "hold": "laptop"}, {"role": "boss", "act": "phone"}]}
    old, now = toon.check(scene, line), toon.check(dict(scene, year=None), line)
    assert (old["place"], old["props"], old["sign"], old["event"]) == ("harbour", ["wagon", "ice"], "HAULED WINTER", "snow")
    assert [(a["role"], a["act"], a["hold"]) for a in old["actors"]] == [("person", "write", ""), ("boss", "carry", "sketch"), ("boss", "talk", "")]
    assert (now["place"], now["props"], now["event"]) == ("airport", ["plane", "truck"], "") and now["actors"][0]["act"] == "type"
    assert toon.check(old, line) == old
    call = {"place": "office", "props": ["phone"], "actors": [{"role": "boss", "act": "phone", "hold": "phone"}]}
    then = {y: toon.check(dict(call, year=y), line) for y in (1806, 1984)}
    assert {y: (s["props"], s["actors"][0]["act"]) for y, s in then.items()} == {1806: (["envelope"], "talk"), 1984: (["phone"], "phone")}
    assert toon.check(dict(scene, event="shrink"), line)["event"] == "shrink"
    assert toon.check(dict(scene, event="shrink", props=[]), line)["event"] == ""
    assert "show the thing" in " ".join(toon.dull([dict(old, props=[], actors=old["actors"][:1])] * 4))
    assert set(toon.SINCE) <= {*toon.PLACES, *toon.PROPS, *toon.ROLES} and set(toon.BEFORE.values()) <= {*toon.PLACES, *toon.PROPS, *toon.ROLES, *toon.ACTS}
    drawn = (Path(toon.__file__).parent / "scenes" / "toon.html").read_text(encoding="utf-8")
    assert all(f"{name}(" in drawn for name in (*toon.PLACES, *toon.PROPS))


def test_toon_line_without_a_year_keeps_the_one_before():
    from engine.media import toon

    class Brain:
        routes = {"script": [], "writer": []}

        def ask_json(self, role, *_a, **_k):
            assert role == "script"
            return {"scenes": [{"i": i, "year": y, "place": p, "props": ["plane", "ice"], "actors": [{"role": "boss"}, {"role": "worker"}]}
                               for i, y, p in ((0, 1806, "field"), (1, None, "airport"), (2, 1975, "airport"))]}, None
    script = {"beats": [{"narration": x} for x in ("He cut ice.", "He sailed south.", "Now it flies.")]}
    assert toon.plan(Brain(), script, log=lambda *_: None)
    assert [(b["toon"]["year"], b["toon"]["place"]) for b in script["beats"]] == [(1806, "field"), (1806, "harbour"), (1975, "airport")]
    assert "in 1806" in script["beats"][1]["see"]


def test_toon_plan_needs_a_scene_for_every_line():
    from engine.media import toon
    scene = {"place": "shop", "actors": [{"role": "seller", "act": "sad", "mood": "sad", "look": 1}]}

    class Brain:
        def __init__(self, known):
            self.known = known

        def ask_json(self, *_a, **_k):
            return {"scenes": [dict(scene, i=i) for i in self.known]}, None

    beats = lambda: [{"narration": "The shop is empty.", "visual": "photo"}, {"narration": "Nobody buys.", "visual": "chart"}]
    script = {"beats": beats()}
    assert toon.plan(Brain([0, 1]), script, log=lambda *_: None)
    assert all(b["visual"] == "toon" and b["toon"] and b["see"] for b in script["beats"])
    script = {"beats": beats()}
    assert not toon.plan(Brain([0]), script, log=lambda *_: None)
    assert [b["visual"] for b in script["beats"]] == ["photo", "chart"]


def test_toon_line_without_a_scene_carries_on_the_one_before():
    from engine.media import toon
    lines = ["The shop is empty.", "Nobody buys.", "She cuts the price to 1,200 dollars.", "People run in."]

    class Brain:
        def ask_json(self, *_a, **_k):
            return {"scenes": [{"i": i, "place": p, "sign": s, "actors": [{"role": "seller", "act": "sad", "look": look},
                                                                         {"role": "customer", "act": "walk", "look": look}]}
                               for i, p, s, look in ((0, "shop", "", 1), (2, "street", "1200 dollars", 4), (3, "shop", "", 2))]}, None
    script = {"beats": [{"narration": x} for x in lines]}
    assert toon.plan(Brain(), script, log=lambda *_: None)
    scenes = [b["toon"] for b in script["beats"]]
    assert scenes[1]["place"] == "shop" and scenes[2]["sign"] == "$1,200"
    assert {tuple(a["look"] for a in s["actors"]) for s in scenes} == {(1, 0)}


def test_toon_has_at_most_three_bubbles():
    from engine.media import toon
    lines = [f"Who took box {n}?" for n in range(1, 7)]

    class Brain:
        routes = {"script": [], "writer": []}

        def ask_json(self, *_a, **_k):
            return {"scenes": [{"i": i, "place": ("shop", "home")[i % 2], "props": ["box"], "actors": [
                {"role": "seller", "act": "talk", "say": x}, {"role": "customer", "act": "shock"}]} for i, x in enumerate(lines)]}, None
    script = {"beats": [{"narration": x} for x in lines]}
    assert toon.plan(Brain(), script, log=lambda *_: None)
    assert [b["toon"]["actors"][0]["say"] for b in script["beats"]] == [*lines[:3], "", "", ""]


def test_toon_signs_write_big_numbers_with_commas():
    from engine.media import toon
    assert toon._figures("1253000 MILES") == "1,253,000 MILES" and toon._figures("3140 dollars") == "$3,140"
    assert toon._figures("MAY 1999") == "MAY 1999" and toon._figures("$2.99") == "$2.99" and toon._figures("12,150 CUPS") == "12,150 CUPS"


def test_toon_prices_have_their_sign_also_when_the_line_says_them_in_words():
    from engine.media import toon

    def sign(words, line):
        return toon._figures(toon._priced(words, line))
    assert sign("250,000", "They sold it for two hundred fifty thousand dollars.") == "$250,000"
    assert sign("37000000", "He wanted a thirty-seven million dollar fighter jet.") == "$37,000,000"
    assert sign("3600 IN TICKETS", "He bought $3,600 in tickets.") == "$3,600 IN TICKETS"
    assert sign("27 MILLION", "They won $27 million.") == "$27 MILLION"
    line = "Seven million points cost just seven hundred thousand dollars in 1996."
    assert [sign(x, line) for x in ("7,000,000", "700,000", "1996")] == ["7,000,000", "$700,000", "1996"]
    assert sign("3 TRIES", "He spent $3,600 in three tries.") == "3 TRIES" and sign("3140 dollars", "It cost 3,140 dollars.") == "$3,140"
    assert sign("6,300", "He doubled down, buying 3,600 dollars in tickets and winning 6,300.") == "$6,300"
    assert sign("16,000", "Then he bet 8,000 dollars and won almost 16,000.") == "$16,000"
    line = "He paid 35 dollars for 500 cards in 1971, and got 90 by 1996."
    assert [sign(x, line) for x in ("35", "500 CARDS", "1971", "90", "1996")] == ["$35", "500 CARDS", "1971", "90", "1996"]
    assert sign("16,000", "He won almost 16,000 games.") == "16,000"


def test_the_scene_planner_knows_what_looks_and_roles_mean():
    from engine.media import toon
    text = toon.PROMPT.format(places="", roles="", acts="", moods="", props="", title="t", lines="l")
    assert "she or her has look 2, 3 or 6" in text and "professor" in text and "worker and engineer wear a hard hat" in text
    page = (Path(toon.__file__).parent / "scenes" / "toon.html").read_text(encoding="utf-8")
    import re
    assert not [p for p in toon.PROPS if not re.search(rf"\b{p}\(\) \{{", page)]
    cuts = re.findall(r'cut: "(\w+)"', page.split("const LOOKS")[1].split("];")[0])
    assert cuts == ["short", "curly", "long", "bun", "short", "short", "long", "short"] and len(cuts) == toon.LOOKS


def test_a_carried_thing_does_not_stand_on_the_floor_a_second_time():
    from engine.media import toon
    ring = {"year": 1983, "place": "restaurant", "props": ["ring", "menu", "certificate"],
            "actors": [{"role": "boss", "act": "carry", "mood": "happy", "look": 0, "hold": "ring"}]}
    s = toon.check(ring, "He gave her a ring.")
    assert s["props"] == ["certificate"] and "carry ring" in toon.describe(s) and not toon.dull([s] * 3)
    assert toon.check(dict(ring, event="shrink"), "x")["props"] == ["ring", "menu"]
