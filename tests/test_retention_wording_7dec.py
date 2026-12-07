"""7 Dec: YouTube's watch ratio counts replays, so a looping Short's hold passes 100%; the reviews said '135% still
watching at 3 s' (more viewers than views). Above 100% the line now says what it means."""
from engine import retention


def test_a_hold_above_100_percent_is_worded_as_replays():
    a = {"hook_hold": 1.35, "drops": [(12.0, 0.07)], "spikes": [], "rel_perf": 0.6}
    text = retention.lesson("Watch 104 tiles swap into a rainbow", "short", a)
    assert "135% watch ratio at 3 s (above 100%: replays outnumber the viewers who left)" in text
    assert "still watching" not in text and "lost 7% at 0:12" in text


def test_a_normal_hold_keeps_the_plain_words():
    assert retention.hold_text(0.82, 3) == "82% still watching at 3 s"
    assert retention.hold_text(1.0, 3) == "100% still watching at 3 s"


def test_the_channel_summary_uses_the_same_words(monkeypatch):
    monkeypatch.setattr(retention, "summary", lambda conn, ch: {"short": {"videos": 5, "hook_hold": 1.18,
                                                                          "drop_at": None}})
    assert retention.report_lines(None, ["brain_snack"]) == [
        "brain_snack:  RETENTION short: 118% watch ratio at 3 s (above 100%: replays outnumber the viewers who left) "
        "(median of 5)"]
