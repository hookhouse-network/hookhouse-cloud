"""11 Dec: GitHub answered a memory save with a 500 after the old state.bin was deleted; the half upload stayed listed
as "starter" and every run failed for a day on "download state.bin: 404". Saves now upload under a temporary name
and swap it in; unfinished assets are never read; the posts of a run that lost its save come back from the shared
ledger so they are never made twice."""
import json
import sqlite3

import pytest

from engine.cloud import reconcile, store


class Resp:
    def __init__(self, code, body=None, text=""):
        self.status_code, self._body, self.text, self.content = code, body, text, b"x"

    def json(self):
        return self._body


class GH:
    """A tiny GitHub release: assets by id with name and state."""

    def __init__(self, assets=None, upload_code=201):
        self.assets = dict(assets or {})          # id -> {"name", "state"}
        self.next_id, self.upload_code, self.calls = 100, upload_code, []

    def _list(self):
        return [{"id": i, "name": a["name"], "state": a["state"]} for i, a in self.assets.items()]

    def get(self, url, **kw):
        self.calls.append(("GET", url))
        if "/releases/tags/" in url:
            return Resp(200, {"id": 1})
        if url.endswith("/assets"):
            return Resp(200, self._list())
        return Resp(404)

    def post(self, url, params=None, **kw):
        self.calls.append(("POST", params["name"]))
        self.next_id += 1
        self.assets[self.next_id] = {"name": params["name"],
                                     "state": "uploaded" if self.upload_code == 201 else "starter"}
        return Resp(self.upload_code, {"id": self.next_id, "name": params["name"]}, text="")

    def delete(self, url, **kw):
        i = int(url.rsplit("/", 1)[1])
        self.calls.append(("DELETE", self.assets.get(i, {}).get("name")))
        self.assets.pop(i, None)
        return Resp(204)

    def patch(self, url, json=None, **kw):
        i = int(url.rsplit("/", 1)[1])
        self.calls.append(("PATCH", json["name"]))
        if any(a["name"] == json["name"] for k, a in self.assets.items() if k != i):
            return Resp(422, text="already_exists")
        self.assets[i]["name"] = json["name"]
        return Resp(200, {"id": i, "name": json["name"]})


def _store(gh):
    return store.Store(session=gh, repository="o/r", gh_token="t")


def test_a_half_upload_is_not_listed_and_reads_as_missing():
    gh = GH({9: {"name": "state.bin", "state": "starter"}, 8: {"name": "state.prev.bin", "state": "uploaded"}})
    st = _store(gh)
    assert set(st.assets("state")) == {"state.prev.bin"}
    assert st.get("state", "state.bin") is None
    assert set(st.assets("state", raw=True)) == {"state.bin", "state.prev.bin"}


def test_save_uploads_first_then_swaps_the_name_in():
    gh = GH({9: {"name": "state.bin", "state": "uploaded"}})
    out = _store(gh).put("state", "state.bin", b"new")
    names = [a["name"] for a in gh.assets.values()]
    assert names == ["state.bin"] and out["id"] == 101
    kinds = [c[0] for c in gh.calls if c[0] != "GET"]
    assert kinds == ["POST", "DELETE", "PATCH"]                 # the old copy goes only after the new one is up
    assert gh.calls[[c[0] for c in gh.calls].index("POST")][1].startswith(store.TMP)


def test_a_failed_upload_keeps_the_good_copy():
    gh = GH({9: {"name": "state.bin", "state": "uploaded"}}, upload_code=500)
    with pytest.raises(store.StoreError, match="upload state.bin: 500"):
        _store(gh).put("state", "state.bin", b"new")
    assert [a["name"] for a in gh.assets.values()] == ["state.bin"]      # the half upload was removed too


def test_a_broken_starter_with_the_real_name_is_replaced():
    gh = GH({9: {"name": "state.bin", "state": "starter"}, 7: {"name": "tmp.1.state.bin", "state": "starter"}})
    _store(gh).put("state", "state.bin", b"new")
    assert [(a["name"], a["state"]) for a in gh.assets.values()] == [("state.bin", "uploaded")]


def test_temporary_copies_are_hidden_from_readers():
    gh = GH({5: {"name": "tmp.123.claim-a.json", "state": "uploaded"}, 6: {"name": "claim-a.json", "state": "uploaded"}})
    assert set(_store(gh).assets("videos")) == {"claim-a.json"}


# ---------------------------------------------------------------- reconcile from the shared ledger

class Client:
    def __init__(self, rows):
        self.rows = rows

    def configured(self):
        return True

    def call(self, payload):
        assert payload["op"] == "rows" and payload["table"] == "jobs"
        return {"rows": [r for r in self.rows if r["id"] > payload["after"]][:payload["limit"]]}


