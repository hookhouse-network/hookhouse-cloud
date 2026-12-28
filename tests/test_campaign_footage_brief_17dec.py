"""17 Dec: the first two automatic joins (Bill Pay London Show, Plotsy) were written off as "no footage". Bill Pay's
files are a 2.48 GB Dropbox folder linked only behind the word HERE in its Google Doc brief: the text export we read
drops links, and Dropbox serves a folder as one ZIP streamed with its sizes after each file."""
import io
import zipfile
import zlib

from engine import cr_footage, zipstream


class OneWay(io.RawIOBase):
    """A write-only stream with no seek: zipfile then writes sizes after each file, as Dropbox does."""

    def __init__(self):
        self.buf = bytearray()

    def writable(self):
        return True

    def write(self, b):
        self.buf += b
        return len(b)


def _zip(entries, method=zipfile.ZIP_STORED) -> bytes:
    out = OneWay()
    with zipfile.ZipFile(out, "w", compression=method) as z:
        for name, data in entries:
            z.writestr(zipfile.ZipInfo(name), data, compress_type=method)
    return bytes(out.buf)


def test_videos_come_out_of_a_streamed_folder_zip(tmp_path):
    tricky = b"\x00" * 5000 + b"PK\x07\x08" + b"\x11" * 30 + b"\x00" * 3000   # a fake descriptor inside the video
    other = bytes(range(256)) * 40
    blob = _zip([("Folder/", b""), ("Folder/notes.txt", b"use the HERE link"), ("Folder/IMG 1.MOV", tricky),
                 ("Folder/b.mp4", other), ("Folder/c.mp4", b"third")])
    assert blob[6:8] == b"\x08\x00"                                       # flag 0x08: sizes come after the data
    got = zipstream.videos(io.BytesIO(blob), tmp_path, limit=2)
    assert [p.name for p in got] == ["IMG 1.MOV", "b.mp4"]                # stops once two are saved
    assert got[0].read_bytes() == tricky and got[1].read_bytes() == other


def test_zip64_descriptors_too(tmp_path):
    out = OneWay()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in (("a.mov", b"A" * 3000 + b"PK\x07\x08" + b"B" * 40), ("b.mp4", b"C" * 500)):
            with z.open(zipfile.ZipInfo(name), "w", force_zip64=True) as f:
                f.write(data)
    got = zipstream.videos(io.BytesIO(bytes(out.buf)), tmp_path, limit=3)
    assert [p.read_bytes()[:1] for p in got] == [b"A", b"C"] and got[0].stat().st_size == 3044


def test_deflated_entries_and_the_skip_list(tmp_path):
    data = b"frame" * 20000
    blob = _zip([("a.mp4", data), ("b.mp4", data[::-1])], method=zipfile.ZIP_DEFLATED)
    got = zipstream.videos(io.BytesIO(blob), tmp_path, limit=3, skip={"a.mp4"})
    assert [p.name for p in got] == ["b.mp4"] and got[0].read_bytes() == data[::-1]
    assert zlib.crc32(got[0].read_bytes()) == zlib.crc32(data[::-1])


def test_too_big_or_cut_off_files_are_not_kept(tmp_path):
    blob = _zip([("big.mp4", b"x" * 5000), ("ok.mp4", b"y" * 100)])
    got = zipstream.videos(io.BytesIO(blob), tmp_path, limit=3, max_file=1000)
    assert [p.name for p in got] == ["ok.mp4"]
    cut = zipstream.videos(io.BytesIO(blob[:3000]), tmp_path / "cut", limit=3)
    assert cut == [] and not list((tmp_path / "cut").iterdir())


