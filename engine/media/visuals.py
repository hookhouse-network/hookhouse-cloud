"""Finds images for story scenes, safely.

Order: AI image (if available) -> Wikimedia Commons (public domain / CC0 / CC BY only)
-> Pexels (free license) -> generated title card (always works).
Every image's credit is recorded for the video description.
"""
from __future__ import annotations

import base64
import hashlib
import html
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..config import ROOT, load_env
from .fonts import font_file

# Wikimedia asks automated tools to identify themselves with a contact link.
# Set CONTACT_URL in .env (e.g. your private GitHub repo page). Never put a personal email here.
load_env()                                     # CONTACT_URL must be known before the User-Agent is built
UA = {"User-Agent": f"ClipFactory/0.2 ({os.environ.get('CONTACT_URL', 'personal video project')}) python-requests"}


_PAUSED_UNTIL: dict[str, float] = {}     # host -> time when we may ask again
_LAST_CALL: dict[str, float] = {}
_GAP_S = {"upload.wikimedia.org": 1.0, "commons.wikimedia.org": 1.0}   # polite spacing per host


class RateLimited(requests.RequestException):
    pass


_SESSION: requests.Session | None = None


def session() -> requests.Session:
    """One kept-alive connection pool for all picture/footage requests."""
    global _SESSION
    if _SESSION is None:
        import requests.adapters
        _SESSION = requests.Session()
        adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=8)
        _SESSION.mount("https://", adapter)
        _SESSION.mount("http://", adapter)
    return _SESSION


