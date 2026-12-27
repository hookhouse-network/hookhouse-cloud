"""Colour sort: an oddly-satisfying Brain Snack format (owner 21 Nov, S3: "we need more self satisfactory content";
plan P3r step 3, the first picture-free Short made end to end with HyperFrames).

A grid of shuffled colour tiles sorts into a rainbow, one swap at a time: fast from the first swap (15 Dec),
then the last three swaps slow down again ("wait for the last tile"). Every swap is a pluck that climbs with the
progress; the finished rainbow gets a chord and a ripple; then the tiles fly back to the start, so the video loops.

Drawn as HTML + CSS keyframes (no GSAP, no pictures, no AI) and rendered by HyperFrames (Apache-2.0) on the PC; the
sound is our own synth (engine/snack/audio.py). The same spec always gives the same video."""
from __future__ import annotations

import colorsys
import random
from pathlib import Path

from . import audio as au

W, H = 1080, 1920
LAYOUTS = [(6, 9), (7, 11), (8, 13)]
PICTURE_LAYOUTS = [(6, 7), (7, 8), (8, 9)]
PICTURE_SWAPS_S = 11.0
TOP, BOTTOM, SIDE, GAP = 420, 150, 70, 12
# 15 Dec: colour sort kept 20 % of viewers past the start (multiply / spiral 42-43 %; 30 days, YouTube). It opened
# on a still grid for 0.55 s and its first swaps were its slowest (0.40 s); viewers decide in the first 1-3 s. Now the
# tiles move at 0.15 s and fast from the first swap; only the last three swaps slow down (the suspense).
INTRO_S, WAVE_S, BACK_S = 0.15, 1.4, 0.7
FAST, SLOW = 0.16, 0.085                        # first and fastest swap length (s)
# The words on screen: a question the last three swaps answer (an open loop), not "Watch it sort itself" (passive;
# a viewer: "the only way it would be sorting itself is if you created the algorithm"). No emoji (drawn by Chrome).
HOOKS = ("Which colour lands LAST?", "Guess the LAST tile to land", "Can you call the last colour?")


PICTURE_HOOKS = ("What is it? Guess before 50%", "Guess the picture before 100%", "Who sees what it is first?")


def hook_for(spec: dict) -> str:
    hooks = PICTURE_HOOKS if spec.get("shape") else HOOKS
    return str(spec.get("hook") or hooks[int(spec.get("seed") or 0) % len(hooks)])


SUSPENSE = (0.38, 0.55, 0.8)                    # the last three swaps


def _tile_size(cols: int, rows: int) -> int:
    return int(min((W - 2 * SIDE - (cols - 1) * GAP) / cols, (H - TOP - BOTTOM - (rows - 1) * GAP) / rows))


def _xy(pos: int, cols: int, rows: int) -> tuple[float, float]:
    s = _tile_size(cols, rows)
    grid_w, grid_h = cols * s + (cols - 1) * GAP, rows * s + (rows - 1) * GAP
    x0, y0 = (W - grid_w) / 2, TOP + (H - TOP - BOTTOM - grid_h) / 2
    r, c = divmod(pos, cols)
    return round(x0 + c * (s + GAP), 1), round(y0 + r * (s + GAP), 1)


def colour(k: int, n: int, hue_shift: float) -> str:
    """Tile k of n in the finished rainbow (k = its sorted position)."""
    r, g, b = colorsys.hls_to_rgb((hue_shift + 0.86 * k / max(1, n - 1)) % 1.0, 0.58, 0.82)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


