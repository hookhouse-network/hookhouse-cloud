"""17 Dec (owner: "need automated system to pick the campaign and clipped by yourself and autopost do not depend on me
for anything"). 113 of 113 fitting campaigns read "no footage" before joining (Content Rewards shows the brand's files
only after joining), joins waited for the owner's tap, and a join made through our system was never followed by its
footage fetch: 1 campaign clip since 19 Nov."""
import time

from engine import campaign_auto as ca
from engine import db

RULES = {"auto_join": True, "auto_max_active": 3, "auto_new_per_day": 2, "auto_min_net_cpm_usd": 1.0,
         "auto_min_budget_pct": 40}
NOW = 1_800_000_000.0


def camp(i, **k):
    c = {"id": i, "name": f"Campaign {i}", "status": "eligible", "fit": "OK", "account": "hot_take_hq",
         "url": f"https://contentrewards.com/c/campaigns/{i}", "allowed_sources": ["Brand footage only"],
         "safety": {"verdict": "ALLOW"}, "india_verdict": "YES", "open_join": True, "members_only": False,
         "net_cpm_usd": 2.0, "budget_left_pct": 90.0, "score": 9.0, "other_rules": ["Keep clips 15 to 45 seconds"]}
    c.update(k)
    return c


def _db(tmp_path, rows):
    conn = db.connect(tmp_path / "c.db")
    for r in rows:
        db.save_campaign(conn, r)
    return conn


def test_only_brand_footage_campaigns_the_system_can_fulfil_alone():
    ok = lambda c: ca.eligible(c, RULES, NOW)[0]
    assert ok(camp("a"))
    assert not ok(camp("b", allowed_sources=["The creator's channels"]))        # YouTube: never downloaded
    assert not ok(camp("c", allowed_sources=["Your own footage"]))
    assert not ok(camp("d", account="ending_decoded"))                          # never our story channels
    assert not ok(camp("e", url="https://vyro.com/campaigns/x"))                 # no automated join there yet
    assert not ok(camp("f", other_rules=["Put the campaign link in your bio"]))  # a person's step
    assert not ok(camp("g", other_rules=["After 2,000 views, screen record analytics"]))
    assert not ok(camp("h", name="Take the Whisky Official Sound"))             # alcohol / music sound
    assert not ok(camp("i", name="Election night panel"))                       # never-topic: politics
    assert not ok(camp("j", net_cpm_usd=0.5))
    assert not ok(camp("k", budget_left_pct=20))
    assert not ok(camp("l", drain_at=NOW + 86400))                              # ends tomorrow
    assert not ok(camp("m", safety={"verdict": "BLOCK"}))
    assert not ok(camp("n", auto_requested_at=NOW - 10))                        # tried once: never again


def test_run_queues_the_best_paying_within_the_limits(tmp_path, monkeypatch):
    monkeypatch.setattr("engine.config.settings", lambda: {"campaigns": RULES})
    monkeypatch.setattr(ca, "_footage_left", lambda: {})
    conn = _db(tmp_path, [camp("low", net_cpm_usd=1.2), camp("top", net_cpm_usd=3.0), camp("mid", net_cpm_usd=2.0)])
    asked = []
    done = ca.run(log=lambda m: None, conn=conn, now=NOW, request=lambda cid, by: asked.append((cid, by)))
    assert done == ["top", "mid"] and all(by == ca.BY for _, by in asked)       # 2 a day, best pay first
    assert db.get_campaign(conn, "top")["auto_requested_at"] == NOW
    assert ca.run(log=lambda m: None, conn=conn, now=NOW + 3600, request=lambda cid, by: asked.append(cid)) == []
    later = NOW + 2 * 86400                                                      # later: the untried one first, then a retry
    assert ca.run(log=lambda m: None, conn=conn, now=later, request=lambda cid, by: asked.append(cid)) == ["low", "top"]


