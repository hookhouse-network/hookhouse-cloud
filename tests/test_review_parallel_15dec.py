"""15 Dec: the evening review's AI lessons, asked one channel after another, took 10-11 minutes and the 22:30 tick hit
its 22-minute deadline 3 times. They are asked LESSON_WORKERS at a time; a failing channel is logged and skipped."""
import threading
import time

from engine import daily_review as dr
from engine.brain.router import Usage


def test_lessons_run_side_by_side_and_a_failure_is_skipped(monkeypatch):
    live, peak, lock = [0], [0], threading.Lock()

    def fake(brain, ch, videos, said, retention):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.05)
        with lock:
            live[0] -= 1
        if ch["id"] == "bad":
            raise RuntimeError("model down")
        return {"keep": [ch["id"]]}
    monkeypatch.setattr(dr, "ai_lessons", fake)
    monkeypatch.setattr(dr, "_comments", lambda cid, since: {})
    monkeypatch.setattr(dr, "_retention", lambda cid, since: [])
    data = {("youtube", f"c{i}"): [{"views": 1}] for i in range(6)}
    data[("youtube", "bad")] = [{"views": 1}]
    data[("instagram", "empty")] = []
    logs = []
    out = dr._all_lessons(object(), data, {}, 0.0, log=logs.append)
    assert set(out) == {("youtube", f"c{i}") for i in range(6)}
    assert 1 < peak[0] <= dr.LESSON_WORKERS
    assert any("bad" in m and "model down" in m for m in logs)


def test_no_brain_asks_nothing():
    assert dr._all_lessons(None, {("youtube", "c"): [{"views": 1}]}, {}, 0.0) == {}


def test_usage_counts_survive_parallel_calls(tmp_path):
    u = Usage(tmp_path / "usage.json")
    threads = [threading.Thread(target=lambda: [u.add("review", "gemini", 10, 5) for _ in range(20)])
               for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    import json
    d = json.loads((tmp_path / "usage.json").read_text(encoding="utf-8"))
    row = next(iter(d.values()))["review|gemini"]
    assert row["calls"] == 80 and row["in"] == 800
