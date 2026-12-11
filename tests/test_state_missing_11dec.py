"""11 Dec: the heal pull failed with "download state.bin: 404" (the bundle was being replaced: delete, then upload).
A reader now lists the assets again on a 404, and a run never takes a missing bundle for a first run while a backup
or snapshot exists (its save would have replaced the whole memory with an empty checkout)."""
import pytest

from engine.cloud import state, store


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("STATE_KEY", state.new_key())


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    waits = []
    monkeypatch.setattr(store.time, "sleep", waits.append)
    monkeypatch.setattr(state.time, "sleep", waits.append)
    return waits


class Resp:
    def __init__(self, code, body=None, content=b"data"):
        self.status_code, self._body, self.text, self.content = code, body, "", content

    def json(self):
        return self._body


class Session:
    def __init__(self, answers):
        self.answers, self.urls = list(answers), []

    def get(self, url, **kw):
        self.urls.append(url)
        return self.answers.pop(0)


def _store(answers):
    return store.Store(session=Session(answers), repository="o/r", gh_token="t")


def test_a_replaced_asset_is_listed_again_and_read(no_wait):
    st = _store([Resp(200, {"id": 1}),
                 Resp(200, [{"name": "state.bin", "id": 9}]), Resp(404),                  # old copy just deleted
                 Resp(200, [{"name": "state.bin", "id": 10}]), Resp(200, content=b"new")])
    assert st.get("state", "state.bin") == b"new"
    assert no_wait == [store.GONE_WAIT_S[0]] and st.s.urls[-1].endswith("/assets/10")


def test_a_replaced_asset_gone_while_uploading_reads_as_missing(no_wait):
    st = _store([Resp(200, {"id": 1}), Resp(200, [{"name": "state.bin", "id": 9}]), Resp(404), Resp(200, [])])
    assert st.get("state", "state.bin") is None


def test_a_lasting_404_still_raises(no_wait):
    answers = [Resp(200, {"id": 1})]
    for _ in range(len(store.GONE_WAIT_S) + 1):
        answers += [Resp(200, [{"name": "state.bin", "id": 9}]), Resp(404)]
    with pytest.raises(store.StoreError, match="download state.bin: 404"):
        _store(answers).get("state", "state.bin")


def test_other_refusals_are_not_asked_again(no_wait):
    st = _store([Resp(200, {"id": 1}), Resp(200, [{"name": "state.bin", "id": 9}]), Resp(403)])
    with pytest.raises(store.StoreError, match="403"):
        st.get("state", "state.bin")
    assert no_wait == []


class FakeStore:
    def __init__(self, files=None, late=None):
        self.files = dict(files or {})
        self.late = late                       # (name, bytes) that appears after the first wait
        self.reads = []

    def assets(self, tag):
        return {n: {"name": n, "updated_at": f"2026-12-{10 if n == 'state.wed.bin' else 5:02d}T00:00:00Z"}
                for (t, n) in self.files if t == tag}

    def get(self, tag, name):
        self.reads.append(name)
        return self.files.get((tag, name))


def _bundle(tmp_path, text):
    src = tmp_path / f"src_{text}"
    (src / "data").mkdir(parents=True)
    (src / "data" / "system.db").write_bytes(text.encode())
    return state.pack(src)


def test_first_run_is_still_zero(tmp_path, key, no_wait):
    assert state.pull(FakeStore(), tmp_path / "out", log=lambda *a: None) == 0 and no_wait == []


def test_bundle_uploading_is_waited_for(tmp_path, key, no_wait):
    st = FakeStore({("state", "state.prev.bin"): _bundle(tmp_path, "old")})
    good = _bundle(tmp_path, "new")

    def sleep(s):
        no_wait.append(s)
        st.files[("state", "state.bin")] = good
    state.time.sleep = sleep
    out = tmp_path / "out"
    assert state.pull(st, out, log=lambda *a: None) >= 1
    assert (out / "data" / "system.db").read_bytes() == b"new" and no_wait == [state.MISSING_WAIT_S[0]]


def test_missing_bundle_restores_from_the_backup(tmp_path, key, no_wait):
    st = FakeStore({("state", "state.prev.bin"): _bundle(tmp_path, "prev"),
                    ("state", "state.wed.bin"): _bundle(tmp_path, "wed")})
    logs, out = [], tmp_path / "out"
    assert state.pull(st, out, log=logs.append) >= 1
    assert (out / "data" / "system.db").read_bytes() == b"prev"
    assert any("restored from state.prev.bin" in m for m in logs)
    assert no_wait == list(state.MISSING_WAIT_S)


def test_no_backup_falls_to_the_newest_snapshot(tmp_path, key, no_wait):
    st = FakeStore({("state", "state.mon.bin"): _bundle(tmp_path, "mon"),
                    ("state", "state.wed.bin"): _bundle(tmp_path, "wed")})
    out = tmp_path / "out"
    assert state.pull(st, out, log=lambda *a: None) >= 1
    assert (out / "data" / "system.db").read_bytes() == b"wed"


def test_unreadable_backups_stop_the_run_instead_of_an_empty_memory(tmp_path, key, no_wait):
    st = FakeStore({("state", "state.prev.bin"): None})
    st.assets = lambda tag: {"state.prev.bin": {"name": "state.prev.bin"}}
    with pytest.raises(RuntimeError, match="not starting from an empty memory"):
        state.pull(st, tmp_path / "out", log=lambda *a: None)
