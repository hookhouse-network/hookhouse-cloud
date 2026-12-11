"""File storage in the private GitHub repo's releases (free, no card; each file up to 2 GB, no total-size limit per
GitHub's docs). Used for the encrypted state bundle and the finished video folders."""
from __future__ import annotations

import os
import time

import requests

API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
# 6 Dec 17:18: one GitHub 502 while listing the videos release (right after an upload) cost the PC maker its round, and
# the same answer in a cloud run's state pull costs the whole run; GitHub's 5xx answers are usually gone seconds later.
# Reads are asked again (uploads have their own retries in pc_outbox).
GET_BUSY = (502, 503, 504)
GET_RETRY_S = (3, 10)
GONE_WAIT_S = (5, 20)        # 11 Dec: an asset being replaced (delete, then upload) is listed again
TMP = "tmp."                 # 11 Dec: uploads go up as tmp.<ms>.<name> and are renamed when complete


class StoreError(RuntimeError):
    pass


# 18 Nov (owner approved): the CODE runs in a public repo (unlimited free Actions minutes, 4-core machines) while
# the memory bundle, videos and campaign footage stay in the PRIVATE repo's releases (STORE_REPO + STORE_TOKEN).
def repo() -> str:
    """Where files are stored (the private repo)."""
    r = os.environ.get("STORE_REPO") or os.environ.get("HOOKHOUSE_REPO") or os.environ.get("GITHUB_REPOSITORY", "")
    if not r:
        raise StoreError("no repository set (STORE_REPO, HOOKHOUSE_REPO or GITHUB_REPOSITORY)")
    return r


def code_repo() -> str:
    """Where the cloud runs are started (the public code repo)."""
    r = os.environ.get("CODE_REPO") or os.environ.get("GITHUB_REPOSITORY") or os.environ.get("HOOKHOUSE_REPO", "")
    if not r:
        raise StoreError("no code repository set (CODE_REPO or GITHUB_REPOSITORY)")
    return r


_CLI_TOKEN = ""              # the GitHub CLI's token, once read (this process)


def token() -> str:
    """24 Nov: every Store asked the GitHub CLI again; under load `gh auth token` took 8 s and once timed out (20 s),
    and the PC helper stopped with "no GitHub token". The CLI's answer is kept for the process (the helper restarts
    with every code update anyway)."""
    global _CLI_TOKEN
    t = (os.environ.get("STORE_TOKEN") or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
         or os.environ.get("HOOKHOUSE_GH_TOKEN", ""))
    if not t and _CLI_TOKEN:
        return _CLI_TOKEN
    if not t:                                    # the PC helper: the GitHub CLI login made during cloud setup
        import subprocess
        from .setup import _gh
        for wait in (60, 90):                    # 25 Nov: 20 s ran out while the PC rendered -> "no GitHub token"
            try:
                t = subprocess.run([_gh(), "auth", "token"], capture_output=True, text=True,
                                   timeout=wait).stdout.strip()
            except Exception as e:  # noqa: BLE001
                print(f"gh auth token: {type(e).__name__}: {e}")
                t = ""
            if t:
                break
        _CLI_TOKEN = t or None                   # an empty answer is never cached: the next call asks again
    if not t:
        raise StoreError("no GitHub token (GITHUB_TOKEN in Actions, GH_TOKEN on the PC)")
    return t


