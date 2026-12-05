"""S6 5 Dec (the day's weakest channel without a running test): Picture Abhi Baaki Hai's best Short gave 3 true facts
about a show millions watch ('Panchayat Season 5 | 3 राज़', 95 views); box office, budgets and industry debates got
2-34. Its topics follow new format notes in the week planner, the one-time re-plan and the morning trend switch."""
import json
from datetime import timedelta

import yaml

from engine import autopilot, fresh_topics, weekly
from engine.config import CONFIG_DIR, channel


def test_the_channel_has_format_notes_written_as_rules():
    ch = channel("picture_abhi_baaki_hai")
    st = ch["topic_style"]
    assert "3 real, documented facts" in st and "never invent" in st and "No box-office comparisons" in st
    assert "2026" not in st and "Dec" not in st and "Nov" not in st                # rules, never dated history
    assert len(ch["topic_hints"]) == 3 and all("3" in h for h in ch["topic_hints"])
    assert ch.get("news_trends") is not False                                    # the morning news switch stays


def test_it_is_measured_and_its_planned_topics_are_picked_again():
    exp = yaml.safe_load((CONFIG_DIR / "experiments.yaml").read_text(encoding="utf-8"))["manual"]
    e = next(x for x in exp if x["id"] == "pabh_famous_shows")
    assert e["channel"] == "picture_abhi_baaki_hai" and e["kind"] == "topics"
    req = yaml.safe_load((CONFIG_DIR / "replan.yaml").read_text(encoding="utf-8"))["requests"]
    assert any(r.get("channels") == ["picture_abhi_baaki_hai"] and "pabh" in r["id"] for r in req)
    assert len({r["id"] for r in req}) == len(req)                               # each request runs once, by id


def test_the_morning_switch_reads_the_format_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(weekly, "WEEKS_DIR", tmp_path / "weeks")
    now = autopilot._now()
    start = (now.date() - timedelta(days=now.weekday())).isoformat()
    (tmp_path / "weeks" / start).mkdir(parents=True)
    item = {"id": "P1", "channel": "picture_abhi_baaki_hai", "kind": "short", "status": "planned",
            "topic": "Panchayat ka asli Phulera gaon", "publish_at": (now + timedelta(hours=5)).isoformat()}
    (tmp_path / "weeks" / start / "plan.json").write_text(json.dumps({"start": start, "items": [item]}),
                                                          encoding="utf-8")
    prompts = []

    class Brain:
        def ask_json(self, task, prompt, **k):
            prompts.append(prompt)
            return {"decision": "keep"}, None
    fresh_topics.freshen_due(Brain(), hints={"picture_abhi_baaki_hai": ["Box office: film X crosses ₹500 crore"]},
                             log=lambda *a: None)
    assert prompts and "Channel format notes:" in prompts[0] and "No box-office comparisons" in prompts[0]
