"""5 Dec: with no trend for the channel today, the make-time refresh only drew again from the week plan's own pools and
swapped a demand-checked topic for an unchecked one ('Tiger Woods' 2008 US Open' -> 'Kobe's 81', 'Avatar' -> 'The
Godfather', now_hook 'evergreen'). Without a fresh trend the planned topic is kept, unless the slot is over a day late
or the planned topic may not be kept (a protected franchise, a repeat)."""
import time
from datetime import datetime, timedelta

import pytest

from engine import weekly


def _item(hours_from_now=6.0):
    when = datetime.now().astimezone() + timedelta(hours=hours_from_now)
    return {"id": "1205_0500_clutch_tales_short", "channel": "clutch_tales", "kind": "short", "status": "planned",
            "topic": "Tiger Woods' 2008 US Open Victory on One Leg", "angle": "pain", "publish_at": when.isoformat()}


@pytest.fixture
def picker(monkeypatch):
    calls = []

    def pick(brain, ch, n, memory=None, hints=None, taken=None, log=print, cluster_out=None):
        calls.append(hints)
        return [{"topic": "Kobe Bryant's 81-Point Game", "angle": "a", "now_hook": "evergreen"}]
    monkeypatch.setattr(weekly, "pick_topics", pick)
    monkeypatch.setattr(weekly, "franchise_names", lambda item: [])
    return calls


def test_no_fresh_trend_keeps_the_planned_topic_without_asking(picker, monkeypatch):
    monkeypatch.setattr("engine.trends.trend_hints", lambda brain, log=print: {"other_channel": ["Trending: X"]})
    item, said = _item(), []
    weekly._refresh_topic({"items": [item]}, item, {"id": "clutch_tales", "name": "Clutch Tales"}, object(),
                          log=said.append)
    assert picker == [] and item["topic"].startswith("Tiger Woods") and item["refreshed"]
    assert "planned_topic" not in item and any("no fresh trend" in s for s in said)


def test_a_fresh_trend_is_still_offered(picker, monkeypatch):
    monkeypatch.setattr("engine.trends.trend_hints", lambda brain, log=print: {"clutch_tales": ["Trending: Purdy"]})
    item = _item()
    weekly._refresh_topic({"items": [item]}, item, {"id": "clutch_tales", "name": "Clutch Tales"}, object(),
                          log=lambda m: None)
    assert len(picker) == 1 and "Trending: Purdy" in picker[0]
    assert item["topic"].startswith("Kobe") and item["planned_topic"].startswith("Tiger Woods")


def test_a_slot_over_a_day_late_or_a_topic_that_must_go_is_replaced(picker, monkeypatch):
    monkeypatch.setattr("engine.trends.trend_hints", lambda brain, log=print: {})
    late = _item(hours_from_now=-30)
    weekly._refresh_topic({"items": [late]}, late, {"id": "clutch_tales", "name": "C"}, object(), log=lambda m: None)
    assert late["topic"].startswith("Kobe")                         # a week-old hook may be stale: pick again
    repeat = _item()
    weekly._refresh_topic({"items": [repeat]}, repeat, {"id": "clutch_tales", "name": "C"}, object(),
                          log=lambda m: None, offer_planned=False)
    assert repeat["topic"].startswith("Kobe") and len(picker) == 2


def test_days_late():
    assert not weekly._days_late({"publish_at": (datetime.now().astimezone() - timedelta(hours=20)).isoformat()})
    assert weekly._days_late({"publish_at": (datetime.now().astimezone() - timedelta(hours=26)).isoformat()})
    assert not weekly._days_late({}) and not weekly._days_late({"publish_at": "soon"})
    assert weekly._days_late({"publish_at": "2026-12-01T05:00:00+05:30"}, now=time.mktime((2026, 12, 3, 0, 0, 0, 0, 0, -1)))
