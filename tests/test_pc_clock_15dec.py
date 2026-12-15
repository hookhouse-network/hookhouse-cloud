"""15 Dec: the PC clock was 6 h 41 min slow for days and nothing noticed. The helper compares it with GitHub's clock
and puts a plain-words alert on its heartbeat (the cloud watchdog tells the owner)."""
import time
from email.utils import formatdate

from engine.cloud import pc_outbox


def test_skew_is_read_from_githubs_date_header():
    ahead = formatdate(time.time() + 3 * 3600, usegmt=True)       # GitHub's clock 3 h ahead = this PC 3 h slow
    assert -3 * 3600 - 5 < pc_outbox.clock_skew_s(head=lambda: ahead) < -3 * 3600 + 5


def test_offline_is_unknown_never_an_alarm(monkeypatch):
    def boom():
        raise OSError("offline")
    assert pc_outbox.clock_skew_s(head=boom) is None
    monkeypatch.setattr(pc_outbox, "clock_skew_s", lambda head=None: None)
    monkeypatch.setattr(pc_outbox, "pending", lambda: [])
    monkeypatch.setattr(pc_outbox, "_clock_at", [0.0])
    pc_outbox._clock_alert.clear()
    assert pc_outbox.clock_check(print) is None and "clock" not in pc_outbox.alerts()
    assert pc_outbox.clock_check(print) is None                    # asked again only after an hour


def test_a_wrong_clock_becomes_an_owner_alert_and_clears_when_fixed(monkeypatch):
    monkeypatch.setattr(pc_outbox, "pending", lambda: [])
    pc_outbox._clock_alert.clear()
    logs = []
    pc_outbox.clock_check(logs.append, skew=-(6 * 3600 + 41 * 60))
    alert = pc_outbox.alerts().get("clock", "")
    assert "6 h 41 min slow" in alert and "Set time automatically" in alert
    assert any("6 h 41 min slow" in m for m in logs)
    pc_outbox.clock_check(logs.append, skew=30)                    # synced again
    assert "clock" not in pc_outbox.alerts()
    pc_outbox.clock_check(logs.append, skew=-300)                  # 5 min: not worth an alert
    assert "clock" not in pc_outbox.alerts()


def test_the_helper_checks_the_clock_every_round():
    import inspect
    from engine.cloud import runner
    assert "pc_outbox.clock_check(log)" in inspect.getsource(runner.helper)
