"""The first few videos out of a shared folder's ZIP download, read as it streams (17 Dec).

Campaign briefs often share footage as a Dropbox folder (Bill Pay London Show: a 2.48 GB folder). Dropbox serves a
public folder only as one ZIP built on the fly (no byte ranges, sizes written AFTER each file in a "data descriptor"),
so the files are taken out while it downloads and the download stops once enough are saved: light on disk, memory
and time. A stored file's end is found by its descriptor, accepted only when its size equals the bytes read and its
CRC-32 equals the data's (a "PK\\x07\\x08" inside a video can't pass both). Deflated files end where zlib says."""
from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path

LOCAL = 0x04034B50
DESC = b"PK\x07\x08"
NEED = 28                                               # a zip64 descriptor (24) + the next record's "PK.."
VIDEO = re.compile(r"\.(mp4|mov|m4v|webm|mkv)$", re.I)
CHUNK = 1 << 20


class _Stream:
    """A byte stream with push-back (the bytes read past a file's end belong to the next header)."""

    def __init__(self, raw):
        self.raw, self.buf, self.read_total = raw, b"", 0

    def read(self, n: int) -> bytes:
        while len(self.buf) < n:
            b = self.raw.read(max(CHUNK, n - len(self.buf)))
            if not b:
                break
            self.read_total += len(b)
            self.buf += b
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def more(self) -> bytes:
        if self.buf:
            out, self.buf = self.buf, b""
            return out
        b = self.raw.read(CHUNK) or b""
        self.read_total += len(b)
        return b

    def unread(self, b: bytes) -> None:
        self.buf = b + self.buf


def _zip64_sizes(extra: bytes, csize: int, usize: int) -> tuple[int, int]:
    i = 0
    while i + 4 <= len(extra):
        tag, size = struct.unpack("<HH", extra[i:i + 4])
        body = extra[i + 4:i + 4 + size]
        if tag == 0x0001:
            vals, j = [], 0
            for cur in (usize, csize):
                if cur == 0xFFFFFFFF and j + 8 <= len(body):
                    vals.append(struct.unpack("<Q", body[j:j + 8])[0])
                    j += 8
                else:
                    vals.append(cur)
            return vals[1], vals[0]
        i += 4 + size
    return csize, usize


def _stored_with_descriptor(s: _Stream, out, limit: int, keep_max: int) -> bool:
    """Copy a stored entry whose size comes after it; True when its end was found (and checked)."""
    crc, n, pend = 0, 0, b""
    while n <= limit:
        chunk = s.more()
        if not chunk:
            return False
        pend += chunk
        start = 0
        while True:
            i = pend.find(DESC, start)
            if i < 0 or len(pend) - i < NEED:
                break
            d_crc, cs32 = struct.unpack("<II", pend[i + 4:i + 12])
            cs64 = struct.unpack("<Q", pend[i + 8:i + 16])[0]
            # 16-byte or zip64 24-byte descriptor: the size must match AND the next zip record must follow it
            skip = (16 if cs32 == n + i and pend[i + 16:i + 18] == b"PK" else
                    24 if cs64 == n + i and pend[i + 24:i + 26] == b"PK" else 0)
            if skip and d_crc == zlib.crc32(pend[:i], crc):
                if out:
                    out.write(pend[:i])
                s.unread(pend[i + skip:])
                return True
            start = i + 1
        keep = min(len(pend), NEED - 1)                # a descriptor may start in this chunk's last bytes
        if i >= 0 and len(pend) - i < NEED:
            keep = len(pend) - i
        body, pend = pend[:len(pend) - keep], pend[len(pend) - keep:]
        if out and n <= keep_max:
            out.write(body)
        crc, n = zlib.crc32(body, crc), n + len(body)
    return False


def _deflated(s: _Stream, out, csize: int | None) -> bool:
    z = zlib.decompressobj(-15)
    left = csize if csize is not None else -1
    while not z.eof:
        b = s.more() if left < 0 else s.read(min(CHUNK, left))
        if not b:
            return False
        data = z.decompress(b)
        if out:
            out.write(data)
        if left >= 0:
            left -= len(b)
    if z.unused_data:
        s.unread(z.unused_data)
    return True


def videos(raw, dest: Path, limit: int = 3, max_file: int = 600 << 20, max_read: int = 1500 << 20,
           skip: set | None = None) -> list[Path]:
    """raw: the ZIP as a byte stream (e.g. requests' response.raw). Saves up to `limit` video files of at most
    `max_file` bytes into dest, reading at most about `max_read` bytes in all. skip: file names already taken."""
    dest.mkdir(parents=True, exist_ok=True)
    s, saved = _Stream(raw), []
    while len(saved) < limit and s.read_total < max_read:
        head = s.read(30)
        if len(head) < 30 or struct.unpack("<I", head[:4])[0] != LOCAL:
            break                                         # the central directory (or the end): no more files
        _v, flag, method, _t, _d, _crc, csize, usize, nlen, xlen = struct.unpack("<HHHHHIIIHH", head[4:30])
        name = s.read(nlen).decode("utf-8", "replace")
        csize, usize = _zip64_sizes(s.read(xlen), csize, usize)
        later = bool(flag & 0x08)                         # sizes come after the data (Dropbox)
        if flag & 0x01 or method not in (0, 8):
            break                                         # encrypted or an unknown packing: stop with what we have
        base = Path(name).name
        want = (bool(VIDEO.search(base)) and not {base, re.sub(r"[^\w.\-]", "_", base)} & set(skip or ())
                and (later or usize <= max_file))
        out_path = dest / re.sub(r"[^\w.\- ]", "_", base) if want else None
        f = open(out_path, "wb") if out_path else None
        try:
            if method == 8:
                ok = _deflated(s, f, None if later else csize)
                if ok and later:                          # the descriptor after a deflated file (signature optional)
                    d = s.read(4)
                    s.read(12 if d == DESC else 8)
            elif later:
                ok = _stored_with_descriptor(s, f, max_read, max_file)
            else:
                left = csize
                while left > 0:
                    b = s.read(min(CHUNK, left))
                    if not b:
                        break
                    if f:
                        f.write(b)
                    left -= len(b)
                ok = left == 0
        finally:
            if f:
                f.close()
        if not ok:
            if out_path:
                out_path.unlink(missing_ok=True)
            break
        if out_path:
            if out_path.stat().st_size > max_file or out_path.stat().st_size == 0:
                out_path.unlink(missing_ok=True)
            else:
                saved.append(out_path)
    return saved


def dropbox_folder(url: str, dest: Path, limit: int = 3, session=None, skip: set | None = None,
                   max_read: int = 1500 << 20) -> list[Path]:
    """A public Dropbox folder link -> up to `limit` of its videos saved in dest."""
    import requests
    s = session or requests
    link = re.sub(r"([?&])dl=0", r"\1dl=1", url) if "dl=0" in url else url + ("&" if "?" in url else "?") + "dl=1"
    with s.get(link, stream=True, timeout=120) as r:
        r.raise_for_status()
        if "zip" not in (r.headers.get("Content-Type") or ""):
            raise RuntimeError("the Dropbox link did not give a folder download (is it public?)")
        r.raw.decode_content = False
        return videos(r.raw, dest, limit=limit, skip=skip, max_read=max_read)


DROPBOX_FOLDER = re.compile(r"dropbox\.com/(scl/fo|sh)/", re.I)