def _get(url: str, **kwargs) -> requests.Response:
    """GET that respects 'too many requests' (HTTP 429). Waits up to 90 s are honoured and retried (skipping them
    made every picture search silently empty -> a video full of text cards); a long pause (Wikimedia sends
    Retry-After: 600) is remembered and later calls to that host fail fast. A dropped connection is tried twice more
    (28 Dec: on the busy PC an article that exists was reported as missing)."""
    import time
    from urllib.parse import urlparse
    host = urlparse(url).netloc
    headers, timeout = kwargs.pop("headers", UA), kwargs.pop("timeout", 60)
    for attempt in range(3):
        if time.time() < _PAUSED_UNTIL.get(host, 0):
            raise RateLimited(f"{host} asked us to wait; skipping for now")
        wait = _GAP_S.get(host, 0) - (time.time() - _LAST_CALL.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL[host] = time.time()
        try:
            r = session().get(url, headers=headers, timeout=timeout, **kwargs)
        except requests.ConnectionError:
            if attempt == 2:
                raise
            time.sleep(2 + 3 * attempt)
            continue
        if r.status_code != 429:
            return r
        try:
            retry = int(r.headers.get("Retry-After", 5))
        except ValueError:
            retry = 60
        if retry > 90 or attempt == 2:
            _PAUSED_UNTIL[host] = time.time() + retry
            raise RateLimited(f"{host} rate limit: pause {retry}s")
        time.sleep(retry)
    return r
CACHE = ROOT / "data" / "cache" / "images"

# Share-alike (BY-SA) and non-commercial (NC) licenses are excluded on purpose.
SAFE_LICENSE = re.compile(r"^(public domain|pd\b|pd-|cc0|cc by \d|cc-by-\d|cc by$|attribution$)", re.I)
UNSAFE = re.compile(r"(\bsa\b|-sa|share|nc|non-?commercial|nd|fair use|all rights)", re.I)


NOT_A_SCENE = re.compile(r"(chart|graph|plot|diagram|statistic|career|performance|logo|signature|autograph|"
                         r"stamp|postage|philatel|banknote|propaganda|screenshot|screen shot|website|webpage|user interface|"
                         r"icon|coat of arms|flag of|seal of|\.svg|scorecard|table|timeline|infographic)")


@dataclass
class Visual:
    path: Path
    source: str
    credit: str = ""
    license: str = ""
    meta: dict = field(default_factory=dict)


def _strip_html(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def _download(url: str, dest: Path, max_mb: int = 25) -> Path:
    """Download once (cached). Files over max_mb are skipped (huge archive scans)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        r = _get(url, stream=True)
        r.raise_for_status()
        if int(r.headers.get("Content-Length") or 0) > max_mb * 1024 * 1024:
            raise requests.RequestException(f"file too large: {url}")
        data, size = bytearray(), 0
        for chunk in r.iter_content(1 << 16):
            data += chunk
            size += len(chunk)
            if size > max_mb * 1024 * 1024:
                raise requests.RequestException(f"file too large: {url}")
        dest.write_bytes(bytes(data))
    return dest


def commons(params: dict, host: str = "commons.wikimedia.org") -> dict:
    """What Wikimedia Commons (or a Wikipedia) answers. A busy search is an error inside a normal answer: asked once more
    (28 Dec: 7 of 281 answers; the source finder took them for "no such article")."""
    import time
    for wait in (0, 3):
        time.sleep(wait)
        data = _get(f"https://{host}/w/api.php", params=params, timeout=30).json()
        if "error" not in data:
            return data
    raise RateLimited(f"{host} search: {data['error'].get('code')}")


def license_ok(short_name: str) -> bool:
    s = (short_name or "").strip()
    return bool(SAFE_LICENSE.search(s)) and not UNSAFE.search(s)


def wikimedia(query: str, limit: int = 8, min_width: int = 900, download: bool = True,
              width: int = 1280, article: str = "") -> list[Visual]:
    """Free-licence photos. download=False returns candidates only (call fetch() on the one you pick).
    width uses Wikimedia's standard thumbnail sizes (1280/1920) — odd sizes get rate-limited.
    article: the pictures this English Wikipedia article shows, instead of a search."""
    params = {
        "action": "query", "format": "json", "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": width,
        **({"generator": "images", "titles": article, "redirects": 1, "gimlimit": 50} if article else {
            "generator": "search", "gsrnamespace": 6, "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": limit}),
    }
    try:
        data = commons(params, "en.wikipedia.org" if article else "commons.wikimedia.org")
    except (requests.RequestException, ValueError):
        return []
    results = []
    for page in (data.get("query", {}).get("pages", {}) or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        lic = _strip_html(meta.get("LicenseShortName", {}).get("value", ""))
        title_l = page.get("title", "").lower()
        if NOT_A_SCENE.search(title_l):        # charts, logos, signatures... make dull scenes
            continue
        if not license_ok(lic) or info.get("width", 0) < min_width or "image" not in info.get("mime", ""):
            continue
        url = info.get("thumburl") or info.get("url")
        ext = Path(url.split("?")[0]).suffix or ".jpg"
        dest = CACHE / f"wm_{hashlib.md5(url.encode()).hexdigest()}{ext}"
        if download:
            try:
                _download(url, dest)
            except requests.RequestException:
                continue
        artist = _strip_html(meta.get("Artist", {}).get("value", "")) or "Unknown"
        title = page.get("title", "").removeprefix("File:")
        desc = _strip_html(meta.get("ImageDescription", {}).get("value", ""))[:300]
        results.append(Visual(dest, "wikimedia", f'"{title}" by {artist} ({lic}), Wikimedia Commons', lic,
                              {"page": info.get("descriptionurl"), "text": f"{Path(title).stem} {desc}", "url": url}))
    return results


SPECIES = "|".join(f"Template:{t}" for t in ("Speciesbox", "Automatic taxobox", "Taxobox", "Subspeciesbox"))


def animal_pictures(article: str, limit: int = 8) -> list[Visual]:
    """Free pictures of the animal of a Wikipedia article (one with a species table): the article's own first."""
    pages = commons({"action": "query", "format": "json", "redirects": 1, "titles": article, "prop": "templates",
                     "tltemplates": SPECIES}, "en.wikipedia.org").get("query", {}).get("pages", {})
    if not any(p.get("templates") for p in pages.values()):
        return []
    found = {v.credit: v for kw in ({"article": article}, {}) for v in wikimedia(article, min_width=300, download=False, **kw)}
    return list(found.values())[:limit]


def small_copy(url: str) -> Path:
    """A library picture as a small JPEG to draw after (cached): klein takes only pictures smaller than 512x512."""
    name = hashlib.md5(url.encode()).hexdigest()
    dest = CACHE / f"small_{name}.jpg"
    if not dest.exists():
        im = Image.open(_download(url, CACHE / f"wm_{name}{Path(url.split('?')[0]).suffix}")).convert("RGB")
        im.thumbnail((496, 496))
        im.save(dest, quality=92)
    return dest


def fetch(v: Visual) -> Path | None:
    """Download a candidate picked from a download=False search (cached)."""
    if v.path.exists():
        return v.path
    try:
        return _download(v.meta["url"], v.path)
    except (requests.RequestException, KeyError):
        return None


def pexels(query: str, limit: int = 5, download: bool = True) -> list[Visual]:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return []
    try:
        data = session().get("https://api.pexels.com/v1/search", headers={"Authorization": key},
                            params={"query": query, "orientation": "portrait", "per_page": limit}, timeout=30).json()
    except (requests.RequestException, ValueError):
        return []
    out = []
    for p in data.get("photos", []):
        url = p["src"].get("large2x") or p["src"]["original"]
        dest = CACHE / f"px_{p['id']}.jpg"
        if download:
            try:
                _download(url, dest)
            except requests.RequestException:
                continue
        out.append(Visual(dest, "pexels", f"Photo by {p.get('photographer', 'Unknown')} on Pexels", "Pexels License",
                          {"text": p.get("alt") or query, "url": url}))
    return out


def pixabay(query: str, limit: int = 8, download: bool = True, orientation: str = "vertical") -> list[Visual]:
    """Pixabay photos (Pixabay Content License: free for commercial use, no credit required; we credit anyway).
    19 Nov: the photo fallback only had Wikimedia (no Pexels key), so storyboard videos whose free AI pictures ran out
    found nothing and failed ("15/15 scenes had no picture"). Results are cached; files are downloaded, never hotlinked
    (Pixabay API rule)."""
    key = os.environ.get("PIXABAY_API_KEY")
    if not key or not query.strip():
        return []
    try:
        data = session().get("https://pixabay.com/api/", params={
            "key": key, "q": query[:100], "image_type": "photo", "orientation": orientation, "per_page": max(3, limit),
            "safesearch": "true", "min_width": 900}, timeout=30).json()
    except (requests.RequestException, ValueError):
        return []
    out = []
    for h in (data.get("hits") or [])[:limit]:
        url = h.get("largeImageURL") or h.get("webformatURL")
        tags = str(h.get("tags") or "").lower()
        if not url or h.get("isAiGenerated") \
                or re.search(r"\bai\b|ai[- ]generated|ai art|midjourney|stable diffusion|wombo", tags):
            continue                                   # real photos only (Pixabay also hosts AI art: slop look)
        dest = CACHE / f"pb_{h['id']}.jpg"
        if download:
            try:
                _download(url, dest)
            except requests.RequestException:
                continue
        out.append(Visual(dest, "pixabay", f"Image by {h.get('user', 'Unknown')} on Pixabay", "Pixabay Content License",
                          {"text": h.get("tags") or query, "url": url}))
    return out


OPENVERSE_OK = {"cc0": "CC0", "pdm": "Public Domain Mark", "by": "CC BY"}   # owner rule: CC0 / CC-BY with credit only


def openverse(query: str, limit: int = 8, download: bool = False) -> list[Visual]:
    """Openverse (WordPress; 800M+ openly licensed images, no key). Master plan 5.10 layer 3: real licensed media
    where real is better. 21 Nov: Cloudflare's free AI quota is gone by mid-afternoon and Pixabay/Wikimedia alone fail
    'shows this moment' -> word cards. Only CC0 / Public Domain Mark / CC BY (credited); never BY-SA/NC/ND."""
    if not query.strip():
        return []
    try:
        data = session().get("https://api.openverse.org/v1/images/", params={
            "q": query[:100], "license": ",".join(OPENVERSE_OK), "page_size": max(3, limit)},   # mature is off by default
            timeout=30).json()
    except (requests.RequestException, ValueError):
        return []
    out = []
    for h in (data.get("results") or [])[:limit]:
        lic, url = str(h.get("license") or "").lower(), h.get("url")
        if lic not in OPENVERSE_OK or not url or (h.get("width") or 0) < 700:
            continue
        tags = " ".join(t.get("name", "") for t in h.get("tags") or [] if isinstance(t, dict))
        if re.search(r"\bai\b|ai[- ]generated|midjourney|stable diffusion", tags.lower()):
            continue
        title, who = h.get("title") or query, h.get("creator") or "unknown"
        credit = f"\"{title}\" by {who} ({OPENVERSE_OK[lic]}{(' ' + h['license_version']) if h.get('license_version') else ''}) via Openverse"
        dest = CACHE / f"ov_{h.get('id')}.jpg"
        if download:
            try:
                _download(url, dest)
            except requests.RequestException:
                continue
        out.append(Visual(dest, "openverse", credit, OPENVERSE_OK[lic], {"text": f"{title} {tags}", "url": url}))
    return out


INAT_DATASET = "50c9509d-22c7-4a22-a47d-8c48425ef4a7"     # iNaturalist research-grade observations on GBIF
OPEN_MEDIA = {"creativecommons.org/publicdomain/zero/1.0": "CC0", "creativecommons.org/licenses/by/4.0": "CC BY 4.0"}
ANIMALS = re.compile(
    r"\b(lion|lioness|tiger|leopard|cheetah|jaguar|cougar|puma|lynx|bobcat|wolf|wolves|fox|coyote|jackal|hyena|bear|"
    r"panda|elephant|rhino|rhinoceros|hippo|hippopotamus|giraffe|zebra|buffalo|bison|moose|elk|deer|antelope|gazelle|"
    r"wildebeest|camel|kangaroo|koala|wombat|platypus|sloth|armadillo|anteater|monkey|baboon|gorilla|chimpanzee|"
    r"orangutan|lemur|bat|otter|beaver|badger|raccoon|skunk|squirrel|chipmunk|hedgehog|porcupine|rabbit|hare|"
    r"meerkat|mongoose|boar|warthog|eagle|hawk|falcon|owl|vulture|condor|parrot|macaw|penguin|flamingo|pelican|"
    r"heron|crane|stork|swan|goose|duck|hummingbird|peacock|ostrich|emu|crow|raven|albatross|puffin|woodpecker|"
    r"kingfisher|toucan|crocodile|alligator|turtle|tortoise|lizard|iguana|gecko|chameleon|komodo|snake|python|"
    r"cobra|viper|rattlesnake|anaconda|frog|toad|salamander|axolotl|shark|whale|orca|dolphin|seal|walrus|manatee|"
    r"octopus|squid|jellyfish|stingray|manta|seahorse|starfish|crab|lobster|shrimp|eel|salmon|tuna|clownfish|"
    r"pufferfish|anglerfish|coral|butterfly|moth|bee|wasp|ant|termite|beetle|dragonfly|spider|scorpion|mantis)\b",
    re.I)


def _gbif_species(query: str) -> int | None:
    """GBIF backbone key of the animal a picture query names ("red fox hunting in snow" -> Vulpes vulpes)."""
    m = ANIMALS.search(query or "")
    if not m:
        return None
    words = re.findall(r"[a-z]+", query.lower())
    i = words.index(m.group(1).lower()) if m.group(1).lower() in words else len(words) - 1
    for phrase in ([" ".join(words[max(0, i - 1):i + 1])] if i > 0 else []) + [words[i]]:
        try:
            res = session().get("https://api.gbif.org/v1/species/search", params={
                "q": phrase, "qField": "VERNACULAR", "rank": "SPECIES", "status": "ACCEPTED", "limit": 3},
                timeout=30).json().get("results") or []
        except (requests.RequestException, ValueError):
            return None
        for r in res:
            if str(r.get("kingdom", "")).lower() == "animalia" and r.get("nubKey"):
                return int(r["nubKey"])
    return None


def gbif_wildlife(query: str, limit: int = 6, download: bool = False) -> list[Visual]:
    """Real photos of the animal a beat names, from iNaturalist research-grade observations via GBIF (free, no key).
    The licence is checked PER PHOTO (21 Nov: GBIF's record licence filter let 'Copyright by the creator' Flickr photos
    through): only CC0 and CC BY 4.0, credited with the photographer's name. Plan P3b: real where real exists."""
    key = _gbif_species(query)
    if not key:
        return []
    try:
        results = session().get("https://api.gbif.org/v1/occurrence/search", params=[
            ("taxonKey", key), ("datasetKey", INAT_DATASET), ("mediaType", "StillImage"),
            ("basisOfRecord", "HUMAN_OBSERVATION"), ("license", "CC0_1_0"), ("license", "CC_BY_4_0"),
            ("limit", max(10, limit * 3))], timeout=30).json().get("results") or []
    except (requests.RequestException, ValueError):
        return []
    out = []
    for r in results:
        for m in r.get("media") or []:
            if len(out) >= limit:
                return out
            lic_url = re.sub(r"^https?://|/(legalcode)?$", "", str(m.get("license") or "").strip())
            lic = OPEN_MEDIA.get(lic_url)
            url = str(m.get("identifier") or "")
            if not lic or not url.startswith("https://inaturalist-open-data.s3.amazonaws.com/"):
                continue
            url = url.replace("/original.", "/large.")
            who = m.get("creator") or m.get("rightsHolder") or "an iNaturalist observer"
            name = r.get("vernacularName") or r.get("species") or query
            dest = CACHE / f"gbif_{r.get('key')}_{len(out)}.jpg"
            if download:
                try:
                    _download(url, dest)
                except requests.RequestException:
                    continue
            out.append(Visual(dest, "gbif", f"Photo: {who} ({lic}) via iNaturalist / GBIF", lic,
                              {"text": f"{name} {r.get('species', '')} {query}", "url": url}))
            break                                         # one photo per observation: more different animals
    return out


NASA_COPYRIGHT = re.compile(r"©|\(c\)|copyright|getty|reuters|associated press|\bap photo\b", re.I)


def nasa_images(query: str, limit: int = 6, download: bool = False) -> list[Visual]:
    """NASA Image and Video Library (images-api.nasa.gov, no key). NASA media are generally not copyrighted in the US
    and may be used with the credit "NASA"; items that name a copyright holder (agency photos of third parties,
    Getty/AP pictures) are skipped. Real missions, planets, rockets and astronauts for space stories (plan P3b:
    real licensed media where real exists, instead of AI pictures or word cards)."""
    if not query.strip():
        return []
    try:
        items = (session().get("https://images-api.nasa.gov/search", params={
            "q": query[:100], "media_type": "image", "page_size": max(5, limit * 2)}, timeout=30)
            .json().get("collection", {}).get("items") or [])
    except (requests.RequestException, ValueError):
        return []
    out = []
    for it in items:
        if len(out) >= limit:
            break
        d = (it.get("data") or [{}])[0]
        nid = d.get("nasa_id")
        blob = " ".join(str(d.get(k) or "") for k in ("description", "secondary_creator", "photographer", "title"))
        if not nid or NASA_COPYRIGHT.search(blob):
            continue
        try:
            hrefs = [x.get("href", "") for x in session().get(f"https://images-api.nasa.gov/asset/{nid}", timeout=30)
                     .json().get("collection", {}).get("items") or []]
        except (requests.RequestException, ValueError):
            continue
        url = next((h for size in ("~large.jpg", "~orig.jpg", "~medium.jpg") for h in hrefs if h.endswith(size)), "")
        if not url:
            continue
        title = str(d.get("title") or query)
        dest = CACHE / f"nasa_{re.sub(r'[^A-Za-z0-9_-]', '_', nid)[:80]}.jpg"
        if download:
            try:
                _download(url.replace("http://", "https://"), dest)
            except requests.RequestException:
                continue
        out.append(Visual(dest, "nasa", f"\"{title}\" (NASA{', ' + d['center'] if d.get('center') else ''})",
                          "Public domain (NASA)", {"text": f"{title} {_strip_html(str(d.get('description') or ''))[:300]} "
                                                           f"{' '.join(d.get('keywords') or [])}",
                                                   "url": url.replace("http://", "https://")}))
    return out


def met_museum(query: str, limit: int = 4, download: bool = False) -> list[Visual]:
    """The Met Open Access (public-domain objects, CC0). History, art, ancient objects (master plan 5.10)."""
    if not query.strip():
        return []
    base = "https://collectionapi.metmuseum.org/public/collection/v1"
    try:                                               # v1/search was retired on 1 Oct 2026; v1.1/search replaces it
        ids = (session().get(f"{base}.1/search", params={"q": query[:80], "hasImages": "true"}, timeout=30)
               .json().get("objectIDs") or [])[:limit * 3]
    except (requests.RequestException, ValueError):
        return []
    out = []
    for oid in ids:
        if len(out) >= limit:
            break
        try:
            o = session().get(f"{base}/objects/{oid}", timeout=30).json()
        except (requests.RequestException, ValueError):
            continue
        url = o.get("primaryImage") or o.get("primaryImageSmall")
        if not (o.get("isPublicDomain") and url):
            continue
        title = o.get("title") or query
        dest = CACHE / f"met_{oid}.jpg"
        if download:
            try:
                _download(url, dest)
            except requests.RequestException:
                continue
        out.append(Visual(dest, "met_museum", f"\"{title}\", The Metropolitan Museum of Art (Open Access, CC0)", "CC0",
                          {"text": f"{title} {o.get('objectName', '')} {o.get('culture', '')} {o.get('period', '')}",
                           "url": url}))
    return out


def ai_prompt_key(prompt: str, style: str = "") -> tuple[str, str]:
    """The full prompt sent to FLUX and its file key (shared with the GPU batch worker)."""
    full = f"{prompt}, {style}, cinematic lighting, highly detailed, vertical composition".strip(", ")
    return full, hashlib.md5(full.encode()).hexdigest()


def gpu_jobs_from_script(script: dict, style: str = "") -> list[dict]:
    """AI image jobs for the weekly GPU batch (one per 'ai' scene)."""
    jobs = []
    for sc in script.get("scenes", []):
        if sc.get("visual_type") == "ai":
            full, key = ai_prompt_key(sc.get("ai_prompt") or sc.get("visual_query", ""), style)
            jobs.append({"key": key, "prompt": full})
    return jobs


def flux_steps() -> int:
    """Diffusion steps per Cloudflare FLUX.1-schnell picture (settings flux_steps, 1-8, default 4). Each step costs
    9.6 of the 10,000 free daily neurons; schnell is distilled for 1-4 steps, so 8 nearly halved the pictures/day."""
    from ..config import settings
    try:
        return max(1, min(8, int(settings().get("flux_steps", 4))))
    except (TypeError, ValueError):
        return 4


def _local_image(full: str, key: str) -> Visual | None:
    """22 Nov: Cloudflare's free pictures are used up -> the PC's own SD1.5 picture (local_sd: PC only, capped)."""
    from . import local_sd
    done = CACHE / f"sd_{key}.jpg"
    if not (done.exists() and done.stat().st_size > 10_000):
        data = local_sd.draw(full, int(key[:8], 16), (1080, 1920))
        if not data:
            return None
        import io
        done.parent.mkdir(parents=True, exist_ok=True)
        Image.open(io.BytesIO(data)).convert("RGB").save(done, quality=93)
    return Visual(done, local_sd.SOURCE, "AI-generated image", local_sd.CREDIT)


def ai_image(prompt: str, style: str = "", local: bool = True) -> Visual | None:
    """AI image: first look in the weekly GPU batch folder, then Cloudflare's free FLUX, then (local=True) the PC's
    own SD1.5 picture when FLUX's free allowance is used up."""
    from ..ip_guard import scrub                    # 20 Nov: never draw a copyrighted character (strike risk)
    prompt, _ = scrub(prompt)
    full, key = ai_prompt_key(prompt, style)
    batch = ROOT / "data" / "gpu_batch" / f"{key}.png"
    if batch.exists():
        return Visual(batch, "ai_flux_batch", "AI-generated image", "Own (FLUX.1-schnell, Apache 2.0)")
    done = CACHE / f"cf_{key}.jpg"                     # 22 Nov: a retried/remade video asked again for pictures it
    if done.exists() and done.stat().st_size > 10_000:  # already had (same prompt + style), spending the daily quota
        return Visual(done, "ai_flux_cloudflare", "AI-generated image", "Own (FLUX.1-schnell, Apache 2.0)")
    if local and (CACHE / f"sd_{key}.jpg").exists():   # drawn on the PC for this very prompt before: no new call
        return _local_image(full, key)
    acct, token = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
    from .. import storyboard
    if not (acct and token) or not storyboard._open("cloudflare"):   # used up today: no call per scene
        return _local_image(full, key) if local else None
    try:
        r = requests.post(
            f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/black-forest-labs/flux-1-schnell",
            headers={"Authorization": f"Bearer {token}"}, json={"prompt": full, "steps": flux_steps()}, timeout=120)
        data = r.json()
        img_b64 = (data.get("result") or {}).get("image")
    except (requests.RequestException, ValueError):
        return None
    codes = [e.get("code") for e in data.get("errors") or [] if isinstance(e, dict)]
    if r.status_code == 410 or 5028 in codes:          # 22 Nov: a retired model fails loudly, not once per scene
        storyboard._retired("@cf/black-forest-labs/flux-1-schnell", r.status_code, str(data.get("errors")))
        storyboard._block("cloudflare")
        return None
    if r.status_code == 429 or 4006 in codes:
        # 21 Nov: "used up your daily free allocation of 10,000 neurons" was swallowed, so the NoPictures rule never
        # fired and story videos were made with word cards (then held). Mark it; the video waits for the reset.
        storyboard._block("cloudflare")
        # 5 Dec: the allowance is a rolling 24 hours (Cloudflare's usage records), not a 00:00 UTC reset; the hourly
        # test call (storyboard._probe) finds the moment older use expires
        print("AI pictures: Cloudflare's free allowance is used up (rolling 24 hours); testing again every "
              f"{storyboard.PROBE_S // 60} minutes")
        return None
    if not img_b64:
        return None
    dest = CACHE / f"cf_{key}.jpg"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(base64.b64decode(img_b64))
    return Visual(dest, "ai_flux_cloudflare", "AI-generated image", "Own (FLUX.1-schnell, Apache 2.0)")


def title_card(text: str, palette: list[str], dest: Path, language: str = "en",
               size: tuple[int, int] = (1080, 1920)) -> Visual:
    """Always-available fallback: gradient card with big text (no outside images)."""
    w, h = size
    top, bottom = palette[0], palette[1] if len(palette) > 1 else "#333333"

    def rgb(c):
        c = c.lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))

    k = np.linspace(0, 1, h)[:, None, None]
    grad = np.array(rgb(top))[None, None, :] * (1 - k) + np.array(rgb(bottom))[None, None, :] * k
    img = Image.fromarray(np.repeat(grad, w, axis=1).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(font_file("Hind" if language == "hi" else "Oswald")), 110)
    words, lines, cur = text.split(), [], ""
    for word in words:
        if len(cur + " " + word) > 14 and cur:
            lines.append(cur)
            cur = word
        else:
            cur = (cur + " " + word).strip()
    lines.append(cur)
    y = h // 2 - len(lines) * 70
    for line in lines[:5]:
        tw = draw.textlength(line, font=font)
        draw.text(((w - tw) / 2, y), line, font=font, fill="white", stroke_width=6, stroke_fill="black")
        y += 140
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, quality=92)
    return Visual(dest, "title_card", "", "Own")


@lru_cache(maxsize=1)
def _embedder():
    from ..memory.store import make_embedder
    from ..config import settings
    return make_embedder(settings()["memory"].get("embedding_model"))


def best_match(candidates: list[Visual], scene_text: str, used: set) -> tuple[Visual | None, float]:
    """Pick the candidate whose title/description best matches the scene."""
    fresh = [c for c in candidates if c.path not in used]
    if not fresh:
        return None, 0.0
    emb = _embedder()
    q = emb.encode([scene_text], is_query=True)[0]
    docs = emb.encode([c.meta.get("text", c.credit) for c in fresh])
    scores = docs @ q
    i = int(np.argmax(scores))
    return fresh[i], float(scores[i])


def ai_image_available() -> bool:
    return bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN")) or         (ROOT / "data" / "gpu_batch").exists()