def test_the_owners_own_ticks_are_joined_first_when_they_pass_the_same_rules(tmp_path, monkeypatch):
    monkeypatch.setattr("engine.config.settings", lambda: {"campaigns": RULES})
    monkeypatch.setattr(ca, "_footage_left", lambda: {})
    conn = _db(tmp_path, [camp("top", net_cpm_usd=5.0),
                          camp("tick", status="picked", net_cpm_usd=1.5),
                          camp("music", status="picked", name="Vi City Music Video Clipping"),
                          camp("joined", status="picked", joined_by="owner", joined_at=NOW - 3600)])
    asked = []
    assert ca.run(log=lambda m: None, conn=conn, now=NOW, request=lambda cid, by: asked.append(cid)) == ["tick", "top"]
    assert not ca.eligible(db.get_campaign(conn, "music"), RULES, NOW)[0]
    assert {c["id"] for c in ca.active(conn, NOW + 60, left={})} == {"tick", "top", "joined"}


def test_switched_off_it_joins_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("engine.config.settings", lambda: {"campaigns": dict(RULES, auto_join=False)})
    conn = _db(tmp_path, [camp("a")])
    assert ca.run(log=lambda m: None, conn=conn, now=NOW, request=lambda *a: 1 / 0) == []


def test_the_daily_list_no_longer_asks_the_owner_to_join(monkeypatch):
    from engine import telegram_bot as tb
    rows = [{"fit": "OK", "name": "A", "url": "https://contentrewards.com/c/campaigns/a"}]
    monkeypatch.setattr(tb, "_line", lambda i, c: f"{i}. {c['name']}")
    monkeypatch.setattr("engine.config.settings", lambda: {"campaigns": RULES})
    assert "nothing for you to do" in tb.digest_text(rows)
    monkeypatch.setattr("engine.config.settings", lambda: {"campaigns": dict(RULES, auto_join=False)})
    assert "press Join Campaign" in tb.digest_text(rows)


def test_active_means_footage_left_or_just_joined(tmp_path):
    conn = _db(tmp_path, [camp("old", status="joined", joined_at=NOW - 25 * 86400),        # all files cut
                          camp("busy", status="joined", joined_at=NOW - 25 * 86400),       # files left
                          camp("new", status="picked", joined_by=ca.BY, joined_at=NOW - 3600),
                          camp("over", status="joined", joined_at=NOW - 3600, deadline="2026-12-01"),
                          camp("pick", status="picked")])                                  # owner pick, not joined
    ids = {c["id"] for c in ca.active(conn, NOW, left={"busy": 2, "old": 0})}
    assert ids == {"busy", "new"}


def test_a_brand_footage_join_goes_on_to_the_footage_fetch(tmp_path, monkeypatch):
    from engine import campaign_join as cj
    conn = _db(tmp_path, [camp("b1"), camp("y1", allowed_sources=["The creator's channels"])])
    monkeypatch.setattr(cj, "PICKED", tmp_path / "picked.yaml")
    monkeypatch.setattr("engine.picker.footage_check", lambda c, **k: ("blocked", "no footage source found"))
    assert cj.join("y1", conn=conn).startswith("🛑")                  # the creator's YouTube: never joined

    async def joined(url):
        return "Campaign b1 | joined: True | CLIPPABLE (files shared)\n   files: ['https://drive.google.com/x']"
    assert cj.join("b1", consent_by=ca.BY, conn=conn, runner=joined).startswith("✅")
    c = db.get_campaign(conn, "b1")
    assert c["status"] == "picked" and c["joined_by"] == ca.BY      # the footage job reads its materials next
    assert c["id"] in {x["id"] for x in db.list_campaigns(conn, "picked")}

    async def nothing(url):
        return "Campaign b2 | joined: True | no source links visible\n   files: []"
    db.save_campaign(conn, camp("b2"))
    told = []
    monkeypatch.setattr("engine.telegram_bot.notify", lambda t: told.append(t) or True)
    # Bill Pay (17 Dec): nothing on the page, the Dropbox folder sits behind a word in the Google Doc brief
    assert "read from the brief" in cj.join("b2", consent_by=ca.BY, conn=conn, runner=nothing)
    assert db.get_campaign(conn, "b2")["status"] == "picked" and not told

    async def streams(url):
        return "Campaign b3 | joined: True | stream/channel links only (not downloadable for us)\n   files: []"
    db.save_campaign(conn, camp("b3"))
    assert "no downloadable footage" in cj.join("b3", consent_by=ca.BY, conn=conn, runner=streams)
    assert db.get_campaign(conn, "b3")["status"] == "joined_no_footage"    # never clipped


