"""28 Nov (owner: warning mails sat unread): the daily mail watch reports new restriction / failure mails once,
skips promotions and resolved notices, and flags unknown senders as possible phishing."""
from engine import mail_watch as mw

ROWS = [
    {"from": "noreply@business.facebook.com", "name": "Meta for Business",
     "subject": "[Action required] We've restricted your business account", "snippet": "", "date": "28 Nov 02:53"},
    {"from": "pinbot@legal.pinterest.com", "name": "Pinterest", "subject": "Your account status has changed",
     "snippet": "Your account was deactivated for spam", "date": "26 Nov"},
    {"from": "notifications@github.com", "name": "hookhouse-network",
     "subject": "[hookhouse-network/hookhouse-cloud] Run failed: tick - main (86afa8a)", "snippet": "", "date": "27 Nov"},
    {"from": "pinbot@pinterest.com", "name": "Pinterest", "subject": "3 tips for creating great Pins", "snippet": "",
     "date": "24 Nov"},
    {"from": "noreply@mail.instagram.com", "name": "Instagram", "subject": "You're back on Instagram, brainsnackdose",
     "snippet": "does follow our Community Standards", "date": "25 Nov"},
    {"from": "security@meta-support-check.xyz", "name": "Meta Support", "subject": "URGENT: verify your page now",
     "snippet": "", "date": "28 Nov"},
]


def test_warnings_are_found_and_noise_skipped():
    subjects = [r["subject"] for r in mw.classify(ROWS)]
    assert any("restricted" in s for s in subjects) and any("status has changed" in s for s in subjects)
    assert any("Run failed" in s for s in subjects)
    assert not any("tips" in s or "back on Instagram" in s for s in subjects)


def test_unknown_senders_are_flagged_as_possible_phishing():
    warns = {r["name"]: r for r in mw.classify(ROWS)}
    assert warns["Meta for Business"]["trusted"] and not warns["Meta Support"]["trusted"]
    assert "could be phishing" in mw.message([warns["Meta Support"]])


def test_each_mail_is_reported_once(monkeypatch, tmp_path):
    monkeypatch.setattr(mw, "SEEN", tmp_path / "seen.json")
    monkeypatch.setattr(mw, "STATE", tmp_path / "state.txt")
    sent = []
    assert mw.run(log=lambda *a: None, send=sent.append, rows=ROWS) == 4
    assert "4 new warning email(s)" in sent[0]
    assert mw.run(log=lambda *a: None, send=sent.append, rows=ROWS) == 0 and len(sent) == 1


def test_warning_mails_become_heal_items(monkeypatch, tmp_path):
    from engine import heal
    monkeypatch.setattr(mw, "SEEN", tmp_path / "seen.json")
    monkeypatch.setattr(mw, "STATE", tmp_path / "state.txt")
    filed = []
    monkeypatch.setattr(heal, "report", lambda area, err, channel="", platform="": filed.append((area, platform)))
    mw.run(log=lambda *a: None, send=lambda t: None, rows=ROWS)
    assert ("mail:facebook", "facebook") in filed and ("mail:pinterest", "pinterest") in filed
    assert ("mail:github", "github") in filed and len(filed) == 4


class FakeStore:
    def __init__(self):
        self.files = {}

    def put(self, tag, name, data, content_type=""):
        self.files[(tag, name)] = data

    def assets(self, tag):
        return {n: {} for (t, n) in self.files if t == tag}

    def get(self, tag, name):
        return self.files.get((tag, name))

    def delete(self, tag, name):
        return self.files.pop((tag, name), None) is not None


def test_pc_reports_reach_the_cloud_heal_queue(monkeypatch):
    from engine import heal
    store = FakeStore()
    reps = [{"area": "mail:pinterest", "platform": "pinterest", "error": "Pinterest: Your account status has changed"}]
    mw.upload_reports(store, reps)                          # the PC uploads ...
    filed = []
    monkeypatch.setattr(heal, "report", lambda area, err, channel="", platform="": filed.append((area, err)))
    assert mw.merge_reports(store, log=lambda *a: None) == 1   # ... the cloud files them
    assert filed == [("mail:pinterest", "Pinterest: Your account status has changed")]
    assert not store.files                                  # and the upload is gone


def test_kv_usage_mails_below_90_are_handled_by_the_budget():
    # 30 Nov: Cloudflare's "50 % reached" mails became unexplained-failure heal items; kv_budget handles that level
    def row(pct):
        return {"from": "noreply@notify.cloudflare.com", "name": "Cloudflare", "date": "30 Nov",
                "subject": f"[Alert] KV daily operation limit {pct}% reached for account: x", "snippet": ""}
    assert mw.classify([row(50), row(75)]) == []
    assert len(mw.classify([row(90)])) == 1


def test_pinterest_idea_mails_are_not_warnings():
    """4 Dec: three Pinterest idea mails became heal items: 'Privacy Policy' in their footer (and a pin titled
    'BANNED ...' in one preview) matched the warning words."""
    ideas = [
        {"from": "recommendations@discover.pinterest.com", "name": "Pinterest", "date": "4 Dec",
         "subject": "Clutch Tales, this is gold",
         "snippet": " - 279K views · 6.4K reactions | On January 20, 2026, the Au... See more Was this email useful? "
                    "Yes No Help Center · Privacy Policy · Terms & Conditions · Unsubscribe from emails"},
        {"from": "recommendations@explore.pinterest.com", "name": "Pinterest", "date": "4 Dec",
         "subject": "Immaculate", "snippet": " - BANNED snacks you loved as a kid"},
        {"from": "pinbot@pinterest.com", "name": "Pinterest", "date": "4 Dec", "subject": "New ideas for you",
         "snippet": "See more ideas. Help Center · Privacy Policy · Terms of Service"},
    ]
    assert mw.classify(ideas) == []
    real = {"from": "pinbot@legal.pinterest.com", "name": "Pinterest", "date": "4 Dec",
            "subject": "Your account status has changed",
            "snippet": "Your account was suspended. Help Center · Privacy Policy"}
    assert len(mw.classify([real])) == 1                     # a real notice with the same footer still counts
