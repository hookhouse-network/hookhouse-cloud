"""5 Dec: (1) every PC-made video since 20 Nov went out without our own captions: its meta names the PC's own path
(D:\\clipping-system\\output\\...\\captions.srt), which the cloud runner never has. The file is now found by name in
the downloaded video folder. (2) thumbnails.set answered 403 for every Short (13 of 14 channels are not phone-verified
for intermediate features); the error was swallowed and the cover retried every 15 minutes for two days. A locked
channel is now skipped (checked once a day), a 403 locks it, and the owner gets one plain to-do."""
import json
from pathlib import Path

from engine import heal, publish


class R:
    def __init__(self, d, code=200):
        self.d, self.status_code, self.ok = d, code, code < 400

    def json(self):
        return self.d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def test_a_file_named_with_another_machines_path_is_found_in_the_video_folder(tmp_path):
    out = tmp_path / "output" / "cricket_ke_kisse" / "20261205_054252_vrinda"
    out.mkdir(parents=True)
    (out / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")
    pc = "D:\\clipping-system\\output\\cricket_ke_kisse\\20261205_054252_vrinda\\captions.srt"
    runner = "/home/runner/work/hookhouse-cloud/hookhouse-cloud/output/cricket_ke_kisse/x/captions.srt"
    for stored in (pc, runner, "captions.srt", str(out / "captions.srt")):
        assert publish.bundle_file(out, stored) == out / "captions.srt", stored
    assert publish.bundle_file(out, "thumbnail_v2_a.jpg") == out / "thumbnail_v2_a.jpg"   # missing: still in the folder


def _upload_stubs(monkeypatch, out, meta, calls):
    monkeypatch.setattr(publish, "item_meta", lambda it: dict(meta))
    monkeypatch.setattr(publish, "youtube_upload",
                        lambda *a, **k: publish.Action("youtube", "c", "i", "upload", done=True,
                                                       result={"video_id": "VID1"}))
    monkeypatch.setattr(publish, "youtube_captions",
                        lambda ch, vid, srt, lang, **k: calls.append(("captions", srt)) or
                        publish.Action("youtube", ch, "", "captions", done=True))
    monkeypatch.setattr(publish, "youtube_thumbnail",
                        lambda ch, vid, img, **k: calls.append(("thumb", img)) or
                        publish.Action("youtube", ch, "", "thumb", done=True))
    monkeypatch.setattr(publish, "ensure_playlist", lambda *a, **k: None)
    monkeypatch.setattr(publish, "queue_short_thumbnail", lambda *a, **k: None)


def test_pc_made_captions_and_long_thumbnails_reach_youtube(tmp_path, monkeypatch):
    out = tmp_path / "output" / "itihaas_ke_raaz" / "20261205_190000_lachit"
    out.mkdir(parents=True)
    for n in ("captions.srt", "thumbnail_v2_a.jpg", "video.mp4"):
        (out / n).write_bytes(b"x")
    pc_dir = "D:\\clipping-system\\output\\itihaas_ke_raaz\\20261205_190000_lachit\\"
    meta = {"format": "long", "language": "hi", "captions_file": pc_dir + "captions.srt",
            "thumbnails": [pc_dir + "thumbnail_v2_a.jpg"]}
    calls = []
    _upload_stubs(monkeypatch, out, meta, calls)
    it = {"id": "1205_1900_itihaas_ke_raaz_long", "channel": "itihaas_ke_raaz", "out_dir": str(out),
          "publish_at": "2026-12-05T19:00:00+05:30", "file": "video.mp4"}
    publish.upload_item(it, dry_run=True, platforms=("youtube",))
    assert ("captions", out / "captions.srt") in calls
    assert ("thumb", out / "thumbnail_v2_a.jpg") in calls


class Session:
    """channels.list answers with the given longUploadsStatus; thumbnails.set with the given code."""

    def __init__(self, status="eligible", set_code=200):
        self.status, self.set_code, self.calls = status, set_code, []

    def get(self, url, params=None, **k):
        self.calls.append(("get", url.rsplit("/", 1)[-1]))
        if url.endswith("/channels"):
            return R({"items": [{"status": {"longUploadsStatus": self.status}}]})
        return R({"items": [{"processingDetails": {"processingStatus": "succeeded"}}]})

    def post(self, url, **k):
        self.calls.append(("post", url.rsplit("/", 1)[-1]))
        if self.set_code == 403:
            return R({"error": {"errors": [{"reason": "forbidden", "message": "The thumbnail can't be set"}]}}, 403)
        return R({"kind": "youtube#thumbnailSetResponse"})


def _thumb_env(tmp_path, monkeypatch):
    monkeypatch.setattr(publish, "QUOTA_FILE", tmp_path / "q.json")
    monkeypatch.setattr(publish, "PENDING_THUMBS", tmp_path / "p.json")
    monkeypatch.setattr(publish, "yt_access_token", lambda c, s=None: "tok")
    img = tmp_path / "cover_vertical.jpg"
    img.write_bytes(b"x" * 100)
    return img


def test_a_channel_without_phone_verification_is_skipped_and_the_owner_told_once(tmp_path, monkeypatch):
    img = _thumb_env(tmp_path, monkeypatch)
    s = Session(status="eligible")
    act = publish.youtube_thumbnail("itihaas_ke_raaz", "V1", img, session=s, dry_run=False)
    assert not act.done and "phone verification" in act.result["error"]
    assert ("post", "set") not in s.calls                           # no thumbnails.set call at all
    act2 = publish.youtube_thumbnail("itihaas_ke_raaz", "V2", img, session=s, dry_run=False)
    assert not act2.done and s.calls.count(("get", "channels")) == 1   # the status is asked once a day
    items = [i for _s, i in heal.open_items() if i.get("area") == "youtube_thumbnails"]
    assert len(items) == 1 and items[0]["kind"] == "owner" and "youtube.com/verify" in items[0]["step"]


def test_a_verified_channel_sets_its_thumbnail(tmp_path, monkeypatch):
    img = _thumb_env(tmp_path, monkeypatch)
    s = Session(status="allowed")
    act = publish.youtube_thumbnail("hot_take_hq", "V1", img, session=s, dry_run=False)
    assert act.done and ("post", "set") in s.calls


def test_a_403_locks_the_channel_instead_of_retrying_every_15_minutes(tmp_path, monkeypatch):
    img = _thumb_env(tmp_path, monkeypatch)
    s = Session(status="allowed", set_code=403)
    publish.queue_short_thumbnail("brain_snack", "V1", img)
    publish.queue_short_thumbnail("brain_snack", "V2", img)
    assert publish.process_pending_thumbnails(s) == 0
    assert s.calls.count(("post", "set")) == 1                       # the second cover was never sent
    logged = [json.loads(ln) for ln in Path(publish.LOG).read_text(encoding="utf-8").splitlines()]
    assert any("403 Forbidden: forbidden" in str(r.get("result")) for r in logged)   # the reason is on record
    n = len(s.calls)
    assert publish.process_pending_thumbnails(s) == 0 and len(s.calls) == n         # 15 minutes later: no call
    kept = json.loads(Path(publish.PENDING_THUMBS).read_text())
    assert [r["video_id"] for r in kept] == ["V1", "V2"]             # kept for the owner's verification


def test_covers_kept_for_a_locked_channel_go_up_once_it_is_verified(tmp_path, monkeypatch):
    img = _thumb_env(tmp_path, monkeypatch)
    publish.queue_short_thumbnail("itihaas_ke_raaz", "V1", img)
    assert publish.process_pending_thumbnails(Session(status="eligible")) == 0
    rows = json.loads(Path(publish.FEATURES).read_text())
    rows["itihaas_ke_raaz"]["at"] -= publish.FEATURES_TTL_S + 1      # next day: the owner verified the channel
    Path(publish.FEATURES).write_text(json.dumps(rows))
    assert publish.process_pending_thumbnails(Session(status="allowed")) == 1
    assert json.loads(Path(publish.PENDING_THUMBS).read_text()) == []
