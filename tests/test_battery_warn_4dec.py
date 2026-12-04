"""4 Dec: the laptop went flat on its battery at 02:13 on 1 Dec and stayed off for 3 days. The PC now warns the owner
once per drain while there is still time to plug in; the 'helper is off' alert no longer points at the full helper."""
from engine import watchdog
from engine.cloud import pc_outbox


def test_warns_once_per_drain(monkeypatch):
    monkeypatch.setattr(pc_outbox, "_battery_warned", [False])
    sent = []
    assert not pc_outbox.battery_warn((True, 55), send=sent.append, log=lambda *_: None)    # plenty left
    assert pc_outbox.battery_warn((True, 28), send=sent.append, log=lambda *_: None)
    assert not pc_outbox.battery_warn((True, 20), send=sent.append, log=lambda *_: None)    # said once
    assert len(sent) == 1 and "28%" in sent[0] and "charger" in sent[0]
    assert not pc_outbox.battery_warn((False, 21), send=sent.append, log=lambda *_: None)   # charger back
    assert pc_outbox.battery_warn((True, 25), send=sent.append, log=lambda *_: None)        # a new drain
    assert len(sent) == 2


def test_unknown_power_state_says_nothing(monkeypatch):
    monkeypatch.setattr(pc_outbox, "_battery_warned", [False])
    sent = []
    from engine.media import local_sd
    monkeypatch.setattr(local_sd, "battery", lambda: None)
    assert not pc_outbox.battery_warn(send=sent.append, log=lambda *_: None) and not sent


def test_helper_off_alert_never_points_at_the_full_helper(monkeypatch):
    class S:
        def get(self, *_a):
            return None
    monkeypatch.setattr(watchdog, "_load", lambda: {})
    monkeypatch.setattr(watchdog, "_campaigns_waiting", lambda now: {})
    monkeypatch.setattr(watchdog, "_videos", lambda now: {})
    text = watchdog.problems(S())["helper"]
    assert "helper.cmd" not in text and "charger" in text
    assert "open the lid" in text                       # 5 Dec: a closed lid put the PC to sleep (4 Dec 20:15-20:53)
