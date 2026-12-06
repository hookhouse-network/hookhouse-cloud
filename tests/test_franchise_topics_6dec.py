"""6 Dec: the cloud's overnight trend switch turned an Ending Decoded slot into 'AVENGERS DOOMSDAY TRAILER CCXP Footage
Breakdown' (no franchise check there), the PC replaced it with 'Spider‑Man: Beyond the Spider‑Verse...' written with
non-breaking hyphens (U+2011, which the name list did not read as a hyphen), made it in 1 h 40 min, and the gate held
the video only because its description spelled the name with a plain hyphen. The remake kept the topic for the same
reason, and was told to open with an old news headline ('IMDb's greatest movie lands on free streaming') that the
switch had left on the plan item and the PC's write-back never cleared."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from engine import autopilot, config, fresh_topics, ip_guard, news_topics, weekly
from engine.cloud import runner

TOPIC = "Spider‑Man: Beyond the Spider‑Verse (2027) Ending Decoded – The Secret Mysterio Timeline Clue"
OLD_NEWS = "The Greatest Movie Of All Time According To IMDb Officially Lands On Free Streaming"


# ------------------------------------------------------------------ the name list reads text as a viewer does
def test_the_6_dec_topic_names_a_protected_franchise():
    assert "spider-man" in weekly.franchise_names({"topic": TOPIC, "angle": "the one frame in the new teaser"})
    clean, found = ip_guard.scrub(f"a masked hero from {TOPIC} on a rooftop")
    assert found and "spider" not in clean.lower() and ip_guard.ORIGINAL in clean


@pytest.mark.parametrize("text", [
    "Spider Man returns", "Spiderman", "spider­man", "spider​-man", "Ｓｐｉｄｅｒ"
    "－Ｍａｎ", "Iron-Man suit", "Howl’s Moving Castle", "GTA‑6 map", "Dr Doom",
    "The X Men's last stand", "Pac Man fever", "T‑800 endoskeleton"])
def test_look_alike_dashes_quotes_spaces_and_hidden_characters_still_name_it(text):
    assert ip_guard.hits(text), text


@pytest.mark.parametrize("text", [
    "Ironman triathlon in Kona", "a Model T 800 miles from home", "an ant colony at dusk", "the giant manta ray",
    "complex mental math", "the terminator line on the Moon", "a penny‑wise shopper", "snake venom"])
def test_everyday_words_written_with_odd_characters_stay_untouched(text):
    out, found = ip_guard.scrub(text)
    assert found == [] and out == text, (text, found)


# ------------------------------------------------------------------ the overnight trend switch checks names too
NOW = datetime(2026, 12, 6, 0, 50, tzinfo=timezone(timedelta(hours=5, minutes=30)))


class Brain:
    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def ask_json(self, task, prompt, temperature=0.4):
        self.prompts.append(prompt)
        return dict(self.answer), None


@pytest.fixture
def slot(monkeypatch):
    item = {"id": "1206_0500_ending_decoded_short", "channel": "ending_decoded", "kind": "short", "status": "planned",
            "topic": "The ending of Shawshank explained", "angle": "a", "news": OLD_NEWS,
            "_when": NOW + timedelta(hours=10)}
    updates = []
    monkeypatch.setattr(autopilot, "items", lambda back=0, ahead=3: [("2026-11-30", item)])
    monkeypatch.setattr(autopilot, "_now", lambda: NOW)
    monkeypatch.setattr(autopilot, "_when", lambda it: it["_when"])
    monkeypatch.setattr(autopilot, "update_item", lambda s, iid, **f: updates.append((iid, f)) or {})
    monkeypatch.setattr(config, "channel", lambda cid: {"id": cid, "name": "Ending Decoded", "niche": "films"})
    return item, updates


def test_a_trend_switch_to_a_franchise_topic_keeps_the_planned_topic(slot):
    _item, updates = slot
    b = Brain({"decision": "switch", "topic": "AVENGERS DOOMSDAY TRAILER CCXP Footage Breakdown & Easter Eggs",
               "angle": "every easter egg", "why": "trending"})
    n = fresh_topics.freshen_due(b, hints={"ending_decoded": ["AVENGERS DOOMSDAY TRAILER CCXP Footage Breakdown"]},
                                 now=NOW)
    assert n == 0 and updates == [("1206_0500_ending_decoded_short", {"fresh_day": "2026-12-06"})]


def test_a_trend_switch_drops_the_replaced_topics_news_headline(slot):
    _item, updates = slot
    b = Brain({"decision": "switch", "topic": "Why Hollywood endings changed in 1967", "angle": "a", "why": "w"})
    assert fresh_topics.freshen_due(b, hints={"ending_decoded": ["Bonnie and Clyde at 59"]}, now=NOW) == 1
    _iid, f = updates[0]
    assert f["topic"] == "Why Hollywood endings changed in 1967" and f["news"] is None
    assert weekly.why_now(dict(_item, **f)) == "w"                    # the writer hears the switch's reason


# ------------------------------------------------------------------ so does the morning news pick
def test_a_news_pick_naming_a_franchise_keeps_the_planned_topic(monkeypatch):
    updates = []
    monkeypatch.setattr(news_topics, "FEEDS", {"ending_decoded": [("q", "en-US", "US", "en")]})
    monkeypatch.setattr(news_topics, "due_items", lambda cid, now=None: [("2026-11-30", {
        "id": "x", "channel": "ending_decoded", "kind": "short", "status": "planned", "topic": "planned"})])
    monkeypatch.setattr(news_topics, "headlines",
                        lambda cid, session=None: [{"title": "New Spider‑Verse teaser breaks records", "source": ""}])
    monkeypatch.setattr("engine.config.channel", lambda cid: {"id": cid, "name": "Ending Decoded", "market": "US"})
    monkeypatch.setattr(weekly, "past_topics", lambda cid, limit=25: [])
    monkeypatch.setattr(autopilot, "update_item", lambda s, iid, **f: updates.append(f) or {})
    b = Brain({"topic": "The Spider‑Verse teaser's hidden villain", "angle": "a", "why": "w",
               "headline": "New Spider‑Verse teaser breaks records"})
    assert news_topics.refresh(brain=b, log=lambda *a: None) == 0 and updates == []


# ------------------------------------------------------------------ a make writes back the topic it really used
def test_the_made_topic_carries_its_cleared_headline():
    item = {"topic": "New topic", "angle": "a", "why": "w", "feeling": "awe", "now_hook": "h", "planned_topic": "old",
            "news": None, "fresh_at": None}
    got = weekly.made_topic(item)
    assert got["news"] is None and got["fresh_at"] is None and got["topic"] == "New topic"
    assert set(weekly.MADE_TOPIC_FIELDS) >= {"topic", "angle", "feeling", "now_hook", "planned_topic", "news"}


class FakeStore:
    def __init__(self):
        self.files = {}

    def assets(self, tag):
        return {n: {"name": n, "created_at": "2099-01-01T00:00:00Z"} for (t, n) in self.files if t == tag}

    def get(self, tag, name):
        return self.files.get((tag, name))

    def put(self, tag, name, data, content_type=""):
        self.files[(tag, name)] = data
        return {"name": name}

    def delete(self, tag, name):
        return self.files.pop((tag, name), None) is not None


def _merge(monkeypatch, marker: dict) -> dict:
    plan = {"x1": {"id": "x1", "status": "redo", "topic": "AVENGERS DOOMSDAY TRAILER", "news": OLD_NEWS,
                   "fresh_at": 1.0}}
    updates = []
    monkeypatch.setattr(autopilot, "items", lambda a, b: [("2026-11-30", it) for it in plan.values()])
    monkeypatch.setattr(autopilot, "update_item", lambda s, i, **f: updates.append((i, f)))
    st = FakeStore()
    st.put("videos", "done-x1.json", json.dumps(dict({"id": "x1", "start": "2026-11-30", "out_rel": "output/c/x1",
                                                      "file": "reel.mp4"}, **marker)).encode())
    assert runner.merge_helper(st, log=lambda m: None) == 1
    return updates[0][1]


def test_the_cloud_clears_the_headline_the_pc_dropped_with_the_old_topic(monkeypatch):
    f = _merge(monkeypatch, {"topic": "Why 1967 changed film endings", "news": None, "fresh_at": None, "why": "w"})
    assert f["topic"] == "Why 1967 changed film endings" and f["news"] is None and f["fresh_at"] is None


def test_a_marker_from_older_pc_code_leaves_the_plans_headline_alone(monkeypatch):
    f = _merge(monkeypatch, {"topic": "Same topic", "angle": "a"})
    assert f["topic"] == "Same topic" and "news" not in f and "fresh_at" not in f


# ------------------------------------------------------------------ a franchise TOPIC gets its remake (a new video)
def _approved(monkeypatch, topic: str, redos: int = 1):
    calls = {}
    monkeypatch.setattr(autopilot, "update_item", lambda start, iid, **kw: calls.update(kw) or kw)
    monkeypatch.setattr(autopilot, "_channel", lambda cid: {"id": cid, "type": "story"})
    monkeypatch.setattr("engine.core.ledger.event", lambda *a, **k: None)
    monkeypatch.setattr("engine.telegram_bot.notify", lambda t: True)
    return {"id": "1206_0500_ending_decoded_short", "channel": "ending_decoded", "gate_redos": redos,
            "topic": topic}, calls


def test_an_approved_video_on_a_franchise_topic_is_remade_after_its_remake_was_used(monkeypatch):
    it, calls = _approved(monkeypatch, TOPIC)                       # config/gates.yaml: auto_redo_max 1, used
    res = "upload failed: 🛑 blocked: names a protected franchise/character: mysterio, spider-verse"
    assert autopilot._redo_if_blocked("2026-11-30", it, res, log=lambda *a: None)
    assert calls["status"] == "redo" and calls["gate_redos"] == 2


def test_a_clean_topic_out_of_remakes_is_still_set_aside(monkeypatch):
    it, calls = _approved(monkeypatch, "Why 1967 changed film endings")   # the writer named it, not the topic
    res = "upload failed: 🛑 blocked: names a protected franchise/character: star wars"
    assert autopilot._redo_if_blocked("2026-11-30", it, res, log=lambda *a: None)
    assert calls["status"] == "missed"


def _held(monkeypatch, topic: str, probs: list[str]):
    import engine.clip_gate as clip_gate
    import engine.content_gate as content_gate
    store, calls = {}, {}
    monkeypatch.setattr(autopilot, "_load", lambda: json.loads(json.dumps(store.get("s", {}))))
    monkeypatch.setattr(autopilot, "_save", lambda s: store.__setitem__("s", s))
    monkeypatch.setattr(autopilot, "_with_local_media", lambda start, it: it)
    monkeypatch.setattr(autopilot, "_channel", lambda cid: {"id": cid, "type": "story"})
    monkeypatch.setattr(autopilot, "update_item", lambda start, iid, **kw: calls.update(kw) or kw)
    monkeypatch.setattr("engine.core.ledger.event", lambda *a, **k: None)
    monkeypatch.setattr(clip_gate, "verify", lambda it, brain_fn=None, **k: [])
    monkeypatch.setattr(content_gate, "base_problems", lambda it, brain_fn=None, **k: list(probs))
    it = {"id": "1206_0500_ending_decoded_short", "channel": "ending_decoded", "channel_name": "Ending Decoded",
          "status": "made", "gate_redos": 1, "topic": topic}
    return autopilot._campaign_held("2026-11-30", it, log=lambda *a: None), calls


def test_a_held_video_on_a_franchise_topic_goes_back_for_a_new_topic(monkeypatch):
    held, calls = _held(monkeypatch, TOPIC, ["names a protected franchise/character: mysterio, spider-man"])
    assert held is True and calls["status"] == "redo" and calls["gate_redos"] == 2


def test_a_held_video_out_of_remakes_for_other_findings_waits_for_the_owner(monkeypatch):
    held, calls = _held(monkeypatch, "Why 1967 changed film endings",
                        ["names a protected franchise/character: star wars"])
    assert held is True and "status" not in calls
    held, calls = _held(monkeypatch, TOPIC, ["quality: score 78/100 (needs 85.0)"])   # a franchise topic, but the
    assert held is True and "status" not in calls                                    # finding is not the franchise
