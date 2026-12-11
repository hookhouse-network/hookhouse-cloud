"""Posts a lost run made are never made again (11 Dec).

On 10 Dec 22:40 IST a tick posted two Shorts to Instagram and Facebook, then its memory save got a GitHub 500 after
the old bundle was already deleted. The memory came back from the previous save, which knows nothing of those posts,
so the restored run would have posted them a second time. The same happens to any run that is stopped after posting
and before saving (a timeout, a cancelled run).

The cloud ledger mirrors every job row to the shared truth (Cloudflare D1, engine/core/d1.py, "dual" mode) as soon
as it commits, so D1 still holds the lost run's post jobs. After each pull, post jobs that D1 holds in a newer state
than the local ledger are copied back, and each finished post gets its publish-log line, so the publish queue
(publish_queue._post_one) and the preflight (publish.already_posted) see them as posted. Only the post jobs are
taken; every other row stays as the memory has it."""
from __future__ import annotations

import json

from ..core import d1, ledger

COLS = ("id", "kind", "key", "payload", "state", "priority", "attempts", "max_attempts", "run_after", "lease_owner",
        "lease_until", "created", "updated", "last_error", "result")
RESULT_KEY = {"youtube": "video_id", "facebook": "video_id"}       # what publish.py logs for each platform's post
PAGE = 1000


def remote_post_jobs(client) -> list[dict]:
    rows, after = [], 0
    while True:
        page = client.call({"op": "rows", "table": "jobs", "after": after, "limit": PAGE}).get("rows") or []
        rows += [r for r in page if r.get("kind") == "post"]
        if len(page) < PAGE:
            return rows
        after = page[-1]["id"]


def _posted_line(job: dict) -> dict | None:
    """The publish-log line of a finished post job (None for a skipped one or a job without a post id)."""
    if job.get("state") != "done":
        return None
    try:
        res = json.loads(job.get("result") or "{}") or {}
        pay = json.loads(job.get("payload") or "{}") or {}
    except (TypeError, ValueError):
        return None
    pid = res.get("id")
    if not pid or res.get("skipped") or res.get("reconciled"):
        return None
    p = pay.get("platform") or ""
    return {"platform": p, "channel": pay.get("channel") or "", "item": pay.get("item") or "",
            "version": str(pay.get("version") or "0"), "result": {RESULT_KEY.get(p, "media_id"): pid}}


def from_shared(client=None, led=None, log=print) -> dict:
    """Copy newer post jobs from D1 into the local ledger and log their posts. {"jobs": n, "posts": m}."""
    out = {"jobs": 0, "posts": 0}
    if d1.backend() not in ("dual", "d1"):
        return out                                  # only the cloud mirrors its ledger; the PC's copy is read-only
    client = client or d1.Client()
    if not client.configured():
        return out
    remote = remote_post_jobs(client)
    if not remote:
        return out
    led = led or ledger.default()

    def apply(c):
        have = {r["key"]: dict(r) for r in c.execute("SELECT * FROM jobs WHERE kind='post'")}
        ids = {r[0]: r[1] for r in c.execute("SELECT id, key FROM jobs")}
        taken = []
        for r in remote:
            mine = have.get(r["key"])
            if mine and float(mine.get("updated") or 0) >= float(r.get("updated") or 0):
                continue                            # the memory is as new as the shared copy
            if mine is None and r["id"] in ids:     # that id holds another job here: never overwrite it
                log(f"reconcile: shared job {r['id']} ({r['key']}) clashes with a local job; left alone")
                continue
            if mine is not None and mine["id"] != r["id"]:
                c.execute("DELETE FROM jobs WHERE id=?", (mine["id"],))
            c.execute(f"INSERT OR REPLACE INTO jobs({', '.join(COLS)}) VALUES ({', '.join('?' * len(COLS))})",
                      tuple(r.get(k) for k in COLS))
            taken.append(r)
        return taken

    taken = led._tx(apply)
    out["jobs"] = len(taken)
    from .. import publish
    for r in taken:
        line = _posted_line(r)
        if not line:
            continue
        if line["platform"] in publish.already_posted({"id": line["item"], "made_at": line["version"]}):
            continue
        publish._log(publish.Action(line["platform"], line["channel"], line["item"],
                                    "post recorded from the shared ledger (the run that posted it lost its save)",
                                    details={"recovered": True, "version": line["version"]}, done=True,
                                    result=line["result"]))
        out["posts"] += 1
    if out["jobs"]:
        log(f"reconcile: {out['jobs']} post job(s) taken from the shared ledger, {out['posts']} post(s) logged "
            "(a run posted them and lost its save)")
        try:
            ledger.event("state.reconciled", data=out)
        except Exception as e:  # noqa: BLE001 - the record of it is extra
            log(f"reconcile: ledger event failed ({type(e).__name__})")
    return out
