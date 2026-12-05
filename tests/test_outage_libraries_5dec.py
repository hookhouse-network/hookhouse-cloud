"""5 Dec: with every AI picture source used up (the PC's daily cap hit by 07:05, Cloudflare refusing after its reset),
the PC skipped every story Short until midnight and sat idle. Channels whose stories fill most shots from free photo
libraries still make their Shorts on the PC; the picture stop guards them, and an item stopped that way today waits
for the pictures to come back."""
import json
import time
from datetime import timedelta

from engine import autopilot, storyboard
from engine.cloud import runner


def _window(monkeypatch, tmp_path, blocked=True):
    soon = (autopilot._now() + timedelta(hours=2)).isoformat()

    def item(iid, ch, kind="short"):
        return {"id": iid, "channel": ch, "kind": kind, "status": "planned", "publish_at": soon}
    window = [("w", item("1206_0500_wild_instinct_short", "wild_instinct")),
              ("w", item("1206_0500_cosmos_unboxed_short", "cosmos_unboxed")),
              ("w", item("1205_1900_itihaas_ke_raaz_long", "itihaas_ke_raaz", "long"))]
    monkeypatch.setattr(autopilot, "items", lambda *a, **k: window)
    monkeypatch.setattr(autopilot, "_connected", lambda cid: {"youtube": True, "meta": True})
    monkeypatch.setattr(runner, "_story_paused", lambda it: False)
    monkeypatch.setattr(storyboard, "images_blocked", lambda: blocked)
    monkeypatch.setattr(runner, "PC_FAILS", tmp_path / "make_fails.json")
    monkeypatch.setattr(runner, "_outage_ok", lambda ch: ch == "wild_instinct")


def test_a_library_channels_short_is_still_made_on_the_pc_when_ai_pictures_are_out(monkeypatch, tmp_path):
    _window(monkeypatch, tmp_path)
    due = {it["id"] for _s, it in runner._due_to_make(None, set(), outage_ok=True)}
    assert due == {"1206_0500_wild_instinct_short"}             # the drawn channels and the long still wait
    cloud = {it["id"] for _s, it in runner._due_to_make(None, set())}
    assert cloud == set()                                         # the cloud's own render never does this


def test_with_pictures_everything_is_due_as_before(monkeypatch, tmp_path):
    _window(monkeypatch, tmp_path, blocked=False)
    due = {it["id"] for _s, it in runner._due_to_make(None, set(), outage_ok=True)}
    assert due == {"1206_0500_wild_instinct_short", "1206_0500_cosmos_unboxed_short", "1205_1900_itihaas_ke_raaz_long"}


def test_a_short_stopped_for_word_cards_today_waits_for_the_pictures(monkeypatch, tmp_path):
    _window(monkeypatch, tmp_path)
    (tmp_path / "make_fails.json").write_text(json.dumps({"1206_0500_wild_instinct_short": {
        "n": 0, "day": time.strftime("%Y-%m-%d"), "until": time.time() - 60,
        "error": "NoPictures: 5/12 shots would be word cards (the gate allows 20%): free picture limit reached"}}))
    assert runner._due_to_make(None, set(), outage_ok=True) == []
    monkeypatch.setattr(storyboard, "images_blocked", lambda: False)   # pictures back: its kept script is made
    assert "1206_0500_wild_instinct_short" in {it["id"] for _s, it in runner._due_to_make(None, set(), outage_ok=True)}


def test_the_setting_names_the_library_channels():
    from engine.config import settings
    chans = settings().get("outage_library_channels") or []
    assert "wild_instinct" in chans and "itihaas_ke_raaz" not in chans and "cosmos_unboxed" not in chans
    assert runner._outage_ok("wild_instinct") and not runner._outage_ok("clutch_tales")