def plan(spec: dict) -> dict:
    """Swap sequence and timings. order[p] = the tile standing at position p; tile k belongs at position k."""
    rng = random.Random(spec["seed"])
    layouts = PICTURE_LAYOUTS if spec.get("shape") else LAYOUTS
    cols, rows = layouts[int(spec.get("layout", 0)) % len(layouts)]
    n = cols * rows
    order = list(range(n))
    while True:
        rng.shuffle(order)
        if sum(1 for p, k in enumerate(order) if p == k) <= n // 12:        # almost nothing already in place
            break
    start = list(order)
    swaps = []                                       # (position a, position b): selection by position
    cur = list(order)
    where = {k: p for p, k in enumerate(cur)}
    turn = list(range(n))
    if spec.get("shape"):
        turn.sort(key=lambda p: -abs(p // cols - (rows - 1) / 2) - abs(p % cols - (cols - 1) / 2) + rng.random())
    for p in turn:
        if cur[p] != p:
            q = where[p]
            swaps.append((p, q))
            cur[p], cur[q] = cur[q], cur[p]
            where[cur[q]], where[cur[p]] = q, p
    assert cur == list(range(n))
    m = len(swaps)
    lengths = []
    for i in range(m):
        if i >= m - len(SUSPENSE):
            lengths.append(SUSPENSE[i - (m - len(SUSPENSE))])
        else:
            lengths.append(FAST * (SLOW / FAST) ** (i / max(1, m - len(SUSPENSE) - 1)))
    if spec.get("shape"):
        k = PICTURE_SWAPS_S / sum(lengths[:-len(SUSPENSE)])
        lengths = [d * k for d in lengths[:-len(SUSPENSE)]] + lengths[-len(SUSPENSE):]
    moves, t = [], INTRO_S
    for (a, b), d in zip(swaps, lengths):
        d = round(d, 3)                              # rounded first, so one move ends exactly where the next starts
        moves.append({"t": round(t, 3), "d": d, "a": a, "b": b})
        t = round(t + d, 3)
    t_done = round(t, 3)
    total = round(t_done + WAVE_S + BACK_S, 3)
    return {"cols": cols, "rows": rows, "n": n, "start": start, "moves": moves, "t_done": t_done, "total": total,
            "hue_shift": float(spec.get("hue_shift", 0.0)), "size": _tile_size(cols, rows)}


def tracks(p: dict) -> dict[int, list[tuple[float, float, float, float]]]:
    """Per tile: keyframes (time, x, y, scale), starting and ending at its start position (the loop)."""
    cols, rows, n = p["cols"], p["rows"], p["n"]
    pos = {k: i for i, k in enumerate(p["start"])}           # tile -> position
    keys = {k: [(0.0, *_xy(pos[k], cols, rows), 1.0)] for k in range(n)}
    for mv in p["moves"]:
        ka = next(k for k, v in pos.items() if v == mv["a"])
        kb = next(k for k, v in pos.items() if v == mv["b"])
        for k, src, dst in ((ka, mv["a"], mv["b"]), (kb, mv["b"], mv["a"])):
            keys[k].append((mv["t"], *_xy(src, cols, rows), 1.0))
            keys[k].append((round(mv["t"] + mv["d"] * 0.5, 3), *_mid(src, dst, cols, rows), 1.12))
            keys[k].append((round(mv["t"] + mv["d"], 3), *_xy(dst, cols, rows), 1.0))
        pos[ka], pos[kb] = mv["b"], mv["a"]
    for k in range(n):                                       # ripple across the finished rainbow
        r, c = divmod(k, cols)
        t0 = round(p["t_done"] + 0.05 + 0.6 * (r + c) / max(1, rows + cols - 2), 3)
        x, y = _xy(k, cols, rows)
        keys[k] += [(t0, x, y, 1.0), (round(t0 + 0.18, 3), x, y, 1.16), (round(t0 + 0.4, 3), x, y, 1.0)]
        back = round(p["total"] - BACK_S, 3)
        if keys[k][-1][0] < back:
            keys[k].append((back, x, y, 1.0))
        keys[k].append((p["total"], *_xy(p["start"].index(k), cols, rows), 1.0))
    return keys


def picture(shape: str, p: dict):
    """The finished picture behind the tiles, on a bright two-colour ground (BGR, as large as the grid)."""
    import cv2
    import numpy as np

    from .canvas import vertical_bg
    from .multiply import _picture
    w, h = (p["cols"] * (p["size"] + GAP) - GAP, p["rows"] * (p["size"] + GAP) - GAP)
    img = cv2.resize(_picture(shape), None, fx=0.88, fy=0.88, interpolation=cv2.INTER_AREA)
    y, x = (img.shape[0] - h) // 2, (img.shape[1] - w) // 2
    img = img[y:y + h, x:x + w].astype(np.float32)
    a = img[..., 3:] / 255
    ground = vertical_bg(colour(0, 10, p["hue_shift"]), colour(3, 10, p["hue_shift"]), w, h)
    return (img[..., :3] * a + ground * (1 - a)).astype(np.uint8)


def _mid(a: int, b: int, cols: int, rows: int) -> tuple[float, float]:
    (xa, ya), (xb, yb) = _xy(a, cols, rows), _xy(b, cols, rows)
    return round((xa + xb) / 2, 1), round((ya + yb) / 2 - 18, 1)     # a small hop over the grid


def html(p: dict, hook: str = HOOKS[0], answer: str = "") -> str:
    total, s = p["total"], p["size"]
    x0, y0 = _xy(0, p["cols"], p["rows"])
    css, tiles = [], []
    for k, keys in tracks(p).items():
        frames, last = [], -1.0
        for t, x, y, sc in keys:
            pct = round(100.0 * t / total, 4)
            if pct <= last:                                     # keyframes must move forward in time
                pct = round(last + 0.0001, 4)
            last = pct
            frames.append(f"{pct}%{{transform:translate({x}px,{y}px) scale({sc});"
                          "animation-timing-function:cubic-bezier(.45,0,.25,1)}")
        css.append(f"@keyframes k{k}{{{''.join(frames)}}}")
        x, y = _xy(k, p["cols"], p["rows"])
        face = f"url(assets/picture.png) {x0 - x:.1f}px {y0 - y:.1f}px" if answer else colour(k, p["n"], p["hue_shift"])
        tiles.append(f'<div id="t{k}" class="clip tile" data-start="0" data-duration="{total}" '
                     f'style="background:{face};animation:k{k} {total}s linear 0s 1 both"></div>')
    m = len(p["moves"])
    bar = " ".join(f"{round(100.0 * (mv['t'] + mv['d']) / total, 4)}%{{width:{round(100.0 * (i + 1) / m, 2)}%}}"
                   for i, mv in enumerate(p["moves"]))
    count = " ".join(f"{round(100.0 * (mv['t'] + mv['d']) / total, 4)}%{{--n:{100 * (i + 1) // m}}}"
                     for i, mv in enumerate(p["moves"]))
    meter = f'<p id="meter" class="clip" data-start="0" data-duration="{total}"></p>' if answer else ""
    done_top, done_size = (385, min(120, 1500 // len(answer))) if answer else (300, 64)
    done_pct = round(100.0 * p["t_done"] / total, 4)
    back_pct = round(100.0 * (total - BACK_S) / total, 4)            # loop: the last frame = the first frame
    gone_pct = round(100.0 * (total - BACK_S / 2) / total, 4)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <style>
    html, body {{ margin: 0; background: #101321; }}
    #root {{ position: relative; width: {W}px; height: {H}px; overflow: hidden; background: #101321; }}
    #bg {{ position: absolute; inset: 0; background: radial-gradient(circle at 50% 55%, #22284a 0%, #101321 70%); }}
    .tile {{ position: absolute; left: 0; top: 0; width: {s}px; height: {s}px; border-radius: {int(s * 0.2)}px;
             box-shadow: inset 0 -{max(3, s // 18)}px 0 rgba(0,0,0,.18), 0 6px 14px rgba(0,0,0,.35); }}
    #hook {{ position: absolute; left: 60px; right: 60px; top: 150px; margin: 0; text-align: center; color: #fff;
             font-family: "Montserrat", sans-serif; font-weight: 900; font-size: 92px; line-height: 1.05; }}
    /* the hook shows from frame 0 (readable at once) and stays: the last frame equals the first (loop) */
    #track {{ position: absolute; left: 140px; right: 140px; bottom: 70px; height: 16px; border-radius: 8px;
              background: rgba(255,255,255,.12); overflow: hidden; }}
    #fill {{ height: 100%; width: 0; border-radius: 8px; background: linear-gradient(90deg,#ff5e7e,#ffd23f,#3ee08f,#4cc3ff,#a46bff);
             animation: bar {total}s steps(1, end) 0s 1 both; }}
    @property --n {{ syntax: "<integer>"; inherits: false; initial-value: 0; }}
    #meter {{ position: absolute; left: 0; right: 0; bottom: 100px; text-align: center; color: #fff; margin: 0;
              font-family: "Montserrat", sans-serif; font-weight: 900; font-size: 84px;
              counter-reset: n var(--n); animation: count {total}s steps(1, end) 0s 1 both; }}
    #meter::after {{ content: counter(n) "%"; }}
    @keyframes count {{ 0%{{--n:0}} {count} {back_pct}%{{--n:100;animation-timing-function:linear}} 100%{{--n:0}} }}
    #done {{ position: absolute; left: 0; right: 0; top: {done_top}px; text-align: center; color: #ffd23f; margin: 0;
             font-family: "Montserrat", sans-serif; font-weight: 900; font-size: {done_size}px;
             animation: pop {total}s linear 0s 1 both; }}
    @keyframes bar {{ 0%{{width:0%}} {bar} {back_pct}%{{width:100%;animation-timing-function:linear}} 100%{{width:0%}} }}
    @keyframes pop {{ 0%{{opacity:0;transform:scale(.6)}} {done_pct}%{{opacity:0;transform:scale(.6)}}
                     {round(done_pct + 2.5, 4)}%{{opacity:1;transform:scale(1.08)}} {round(done_pct + 4.5, 4)}%{{opacity:1;transform:scale(1)}}
                     {back_pct}%{{opacity:1;transform:scale(1)}} {gone_pct}%{{opacity:0;transform:scale(1)}}
                     100%{{opacity:0;transform:scale(.6)}} }}
    {''.join(css)}
  </style>
