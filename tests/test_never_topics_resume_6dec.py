"""6 Dec: a topic's rules were checked only when it was picked. Money Cheat Codes resumed a script kept for 17 h,
'OpenAI's revenue shortfall sends AI chip stocks into a freefall', from before its 'no stock moves' rule (topic_avoid),
and made it; and when make_item replaced a franchise topic after resuming a kept script, the old topic's script still
went to the writer. The morning news pick also gave Money a 'C3.ai shares fall 34%' headline (its avoid list never ran
there, and 'fall' was missing from it)."""
import pytest

from engine import autopilot, news_topics, weekly

MONEY = {"id": "money_cheat_codes", "name": "Money Cheat Codes", "type": "story"}
STOCKS = {"id": "1207_0630_money_cheat_codes_short", "channel": "money_cheat_codes", "kind": "short",
          "status": "planned", "topic": "OpenAI's revenue shortfall sends AI chip stocks into a freefall",
          "angle": "follow the checks"}
SCRIPT = {"title": "OpenAI Revenue Worries Rattle Tech", "beats": [{"narration": "a", "see": "x", "_prompt": "chips"}],
          "_fact_check": {"ok": True}}


def test_a_topic_that_can_never_be_made_says_why():
    assert "OpenAI" in weekly.topic_blocked(STOCKS, MONEY)
    assert "stocks" in weekly.topic_blocked(dict(STOCKS, topic="Toy stocks go into a freefall"), MONEY)
    assert "protected franchise" in weekly.topic_blocked({"topic": "Spider‑Verse teaser decoded"}, MONEY)
    assert weekly.topic_blocked({"topic": "How Costco makes money on a $1.50 hot dog"}, MONEY) == ""
    assert "shares fall" in weekly.topic_blocked({"topic": "A toy maker's shares fall 34% on its forecast"}, MONEY)
    assert weekly.topic_blocked({"topic": "C3.ai opens a new office"}, MONEY)


@pytest.fixture
def maker(monkeypatch):
    from engine import config, story
    monkeypatch.setattr(config, "channel", lambda cid: dict(MONEY, id=cid))
    monkeypatch.setattr(weekly, "clip_slot", lambda ch, it: False)
    monkeypatch.setattr(weekly, "story_paused", lambda ch: None)
    swaps = []
    monkeypatch.setattr(weekly, "_refresh_topic", lambda plan, it, ch, brain, memory=None, log=print:
                        swaps.append(it["topic"]) or it.update(topic="How Costco makes money on a $1.50 hot dog",
                                                               refreshed=True))
    calls = []

    def make(brain, ch, topic=None, fmt="short", script=None, memory=None, log=print, on_script=None, bank=None,
             saga=None):
        calls.append({"topic": topic, "script": script})
        raise StopIteration                                     # stop before rendering
    monkeypatch.setattr(story, "make", make)
    return calls, swaps


def _make(item):
    try:
        weekly.make_item({"items": [item]}, item, brain=object(), log=lambda *a: None)
    except StopIteration:
        pass


def test_a_kept_script_on_a_topic_the_channel_avoids_is_dropped_and_the_topic_replaced(maker):
    calls, swaps = maker
    weekly.save_checkpoint(dict(STOCKS), SCRIPT)
    item = dict(STOCKS)
    _make(item)
    assert swaps == [STOCKS["topic"]] and calls[0]["script"] is None
    assert calls[0]["topic"].startswith("How Costco makes money") and weekly.checkpoint(STOCKS) is None


def test_a_franchise_swap_after_a_resume_never_writes_from_the_old_script(maker):
    calls, swaps = maker
    spider = dict(STOCKS, channel="ending_decoded", topic="Spider‑Man: Beyond the Spider‑Verse decoded",
                  angle="the one frame")
    weekly.save_checkpoint(dict(spider), dict(SCRIPT, title="Spider-Verse Mysterio Clue"))
    item = dict(spider)
    _make(item)
    assert swaps and calls[0]["script"] is None and not calls[0]["topic"].startswith("Spider")


def test_a_makeable_kept_script_is_still_resumed(maker):
    calls, swaps = maker
    ok = dict(STOCKS, topic="How Costco makes money on a $1.50 hot dog", angle="the loss leader")
    weekly.save_checkpoint(dict(ok), SCRIPT)
    item = dict(ok)
    _make(item)
    assert swaps == [] and calls[0]["script"] == SCRIPT


def test_the_planned_topic_is_never_offered_back_when_the_channel_avoids_it(monkeypatch):
    seen = {}
    monkeypatch.setattr("engine.trends.trend_hints", lambda brain, log=print: {"money_cheat_codes": ["Trending: X"]})
    monkeypatch.setattr(weekly, "pick_topics", lambda brain, ch, n, memory=None, hints=None, taken=None, log=print:
                        seen.update(hints=hints) or [{"topic": "How Costco makes money on a $1.50 hot dog"}])
    item = dict(STOCKS)
    weekly._refresh_topic({"items": [item]}, item, MONEY, brain=object(), log=lambda *a: None)
    assert not any("PLANNED EARLIER" in h for h in seen["hints"]) and item["topic"].startswith("How Costco")


def test_a_news_pick_whose_headline_the_channel_avoids_keeps_the_planned_topic(monkeypatch):
    updates = []
    monkeypatch.setattr(news_topics, "FEEDS", {"money_cheat_codes": [("q", "en-US", "US", "en")]})
    monkeypatch.setattr(news_topics, "due_items", lambda cid, now=None: [("2026-11-30", {
        "id": "x", "channel": "money_cheat_codes", "kind": "short", "status": "planned", "topic": "planned"})])
    headline = "C3.ai shares fall 34% after the company pulls its full-year revenue forecast"
    monkeypatch.setattr(news_topics, "headlines", lambda cid, session=None: [{"title": headline, "source": ""}])
    monkeypatch.setattr("engine.config.channel", lambda cid: dict(MONEY, market="US"))
    monkeypatch.setattr(weekly, "past_topics", lambda cid, limit=25: [])
    monkeypatch.setattr(autopilot, "update_item", lambda s, iid, **f: updates.append(f) or {})

    class Brain:
        def ask_json(self, task, prompt, temperature=0.4):
            return {"topic": "Why AI companies miss their forecasts", "angle": "a", "why": "w",
                    "headline": headline}, None
    assert news_topics.refresh(brain=Brain(), log=lambda *a: None) == 0 and updates == []


# ------------------------------------------------------------------ a headline left by a later switch is not passed on
def test_a_headline_whose_topic_was_switched_away_is_not_given_to_the_writer():
    stale = {"topic": "The Hidden Cost of DoorDash's Data Leaks", "news": "C3.ai shares fall 34% on its forecast",
             "fresh_at": 1.0, "why": "DoorDash is trending today", "now_hook": "DoorDash is trending today"}
    assert weekly.current_news(stale) == "" and "C3.ai" not in weekly.now_line(stale)
    assert weekly.why_now(stale) == "DoorDash is trending today"
    picked_after = dict(stale, now_hook="in the news: C3.ai shares fall 34% on its forecast")   # the pick came last
    assert weekly.current_news(picked_after).startswith("C3.ai")
    plain = {"topic": "Costco's fee", "news": "Costco raises its fee", "now_hook": "in the news: Costco raises its fee"}
    assert weekly.current_news(plain) == "Costco raises its fee" and "Costco raises its fee" in weekly.now_line(plain)
