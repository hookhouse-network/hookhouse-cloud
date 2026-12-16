"""15 Dec: 17 finished Shorts were parked 6 days out (21-22 Dec) because every slot up to the end of the plan was held
by an idea that was mostly never made. A parked finished Short now swaps slots with the soonest unmade idea."""
import json
from datetime import timedelta

import pytest

from engine import autopilot, weekly


@pytest.fixture
def plan(tmp_path, monkeypatch):
    monkeypatch.setattr(weekly, "WEEKS_DIR", tmp_path / "weeks")
    monkeypatch.setattr(autopilot, "STATE", tmp_path / "autopilot.json")
    now = autopilot._now()

    def at(h):
        return (now + timedelta(hours=h)).isoformat()

    def item(i, status, h, channel="brain_snack", **k):
        return {"id": i, "channel": channel, "channel_name": channel, "kind": "short", "status": status,
                "publish_at": at(h), **k}
    items = [
        item("made1", "made", 150, made_by="pc"),                   # parked 6 days out
        item("made2", "made", 160, made_by="pc"),
        item("soon", "planned", 0.5),                              # too close: no time to ask and upload
        item("claimed", "planned", 3),                             # the PC is making it
        item("idea1", "planned", 5),
        item("picked", "planned", 6, owner_pick=True),             # the owner chose it for this slot
        item("idea2", "planned", 9),
        item("other", "planned", 2, channel="clutch_tales"),       # another channel's slot
        item("near", "made", 12),                                  # finished and already close: stays
    ]
    (tmp_path / "weeks" / "2099-01-05").mkdir(parents=True)
    (tmp_path / "weeks" / "2099-01-05" / "plan.json").write_text(json.dumps({"start": "2099-01-05", "items": items}))
    return at


def _slots():
    return {x["id"]: x["publish_at"] for x in weekly.load_plan("2099-01-05")["items"]}


def test_parked_finished_shorts_take_the_soonest_free_idea_slots(plan):
    before = _slots()
    logs = []
    assert autopilot._pull_forward(logs.append, claimed={"claimed"}) == 2
    after = _slots()
    assert after["made1"] == before["idea1"] and after["idea1"] == before["made1"]
    assert after["made2"] == before["idea2"] and after["idea2"] == before["made2"]
    for k in ("soon", "claimed", "picked", "other", "near"):
        assert after[k] == before[k]
    assert any("Pulled finished made1 forward" in m for m in logs)
    assert autopilot._pull_forward(logs.append, claimed={"claimed"}) == 0          # nothing parked any more


def test_videos_held_by_the_gates_stay_parked(plan):
    """16 Dec: a held video can't post; pulling it forward only pushed a makeable idea a week out."""
    autopilot.STATE.write_text(json.dumps({"gate_held": {"made1": {"problems": ["quality: score 78/100"], "at": 1}}}))
    before = _slots()
    logs = []
    assert autopilot._pull_forward(logs.append, claimed={"claimed"}) == 1
    after = _slots()
    assert after["made1"] == before["made1"]
    assert after["made2"] == before["idea1"] and after["idea1"] == before["made2"]   # the ready one goes first
    assert not any("made1" in m for m in logs)


def test_unknown_claims_move_nothing(plan, monkeypatch):
    monkeypatch.setattr(autopilot, "_pc_claimed", lambda: None)
    before = _slots()
    assert autopilot._pull_forward(print) == 0 and _slots() == before


def test_the_missed_slot_step_pulls_forward_first(plan, monkeypatch):
    monkeypatch.setattr(autopilot, "_pc_claimed", lambda: set())
    from engine import telegram_bot as tb
    monkeypatch.setattr(tb, "notify", lambda t: True)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    before = _slots()
    autopilot._missed(print)
    assert _slots()["made1"] == before["claimed"]                 # no claims known as taken: the soonest idea
