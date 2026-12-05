"""5 Dec: a spoke Short's description says "The full story on this channel: <hub>". Next week's plan (written before
long videos were paused on 9 channels, 4 Dec) had ~16 spoke Shorts whose hub will never be made; they would have
pointed viewers at a video that does not exist. The line now needs a posted hub or one that will still be made."""
from engine import publish
from engine.cloud import runner

SPOKE = {"id": "1209_0630_clutch_tales_short", "channel": "clutch_tales", "role": "spoke",
         "hub": "The 2014 'Mineirazo': Brazil's 7-1 World Cup Disaster"}


def test_a_paused_channels_hub_that_never_comes_is_not_mentioned(monkeypatch):
    monkeypatch.setattr(publish, "_hub_link", lambda it: "")
    monkeypatch.setattr(runner, "_long_paused", lambda cid: True)
    assert publish._hub_line(SPOKE) == ""


def test_a_posted_hub_is_linked_even_on_a_paused_channel(monkeypatch):
    monkeypatch.setattr(publish, "_hub_link", lambda it: "https://youtu.be/abc")
    monkeypatch.setattr(runner, "_long_paused", lambda cid: True)
    assert publish._hub_line(SPOKE).endswith("Disaster https://youtu.be/abc")


def test_a_hub_still_to_come_is_named_as_before(monkeypatch):
    monkeypatch.setattr(publish, "_hub_link", lambda it: "")
    monkeypatch.setattr(runner, "_long_paused", lambda cid: False)
    assert "The full story on this channel: The 2014 'Mineirazo'" in publish._hub_line(dict(SPOKE, channel="itihaas_ke_raaz"))
    assert publish._hub_line({"role": None, "hub": None}) == ""
