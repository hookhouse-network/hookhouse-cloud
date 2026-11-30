"""30 Nov: the PC's scheduler got 'ledger API 401' ~105 times (shared queue unreachable) while the same key worked from
the cloud; the Worker refuses timestamps more than 300 s off. The client now corrects a drifted clock from the server's
Date header and signs again once; a wrong key still fails."""
from email.utils import formatdate

import pytest

from engine.core import d1

SERVER = 1_800_000_000.0


class R:
    def __init__(self, code, date=None, body=None):
        self.status_code, self.text = code, "no"
        self.headers = {"Date": date} if date else {}
        self._b = body or {}

    def json(self):
        return self._b


def test_a_drifted_clock_is_corrected_from_the_servers_date(monkeypatch):
    sent = []

    def post(url, data=None, headers=None, timeout=None):
        ts = int(headers["x-hh-ts"])
        sent.append(ts)
        return R(401, formatdate(SERVER, usegmt=True)) if abs(ts - SERVER) > 300 else R(200, body={"ok": True})
    monkeypatch.setattr("requests.post", post)
    monkeypatch.setattr(d1, "CLOCK_OFFSET", [0.0])
    c = d1.Client(url="https://x.invalid", key="k" * 30, clock=lambda: SERVER - 900)    # the PC is 15 min behind
    assert c.call({"op": "tlist"}) == {"ok": True}
    assert len(sent) == 2 and abs(sent[1] - SERVER) < 5
    sent.clear()
    assert c.call({"op": "tlist"}) == {"ok": True} and len(sent) == 1                 # the offset is remembered


def test_a_wrong_key_still_fails(monkeypatch):
    calls = []
    monkeypatch.setattr("requests.post", lambda *a, **k: calls.append(1) or R(401, formatdate(SERVER, usegmt=True)))
    monkeypatch.setattr(d1, "CLOCK_OFFSET", [0.0])
    c = d1.Client(url="https://x.invalid", key="k" * 30, clock=lambda: SERVER)          # clocks agree: no retry
    with pytest.raises(RuntimeError, match="401"):
        c.call({"op": "x"})
    assert len(calls) == 1
