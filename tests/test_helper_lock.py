"""17 Nov: two PC helpers ran at once (start-up + manual); only one may run."""
from engine.cloud import runner


def test_only_one_helper(monkeypatch):
    monkeypatch.setattr(runner, "_HELPER_LOCK", [])
    assert runner._one_helper(port=47699)
    assert not runner._one_helper(port=47699)
    for s in runner._HELPER_LOCK:
        s.close()


def test_upload_retries_when_another_writer_slipped_in():
    from engine.cloud.store import Store

    class R:
        def __init__(self, code, text=""):
            self.status_code, self.text = code, text

        def json(self):
            return {"ok": True, "id": 7}
    calls = []

    class S:
        def post(self, *a, **k):
            calls.append(k["params"]["name"])
            return R(422, '{"code":"already_exists"}') if len(calls) == 1 else R(201)

        def patch(self, url, json=None, **k):           # 11 Dec: uploads go up under a temporary name, then renamed
            calls.append(("rename", json["name"]))
            return R(200)
    st = Store.__new__(Store)
    st.s, st.repo, st.h = S(), "o/r", {}
    st.release = lambda tag: {"id": 1}
    st.assets = lambda tag, raw=False: {}
    st.delete = lambda tag, name: None
    assert st.put("media", "x.json", b"{}") == {"ok": True, "id": 7}
    assert len(calls) == 3 and calls[0] != calls[1] and calls[2] == ("rename", "x.json")