def _job(i, item, platform, state, result, updated, version="1796868687"):
    return {"id": i, "kind": "post", "key": f"post:{item}:{version}:{platform}",
            "payload": json.dumps({"item": item, "platform": platform, "channel": "clutch_tales", "version": version}),
            "state": state, "priority": 0, "attempts": 1, "max_attempts": 5, "run_after": 0, "lease_owner": None,
            "lease_until": None, "created": updated - 10, "updated": updated, "last_error": None,
            "result": json.dumps(result) if result is not None else None}


@pytest.fixture
def env(tmp_path, monkeypatch):
    from engine import publish
    from engine.core import d1, ledger
    monkeypatch.setattr(d1, "backend", lambda: "dual")
    monkeypatch.setattr(publish, "LOG", tmp_path / "publish_log.jsonl")
    led = ledger.Ledger(tmp_path / "ledger.db")
    monkeypatch.setattr(ledger, "default", lambda: led)
    return led, tmp_path / "publish_log.jsonl"


def test_lost_posts_come_back_and_are_never_posted_again(env):
    led, log_path = env
    item = "1210_2230_clutch_tales_short"
    rows = [_job(5, item, "instagram", "done", {"id": "18038592974672458"}, 2000.0),
            _job(6, item, "facebook", "done", {"id": "1138384408975577"}, 2001.0),
            _job(7, item, "threads", "queued", None, 2002.0),
            _job(8, item, "dailymotion", "done", {"skipped": "parked"}, 2003.0)]
    logs = []
    out = reconcile.from_shared(client=Client(rows), led=led, log=logs.append)
    assert out == {"jobs": 4, "posts": 2}
    from engine import publish, publish_queue
    assert set(publish.already_posted({"id": item, "made_at": "1796868687"})) == {"instagram", "facebook"}
    lines = [json.loads(x) for x in log_path.read_text(encoding="utf-8").splitlines()]
    assert {x["platform"]: x["result"] for x in lines} == {"instagram": {"media_id": "18038592974672458"},
                                                           "facebook": {"video_id": "1138384408975577"}}
    states = {j["key"].rsplit(":", 1)[1]: j["state"] for j in publish_queue.queued(item, led, version="1796868687")}
    assert states == {"instagram": "done", "facebook": "done", "threads": "queued", "dailymotion": "done"}
    assert any("2 post(s) logged" in m for m in logs)
    # the next run finds nothing newer: nothing copied, nothing logged twice
    assert reconcile.from_shared(client=Client(rows), led=led, log=logs.append) == {"jobs": 0, "posts": 0}
    assert len(log_path.read_text(encoding="utf-8").splitlines()) == 2


def test_the_memory_newer_than_the_shared_copy_wins(env):
    led, _ = env
    led.enqueue("post", "post:x:1:instagram", {"item": "x", "platform": "instagram", "version": "1"})
    local = led.jobs(kind="post")[0]
    rows = [dict(_job(local["id"], "x", "instagram", "queued", None, local["updated"] - 100, version="1"))]
    assert reconcile.from_shared(client=Client(rows), led=led, log=lambda *a: None) == {"jobs": 0, "posts": 0}


def test_a_clashing_id_is_left_alone(env):
    led, _ = env
    led.enqueue("post", "post:other:1:instagram", {"item": "other", "platform": "instagram", "version": "1"})
    mine = led.jobs(kind="post")[0]
    rows = [_job(mine["id"], "x", "facebook", "done", {"id": "1"}, mine["updated"] + 100, version="1")]
    logs = []
    assert reconcile.from_shared(client=Client(rows), led=led, log=logs.append)["jobs"] == 0
    assert any("clashes" in m for m in logs) and led.jobs(kind="post")[0]["key"] == "post:other:1:instagram"


def test_off_the_cloud_nothing_is_read(tmp_path, monkeypatch):
    from engine.core import d1

    class Never:
        def configured(self):
            raise AssertionError("the PC never reads the shared ledger here")
    monkeypatch.setattr(d1, "backend", lambda: "sqlite")
    assert reconcile.from_shared(client=Never()) == {"jobs": 0, "posts": 0}


def test_runner_reconciles_right_after_the_pull():
    import inspect
    from engine.cloud import runner
    src = inspect.getsource(runner.tick)
    assert src.index("state.pull(store)") < src.index("reconcile.from_shared") < src.index("_post_due") \
        if "_post_due" in src else src.index("state.pull(store)") < src.index("reconcile.from_shared")
    assert sqlite3  # (imported for the ledger file)
