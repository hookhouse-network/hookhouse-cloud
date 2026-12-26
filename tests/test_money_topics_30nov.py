"""S6 30 Nov (the day's weakest channel): Money Cheat Codes' topics follow its format notes (everyday money facts, how
companies make money, daily money traps; never why a stock moved) in the week planner AND the morning trend switch."""
import json
from datetime import timedelta

from engine import autopilot, fresh_topics, weekly
from engine.config import channel


def test_the_channel_has_format_notes_and_no_expired_priority_hints():
    ch = channel("money_cheat_codes")
    assert "Never explain why a stock" in ch["topic_style"] and "Wikipedia article" in ch["topic_style"]
    assert not any("PRIORITY THIS WEEK" in h for h in ch.get("topic_hints") or [])
    assert "2026" not in ch["topic_style"] and "Nov" not in ch["topic_style"]     # rules, never dated history


def test_the_morning_switch_reads_the_format_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(weekly, "WEEKS_DIR", tmp_path / "weeks")
    now = autopilot._now()
    start = (now.date() - timedelta(days=now.weekday())).isoformat()
    (tmp_path / "weeks" / start).mkdir(parents=True)
    item = {"id": "M1", "channel": "money_cheat_codes", "kind": "short", "status": "planned", "topic": "Penny cost",
            "publish_at": (now + timedelta(hours=5)).isoformat()}
    (tmp_path / "weeks" / start / "plan.json").write_text(json.dumps({"start": start, "items": [item]}),
                                                          encoding="utf-8")
    prompts = []

    class Brain:
        def ask_json(self, task, prompt, **k):
            prompts.append(prompt)
            return {"decision": "keep"}, None
    fresh_topics.freshen_due(Brain(), hints={"money_cheat_codes": ["Nvidia stock falls 8%"]}, log=lambda *a: None)
    assert prompts and "Channel format notes:" in prompts[0] and "Never explain why a stock" in prompts[0]