def test_brief_links_behind_words_are_read(monkeypatch):
    html = ('<p>Approved assets folder: <a href="https://www.google.com/url?q=https://www.dropbox.com/scl/fo/abc/'
            'XYZ?rlkey%3Dk1%26dl%3D0&amp;sa=D&amp;ust=1">HERE</a></p>')

    class R:
        def __init__(self, text, ctype):
            self.text, self.ok, self.headers = text, True, {"content-type": ctype}

    def get(url, timeout=30):
        return R(html, "text/html") if url.endswith("format=html") else R("Approved assets folder: HERE", "text/plain")
    monkeypatch.setattr(cr_footage.HTTP, "get", get)
    links, text = cr_footage.doc_links(["https://docs.google.com/document/d/DOC1/edit?tab=t.0"])
    assert "HERE" in text
    assert links == ["https://www.dropbox.com/scl/fo/abc/XYZ?rlkey=k1&dl=0"]
    assert cr_footage.footage_links({"links": links}) == links
    assert zipstream.DROPBOX_FOLDER.search(links[0])


PLOTSY = """Reference materials
Caption must say “The Life & Adventures of Santa Claus”, “Visit plotsy.tv/santa-claus to subscribe and watch.”
Caption must say one of “Premieres December 15. Only on Plotsy.” or “Now streaming. Only on Plotsy.”
Caption must include one of #Ad, #Advertisement or #Sponsored
Caption must mention @plotsy.tv on TikTok and Instagram
Caption must mention @Plotsy-TV on YouTube
Show the brand logo on screen"""


def test_plotsy_caption_rules_are_read_whole():
    from engine import campaign_gate, campaign_rules
    r = campaign_rules.parse(PLOTSY)
    assert "@Plotsy-TV" in r["required_tags"] and "@Plotsy" not in r["required_tags"]
    assert r["required_text"] == ["The Life & Adventures of Santa Claus",
                                  "Visit plotsy.tv/santa-claus to subscribe and watch.",
                                  "Now streaming. Only on Plotsy."]          # the dated launch line goes stale
    camp = {"required_tags": r["required_tags"], "required_text": r["required_text"], "disclosure_text": "Ad"}
    cap = campaign_gate.fix_caption("Santa had a whole life before the sleigh", camp)
    assert campaign_gate.has_tag(cap, "@Plotsy-TV") and not campaign_gate.has_tag(cap, "@Plotsy")
    assert "Now streaming. Only on Plotsy." in cap and cap.startswith("#ad")
    assert campaign_gate.fix_caption(cap, camp) == cap                          # nothing added twice


def test_joined_campaigns_get_their_rules_read_again(tmp_path):
    from engine import db
    conn = db.connect(tmp_path / "c.db")
    db.save_campaign(conn, {"id": "plotsy", "name": "Plotsy", "status": "joined", "materials": PLOTSY, "brief": "",
                            "required_tags": ["#Ad", "@plotsy.tv", "@Plotsy"]})    # as joined with the old reader
    assert cr_footage.refresh_rules(conn, log=lambda *a: None) == 1
    c = db.get_campaign(conn, "plotsy")
    assert "@Plotsy-TV" in c["required_tags"] and "@Plotsy" not in c["required_tags"]
    assert "Now streaming. Only on Plotsy." in c["required_text"]
    assert cr_footage.refresh_rules(conn, log=lambda *a: None) == 0                 # nothing new the next tick


def test_each_handle_goes_with_its_own_platform():
    from engine import campaign_rules
    brief = "QUICK FACTS\n\tTagging\n\t@tryramp on instagram and yt shorts, @ramp on tiktok\n\tLength\n"
    assert campaign_rules.parse(brief)["required_tags"] == ["@tryramp"]


def test_footage_names_have_no_spaces():
    n = cr_footage.asset_name("bill-pay-london-show-clipping-xyz", "Siri next free night - Robert - IMG_4322.MOV")
    assert n == "src-bill-pay-london-show-clipping--Siri_next_free_night_-_Robert_-_IMG_4322.MOV"
    assert " " not in n