</head>
<body>
  <div id="root" data-composition-id="main" data-no-timeline data-start="0" data-duration="{total}"
       data-width="{W}" data-height="{H}">
    <div id="bg" class="clip" data-start="0" data-duration="{total}"></div>
    <h1 id="hook" class="clip" data-start="0" data-duration="{total}">{hook}</h1>
    <p id="done" class="clip" data-start="0" data-duration="{total}">{answer or "100% sorted"}</p>
    {''.join(tiles)}
    {meter}
    <div id="track" class="clip" data-start="0" data-duration="{total}"><div id="fill"></div></div>
  </div>
</body>
</html>
"""


def render(spec: dict, work: Path, log=print, hf=None) -> dict:
    """Silent video at work/anim.mp4 (HyperFrames); returns the info the soundtrack and the maker need."""
    if hf is None:
        from ..media import hyperframes as hf
    p, shape, assets = plan(spec), spec.get("shape"), None
    if shape:
        import cv2
        work.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(work / "picture.png"), picture(shape, p))
        assets = {"picture.png": work / "picture.png"}
    answer = f"{shape.capitalize()}!" if shape else ""
    project = hf.write_project(work / "hf", html(p, hook_for(spec), answer), assets)
    hf.render(project, work / "anim.mp4", log=log)
    log(f"  colour sort: {p['n']} tiles, {len(p['moves'])} swaps, sorted at {p['t_done']}s of {p['total']}s")
    return {"total": p["total"], "t_done": p["t_done"], "swaps": len(p["moves"]), "tiles": p["n"],
            "moves": [(mv["t"], (i + 1) / len(p["moves"])) for i, mv in enumerate(p["moves"])],
            "cover_at": round(p["t_done"] + 0.9, 2), "ai_voice": False}


def soundtrack(info: dict, spec: dict):
    """A pluck per swap climbing the pentatonic scale with the progress; chord + sweep when the rainbow is done;
    a whoosh as the tiles fly back (the loop)."""
    total = info["total"]
    scale = au.pentatonic(60, 96)
    events = [(t, scale[min(len(scale) - 1, int(frac * (len(scale) - 1)))], 0.5 + 0.3 * frac)
              for t, frac in info["moves"]]
    mix = au.render_notes(events, total, spec.get("instrument", "marimba"), min_gap=1 / 24, dur=0.5)
    at = info["t_done"]
    au.place(mix, au.sweep_up(0.5), max(0.0, at - 0.4), 0.4)
    au.place(mix, au.chord([60, 64, 67, 72, 76], 1.6, "bell", 0.85), at, 0.7)
    au.place(mix, au.whoosh(0.5), max(0.0, total - BACK_S), 0.5)
    mix += au.pad(total, root=48, vol=0.05)[: len(mix)]
    return mix