def test_a_failed_join_frees_its_place_and_a_closed_campaign_is_dropped(tmp_path, monkeypatch):
    import time
    from engine import campaign_join as cj
    now = time.time()
    conn = _db(tmp_path, [camp("shut", auto_requested_at=now - 60), camp("slow", auto_requested_at=now - 60)])
    monkeypatch.setattr("engine.picker.footage_check", lambda c, **k: ("blocked", "no footage source found"))
    assert {c["id"] for c in ca.active(conn, now, left={})} == {"shut", "slow"}

    async def closed(url):
        return "Shut | joined: False | closed: Not accepting clips"

    async def unclear(url):
        return "Slow | joined: False | no source links visible"
    assert cj.join("shut", conn=conn, runner=closed).startswith("⏸️")
    assert "did not confirm" in cj.join("slow", conn=conn, runner=unclear)
    assert db.get_campaign(conn, "shut")["status"] == "ended" and db.get_campaign(conn, "slow")["status"] == "eligible"
    assert ca.active(conn, now, left={}) == []
    slow = db.get_campaign(conn, "slow")
    assert not ca.eligible(slow, RULES, now)[0] and ca.eligible(slow, RULES, now + 90000)[0]
    assert not ca.eligible(dict(slow, auto_tries=3), RULES, now + 90000)[0]


def test_adult_platforms_are_never_joined():
    for name in ("GTA VI Lucia vs Fanvue AI Lucia", "OnlyFans growth clips", "Make money with AI girls"):
        assert not ca.eligible(camp("x", name=name), RULES, NOW)[0]


def test_a_signed_out_browser_is_tried_again_and_never_blames_the_campaign(tmp_path, monkeypatch):
    import json
    import time
    from engine import campaign_join as cj
    conn = _db(tmp_path, [camp("rac", auto_requested_at=time.time())])
    monkeypatch.setattr("engine.db.connect", lambda *a: conn)
    monkeypatch.setattr("engine.picker.footage_check", lambda c, **k: ("blocked", "no footage source found"))
    monkeypatch.setattr(cj, "QUEUE", tmp_path / "q.json")
    cj.QUEUE.write_text(json.dumps({"rac": {"by": ca.BY, "at": time.time()}}), encoding="utf-8")

    async def signed_out(url):
        raise RuntimeError("Content Rewards is signed out in this browser")
    said = []
    assert cj.process_requests(log=said.append, runner=signed_out) == 0
    assert "signed out" in said[0] and "rac" in json.loads(cj.QUEUE.read_text(encoding="utf-8"))
    assert not db.get_campaign(conn, "rac").get("join_failed_at")


def test_a_campaign_that_pays_from_more_views_than_our_clips_get_is_not_joined():
    assert ca.views_needed(camp("a", cpm_usd=1.5, min_payout_usd=5)) > 3333
    assert not ca.eligible(camp("a", cpm_usd=1.5, min_payout_usd=5), RULES, NOW)[0]
    assert not ca.eligible(camp("b", cpm_usd=2.0, min_views_per_clip=1000), RULES, NOW)[0]
    assert ca.eligible(camp("c", cpm_usd=2.0, min_payout_usd=1), RULES, NOW)[0]
    assert ca.eligible(camp("d", cpm_usd=2.0, min_payout_usd=5), {**RULES, "auto_max_views_needed": 3000}, NOW)[0]