def test_a_system_join_without_files_does_not_ask_the_owner(tmp_path, monkeypatch):
    from engine import db

    class Store:
        def __init__(self):
            self.files = {"camp-b1.json": b'{"id": "b1", "joined": true, "files": [], "episodes": []}'}

        def assets(self, tag):
            return list(self.files)

        def get(self, tag, name):
            return self.files.get(name)

        def delete(self, tag, name):
            self.files.pop(name, None)
    conn = db.connect(tmp_path / "c.db")
    db.save_campaign(conn, {"id": "b1", "name": "Bill Pay", "status": "picked", "joined_by": "system (owner 17 Dec)"})
    monkeypatch.setattr(db, "connect", lambda *a, **k: conn)
    sent = []
    assert cr_footage.merge(Store(), log=lambda *a: None, send=sent.append) == 1
    assert sent == [] and db.get_campaign(conn, "b1")["status"] == "joined"


def test_platforms_come_from_the_brief_when_the_board_lists_none(tmp_path):
    from engine import db
    from engine.campaign_rules import platforms
    conn = db.connect(tmp_path / "s.db")
    brief = "Brand content · TikTok · Instagram Reels · YouTube Shorts\n@tryramp on instagram and yt shorts"
    db.save_campaign(conn, {"id": "a", "name": "A", "status": "joined", "brief": brief, "platforms": []})
    db.save_campaign(conn, {"id": "b", "name": "B", "status": "joined", "brief": brief, "platforms": ["tiktok"]})
    db.save_campaign(conn, {"id": "l", "name": "L", "status": "joined", "brief": "9. Dance\nShort 8-15 second cut",
                            "other_rules": ["Keep clips over 8 seconds"], "length_seconds": {"min": 8, "max": 15}})
    cr_footage.refresh_rules(conn, log=lambda *_: None)
    assert db.get_campaign(conn, "l")["length_seconds"] == {"min": 8, "max": None}
    assert db.get_campaign(conn, "a")["platforms"] == ["tiktok", "instagram_reels", "youtube_shorts"]
    assert db.get_campaign(conn, "b")["platforms"] == ["tiktok"]
    assert platforms("Do not post on Instagram or YouTube") == []


def test_the_rule_judge_is_told_the_ad_label_is_required():
    from engine import campaign_gate
    asked = []

    class Brain:
        def ask(self, task, prompt, **k):
            asked.append(prompt)
            return type("R", (), {"json": staticmethod(lambda: [{"rule": 1, "result": "pass", "why": ""}])})
    assert campaign_gate._soft_check(Brain(), ["No promo language"], "#ad Look at this", "hi") == []
    assert campaign_gate.AD_NOTE in asked[0]


BRIEF = ("Clip the show.\n* Never say the film is based on the book.\n8 seconds minimum\n"
         "4. Billy and the guest\n00:15-00:28 mic grab\nnobody takes the mic from billy porter")


def test_the_caption_never_carries_the_briefs_instructions():
    from engine import campaign_gate, clip_sources
    camp = {"id": "a", "name": "A", "brand": "A", "url": "https://x", "brief": BRIEF, "disclosure_text": "Ad",
            "required_tags": ["Tag @tryramp on Instagram and YouTube", "Tag @ramp on TikTok", "@ramp", "@tryramp",
                              "Add #billpay to the caption", "No promo or sponsored-looking language"]}
    credit = clip_sources.permission_for("asset:src-a-x.mp4", camp)["credit"]
    assert campaign_gate.fix_caption(f"Hello\n\n{credit}", camp) == "#ad Hello\n\n@tryramp #billpay"
    assert "Never say the film is based on the book." in campaign_gate.rules(camp)["soft"]


def test_a_dated_line_is_dropped_once_the_brief_gives_its_replacement():
    from engine import campaign_gate
    camp = {"required_tags": ['Write "Premieres December 15." in the caption', 'Write "The Film" in the caption'],
            "required_text": ["Now streaming."]}
    assert campaign_gate.rules(camp)["soft"] == ['Write "The Film" in the caption']


