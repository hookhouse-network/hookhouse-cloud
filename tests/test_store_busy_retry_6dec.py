"""6 Dec 17:18: one GitHub 502 while listing the videos release cost the PC maker its round (and would cost a cloud run
its state pull). Reads are asked again after a busy answer; a refusal or a lasting outage still raises."""
import pytest

from engine.cloud import store


class Resp:
    def __init__(self, code, body=None):
        self.status_code, self._body, self.text, self.content = code, body, "", b"data"

    def json(self):
        return self._body


class Session:
    def __init__(self, answers):
        self.answers, self.urls = list(answers), []

    def get(self, url, **kw):
        self.urls.append(url)
        return self.answers.pop(0)


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    waits = []
    monkeypatch.setattr(store.time, "sleep", waits.append)
    return waits


def _store(answers):
    return store.Store(session=Session(answers), repository="o/r", gh_token="t")


def test_a_busy_answer_is_asked_again(no_wait):
    st = _store([Resp(200, {"id": 1}), Resp(502), Resp(200, [{"name": "claim-a.json", "id": 9}])])
    assert set(st.assets("videos")) == {"claim-a.json"}
    assert no_wait == [store.GET_RETRY_S[0]]


def test_a_lasting_outage_still_raises():
    st = _store([Resp(200, {"id": 1})] + [Resp(503)] * (len(store.GET_RETRY_S) + 1))
    with pytest.raises(store.StoreError, match="503"):
        st.assets("videos")


def test_a_refusal_is_not_asked_again(no_wait):
    # 11 Dec: a 404 now lists the assets again (an asset being replaced); see test_state_missing_11dec.py
    st = _store([Resp(200, {"id": 1}), Resp(200, [{"name": "state.bin", "id": 9}]), Resp(403)])
    with pytest.raises(store.StoreError, match="download state.bin: 403"):
        st.get("state", "state.bin")
    assert no_wait == [] and len(st.s.urls) == 3