class Store:
    def __init__(self, session=None, repository: str | None = None, gh_token: str | None = None):
        self.s = session or requests.Session()
        self.repo = repository or repo()
        self.h = {"Authorization": f"Bearer {gh_token or token()}", "Accept": "application/vnd.github+json",
                  "X-GitHub-Api-Version": "2022-11-28"}
        self._rel: dict[str, dict] = {}

    def _get(self, url: str, **kw):
        """A GET asked again after a busy answer (502/503/504); any other answer is returned as it is."""
        for wait in GET_RETRY_S + (None,):
            r = self.s.get(url, **kw)
            if r.status_code not in GET_BUSY or wait is None:
                return r
            time.sleep(wait)

    # ----- releases -----
    def release(self, tag: str) -> dict:
        if tag in self._rel:
            return self._rel[tag]
        r = self._get(f"{API}/repos/{self.repo}/releases/tags/{tag}", headers=self.h, timeout=30)
        if r.status_code == 404:
            r = self.s.post(f"{API}/repos/{self.repo}/releases", headers=self.h, timeout=30,
                            json={"tag_name": tag, "name": f"HookHouse {tag}", "prerelease": True,
                                  "body": "Managed by HookHouse (state / finished videos). Do not edit by hand."})
            if r.status_code == 422 and "already_exists" in r.text:     # 18 Nov: farm machines raced to create it
                r = self._get(f"{API}/repos/{self.repo}/releases/tags/{tag}", headers=self.h, timeout=30)
        if r.status_code not in (200, 201):
            raise StoreError(f"release {tag}: {r.status_code} {r.text[:200]}")
        self._rel[tag] = r.json()
        return self._rel[tag]

    def assets(self, tag: str, raw: bool = False) -> dict[str, dict]:
        """The release's finished assets by name. 11 Dec: an upload that GitHub answered with a 500 stays listed as
        state "starter" and every download of it is a 404; the cloud read that broken state.bin for a day and every
        run failed. Unfinished assets and the temporary upload names (TMP) are left out unless raw=True."""
        rel = self.release(tag)
        out, page = {}, 1
        while True:
            r = self._get(f"{API}/repos/{self.repo}/releases/{rel['id']}/assets", headers=self.h, timeout=30,
                          params={"per_page": 100, "page": page})
            if r.status_code != 200:
                raise StoreError(f"assets {tag}: {r.status_code}")
            batch = r.json()
            out.update({a["name"]: a for a in batch
                        if raw or (a.get("state", "uploaded") == "uploaded" and not a["name"].startswith(TMP))})
            if len(batch) < 100:
                return out
            page += 1

    def get(self, tag: str, name: str) -> bytes | None:
        """The asset's bytes, None when there is no such asset. 11 Dec: a save replaces an asset (delete, then
        upload), so a reader that listed the old one got "download state.bin: 404"; a 404 lists the assets again
        and takes the new copy (GONE_WAIT_S apart). Other refusals raise at once."""
        for wait in GONE_WAIT_S + (None,):
            a = self.assets(tag).get(name)
            if not a:
                return None
            r = self._get(f"{API}/repos/{self.repo}/releases/assets/{a['id']}", timeout=300,
                          headers=dict(self.h, Accept="application/octet-stream"))
            if r.status_code == 200:
                return r.content
            if r.status_code != 404 or wait is None:
                raise StoreError(f"download {name}: {r.status_code}")
            time.sleep(wait)

    def delete(self, tag: str, name: str) -> bool:
        a = self.assets(tag, raw=True).get(name)
        if not a:
            return False
        r = self.s.delete(f"{API}/repos/{self.repo}/releases/assets/{a['id']}", headers=self.h, timeout=30)
        return r.status_code == 204

    def put(self, tag: str, name: str, data: bytes, content_type: str = "application/octet-stream") -> dict:
        """Upload under a temporary name, then swap it in: delete the old asset and rename the new one (11 Dec).
        Before, the old asset was deleted first, so an upload that failed (GitHub 500, 10 Dec) left no good copy."""
        rel = self.release(tag)
        for old in [n for n in self.assets(tag, raw=True) if n.startswith(TMP) and n.endswith("." + name)]:
            self.delete(tag, old)                    # a temporary copy left by an upload that died
        for attempt in range(3):
            tmp = f"{TMP}{int(time.time() * 1000)}{attempt or ''}.{name}"
            r = self.s.post(f"{UPLOADS}/repos/{self.repo}/releases/{rel['id']}/assets", params={"name": tmp},
                            headers=dict(self.h, **{"Content-Type": content_type}), data=data, timeout=900)
            if not (r.status_code == 422 and "already_exists" in r.text and attempt < 2):
                break                                # (422: another writer took this temporary name)
        if r.status_code not in (200, 201):
            self.delete(tag, tmp)                    # a half upload never stays behind (it reads as missing anyway)
            raise StoreError(f"upload {name}: {r.status_code} {r.text[:200]}")
        new = r.json()
        for attempt in range(3):
            self.delete(tag, name)                   # GitHub refuses two assets with the same name
            u = self.s.patch(f"{API}/repos/{self.repo}/releases/assets/{new['id']}", headers=self.h, timeout=30,
                             json={"name": name})
            if u.status_code == 200:
                return u.json()
            if not (u.status_code == 422 and attempt < 2):    # another writer put the name back in between
                break
        raise StoreError(f"upload {name}: renaming the new copy failed ({u.status_code} {u.text[:200]}); "
                         f"it is kept as {tmp}")