def test_the_editor_gets_the_brief_for_official_footage_only():
    from engine import clips
    asked = []

    class Brain:
        def ask_json(self, task, prompt, **k):
            asked.append(prompt)
            return {"title": "T", "hook_options": ["h"], "scores": {}}, type("R", (), {"provider": "x"})
    camp = {"id": "a", "name": "A", "brief": BRIEF}
    src = "asset:src-a-Billy_and_guest.mp4"
    assert not clips.is_stream(src, camp) and clips.is_stream("asset:src-dom-kick-1.mp4", camp)
    clips.whole_clip_moment(Brain(), [], 30.0, campaign=camp, official=src)
    clips.whole_clip_moment(Brain(), [], 30.0, campaign=camp)
    assert "00:15-00:28 mic grab" in asked[0] and "live stream" not in asked[0] and "Billy and guest" in asked[0]
    assert "BRIEF" not in asked[1] and "live stream" in asked[1]
    late = dict(camp, required_text=["Now streaming."], brief="Premieres December 15.\nKeep it warm.")
    assert "December 15" not in clips.brief_block(late, src) and "Keep it warm." in clips.brief_block(late, src)


def test_silent_official_footage_is_cut_where_the_brief_says():
    from engine import clips

    class Brain:
        start, end = 17, 33

        def ask_json(self, task, prompt, **k):
            return ({"title": "T", "hook_options": ["h"], "scores": {}, "start": self.start, "end": self.end},
                    type("R", (), {"provider": "x"}))
    camp, b = {"id": "a", "name": "A", "brief": BRIEF}, Brain()
    (m,) = clips.whole_clip_moment(b, [], 112.0, campaign=camp, official="asset:src-a-x.mp4")
    assert (m["start"], m["end"]) == (17.0, 33.0)
    b.end = 500
    (m,) = clips.whole_clip_moment(b, [], 112.0, campaign=camp, official="asset:src-a-x.mp4")
    assert (m["start"], m["end"]) == (0.0, 58)
    (m,) = clips.whole_clip_moment(b, [clips.Word("Hello", 6.6, 7.0)], 50.0, campaign=camp, official="asset:src-a-x.mp4")
    assert (m["start"], m["end"]) == (6.4, 50.0)


def test_length_comes_from_the_brief():
    from engine.campaign_rules import length
    assert length("Make 15 to 45 second vertical videos") == {"min": 15, "max": 45}
    assert length("Keep clips over 8 seconds") == {"min": 8, "max": None}
    assert length("8 seconds minimum") == {"min": 8, "max": None} and length("post daily") == {}


def test_a_finished_clip_is_stored_without_its_raw_footage(tmp_path):
    from engine.cloud import media
    for n in ("clip_01.mp4", "source/source.mp4", "clip_01_work/a.wav"):
        (tmp_path / n).parent.mkdir(exist_ok=True)
        (tmp_path / n).write_bytes(b"x")
    with zipfile.ZipFile(io.BytesIO(media.zip_dir(tmp_path))) as z:
        assert z.namelist() == ["clip_01.mp4"]


