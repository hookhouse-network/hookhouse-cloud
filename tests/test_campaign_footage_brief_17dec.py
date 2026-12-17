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
