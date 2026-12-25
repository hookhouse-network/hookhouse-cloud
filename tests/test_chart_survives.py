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
    assert toon.check(dict(base, place="moon base"), line) is None
    priced = toon.check(dict(base, sign="2.99", actors=[{"role": "boss", "act": "talk", "say": "2.99"}]), "It costs $2.99.")
    assert priced["sign"] == "$2.99" and priced["actors"][0]["say"] == ""
    alone, pair = dict(ok, actors=ok["actors"][:1], place="shop"), dict(ok, actors=ok["actors"][:1] * 2, place="shop")
    assert len(toon.dull([alone] * 4)) == 2 and not toon.dull([pair, dict(pair, place="home"), pair, alone])
    assert toon.check({"place": "city", "actors": [], "props": []}, line) is None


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