def test_a_joined_campaign_whose_footage_is_all_cut_gets_more(tmp_path, monkeypatch):
    from engine import db, weekly
    from engine.cloud import media

    class Store:
        def __init__(self):
            self.files = {"src-b1-One_a.mp4": b"x"}

        def assets(self, tag):
            return list(self.files)

        def get(self, tag, name):
            return self.files.get(name)

        def put(self, tag, name, data, ctype=""):
            self.files[name] = data

        def delete(self, tag, name):
            self.files.pop(name, None)
    conn = db.connect(tmp_path / "t.db")
    db.save_campaign(conn, {"id": "b1", "name": "B", "status": "joined", "joined_by": "system", "joined_at": 5.0,
                            "url": "https://contentrewards.com/c/campaigns/1"})
    monkeypatch.setattr(db, "connect", lambda *a, **k: conn)
    monkeypatch.setattr(weekly, "CLIP_SOURCES", tmp_path / "s.txt")
    monkeypatch.setattr(weekly, "CLIP_STATE", tmp_path / "c.json")
    monkeypatch.setattr(cr_footage, "SEEN", tmp_path / "seen.json")
    monkeypatch.setattr(cr_footage, "chrome_up", lambda: True)
    monkeypatch.setattr(cr_footage, "watched", list)
    monkeypatch.setattr(cr_footage, "ROOT", tmp_path)
    monkeypatch.setattr(cr_footage, "check", lambda c, reader: {
        "joined": True, "episodes": [], "brief": "whole", "files": ["https://www.dropbox.com/scl/fo/x?dl=0"]})
    blob = _zip([("One a.mp4", b"1" * 50), ("Two b.mp4", b"2" * 50)])
    monkeypatch.setattr(zipstream, "dropbox_folder",
                        lambda u, dest, **k: zipstream.videos(io.BytesIO(blob), dest, limit=k["limit"], skip=k["skip"]))
    store, quiet = Store(), lambda *a: None
    (tmp_path / "s.txt").write_text("asset:src-b1-One_a.mp4 b1\nasset:src-b1-Zed.mp4 b1\n", encoding="utf-8")
    weekly.save_clip_state({"used": [], "pool": {}})
    assert cr_footage.pc_job(store, quiet) == 0
    weekly.save_clip_state({"used": ["asset:src-b1-One_a.mp4"], "pool": {}})
    assert cr_footage.pc_job(store, quiet) == 1 and store.files["src-b1-Two_b.mp4"] == b"2" * 50
    sent = []
    cr_footage.merge(store, quiet, send=sent.append)
    c = db.get_campaign(conn, "b1")
    assert sent == [] and c["joined_at"] == 5.0 and c["brief"] == "whole"
    assert [s["source"] for s in weekly._read_sources()][-1] == "asset:src-b1-Two_b.mp4"
    assert cr_footage.pc_job(store, quiet) == 0


def test_pages_of_campaigns_that_are_never_cut_are_not_opened(tmp_path, monkeypatch):
    from engine import db
    conn, opened = db.connect(tmp_path / "t.db"), []
    dear, url = {"cpm_usd": 1.0, "min_payout_usd": 5}, "https://contentrewards.com/c/campaigns/1"
    for cid, more in (("dear", dear), ("cheap", {"cpm_usd": 1.0, "min_payout_usd": 0.4}), ("mine", {**dear, "own_work": True}),
                      ("owners", {**dear, "joined_by": "owner (Telegram Confirm)"})):
        db.save_campaign(conn, {"id": cid, "name": cid, "status": "picked", "url": url, **more})
    db.save_campaign(conn, {"id": "over", "name": "over", "status": "ended", "url": url})
    monkeypatch.setattr(db, "connect", lambda *a, **k: conn)
    monkeypatch.setattr(cr_footage, "SEEN", tmp_path / "seen.json")
    monkeypatch.setattr(cr_footage, "chrome_up", lambda: True)
    monkeypatch.setattr(cr_footage, "watched", lambda: [{"id": "over", "url": url}, {"id": "new", "url": url}])
    monkeypatch.setattr(cr_footage, "check", lambda c, reader: opened.append(c["id"]) or {})
    assert cr_footage.pc_job(None, lambda *a: None) == 0 and sorted(opened) == ["cheap", "mine", "new", "owners"]


def test_a_huge_file_does_not_hide_the_ones_after_it(tmp_path, monkeypatch):
    monkeypatch.setattr(zipstream, "CHUNK", 1000)
    blob = _zip([("huge.mov", bytes(range(256)) * 200), ("small.mp4", b"ok" * 200)])
    got = zipstream.videos(io.BytesIO(blob), tmp_path, limit=3, max_file=5000)
    assert [p.name for p in got] == ["small.mp4"] and not (tmp_path / "huge.mov").exists()
