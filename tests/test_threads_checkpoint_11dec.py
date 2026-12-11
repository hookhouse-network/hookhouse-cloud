"""11 Dec heal: Brain Snack's Threads account hit Meta's checkpoint ("You cannot access the app till you log in to
www.threads.com and follow the instructions given"). It was retried 103 times, filed as HIGH code faults, and when the
Instagram fallback had no link the real answer was replaced by "Instagram gave no video link to pass on to Threads"."""
import json

from engine import heal, threads
from engine.core import governor

CHECKPOINT = ("Threads refused the video: Error validating access token: You cannot access the app till you log in "
              "to www.threads.com and follow the instructions given.")


def test_the_checkpoint_is_the_owners_step_not_a_code_fault():
    kind, step = heal.classify(CHECKPOINT)
    assert kind == "owner" and "threads.com" in step and "once a day" in step


def test_the_checkpoint_waits_a_day_like_other_meta_refusals():
    g = governor.Governor() if hasattr(governor, "Governor") else None
    assert governor.META_REFUSED.search(CHECKPOINT)
    if g is not None:
        assert g.refusal("threads", "brain_snack", CHECKPOINT, at=1000.0)
        assert not g.refusal("youtube", "brain_snack", CHECKPOINT)


def _video(tmp_path):
    out = tmp_path / "v"
    out.mkdir()
    (out / "video.mp4").write_bytes(b"x")
    (out / "upload.json").write_text(json.dumps({"title": "Balls double", "format": "short",
                                                 "description": "d", "hashtags": ["#x"]}))
    return out


def test_threads_own_answer_is_reported_when_instagram_has_no_link(tmp_path, monkeypatch):
    import engine.publish as pub
    monkeypatch.setattr(pub, "LOG", tmp_path / "log.jsonl")
    monkeypatch.setattr(pub, "instagram_reel", lambda *a, **k: pub.Action("instagram", "x", "i1", "publish Reel"))
    monkeypatch.setattr(pub, "_duration", lambda v: 30.0)
    monkeypatch.setattr(pub, "_live", lambda s: True)
    monkeypatch.setattr(threads, "creds", lambda cid: {"user_id": "u1", "access_token": "tok"})
    monkeypatch.setattr(pub, "share_link", lambda f: ("https://signed/x", lambda: None))

    def refused(channel, url, text, **k):
        a = pub.Action("threads", channel, k.get("item_id", ""), "publish Threads video")
        a.result = {"error": CHECKPOINT}
        return a
    monkeypatch.setattr(threads, "post_video", refused)
    monkeypatch.setattr(threads, "ig_video_url", lambda *a, **k: None)
    it = {"id": "i1", "channel": "brain_snack", "channel_name": "B", "out_dir": str(_video(tmp_path)),
          "publish_at": "", "youtube_id": "yt1"}
    acts = pub.upload_item(it, dry_run=False, platforms=("instagram", "threads"))
    th = [a for a in acts if a.platform == "threads"][0]
    assert not th.done and "till you log in" in th.result["error"]


def test_a_cut_off_checkpoint_message_is_still_recognised():
    cut = "{'message': 'Error validating access token: You cannot access the app till you log in to w"
    assert heal.classify(cut)[0] == "owner" and governor.META_REFUSED.search(cut)
