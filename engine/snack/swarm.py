"""One ball against 9,999: a crowd of grey balls rests in a ring. One bright ball wakes every ball it touches, those wake their
neighbours, the crowd swirls in colour and flows into the picture of the video, from the bottom up. Then the one ball turns
everything grey again, so the last frame equals the first and the Short loops. About 20 s."""
from __future__ import annotations

import math

import cv2
import numpy as np
from numba import njit

from . import audio as au
from .canvas import W, bgr, blit, fit_size, pop_scale, radial_bg, text_sprite
from .gear import _emoji
from .multiply import PALETTES

N = 9999
CX, CY, ARENA = 540, 880, 500
RIM = 524
HERO, TOP = 24.0, -452.0
START_S, SPREAD_S, MIX_S, FORM_S, HOLD_S, BACK_S = 0.25, 9.0, 0.5, 3.4, 2.0, 2.0
BIG = 900
FIGURE = (0, 2, 4, 1, 3, 5)


def hook_lines(spec: dict) -> tuple[str, str]:
    return "ONE BALL vs 9,999", "What picture will they make?"


def _smooth(p):
    p = np.clip(p, 0.0, 1.0)
    return p * p * (3 - 2 * p)


def _hex(pitch: float, half: float) -> np.ndarray:
    rows = np.arange(-math.ceil(half / (pitch * 0.866)), math.ceil(half / (pitch * 0.866)) + 1)
    cols = np.arange(-math.ceil(half / pitch) - 1, math.ceil(half / pitch) + 1)
    yy, xx = np.meshgrid(rows, cols, indexing="ij")
    return np.stack([(xx + 0.5 * (yy % 2)) * pitch, yy * pitch * 0.866], -1).reshape(-1, 2)


def _fill(depth, half: float) -> tuple[np.ndarray, float]:
    """N places on a honeycomb where `depth` (the distance from the edge) is above 0, as far apart as possible, and their
    distance."""
    lo, hi = 3.0, 60.0
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if (depth(_hex(mid, half)) > 0).sum() >= N else (lo, mid)
    pts = _hex(lo, half)
    return pts[np.sort(np.argsort(-depth(pts), kind="stable")[:N])], lo


def crowd() -> tuple[np.ndarray, float]:
    return _fill(lambda p: np.minimum(ARENA - 10 - np.hypot(p[:, 0], p[:, 1]), np.hypot(p[:, 0], p[:, 1] - TOP) - HERO - 6), ARENA)


def picture(shape: str) -> tuple[np.ndarray, float, np.ndarray]:
    """Where the balls go to form the picture, their distance, and the colour of each place."""
    art = _emoji(shape)
    solid = art[..., 3] > 127
    ys, xs = np.where(solid)
    k = min(BIG / max(art.shape[:2]), (ARENA - 8) / np.hypot(xs - art.shape[1] / 2, ys - art.shape[0] / 2).max())
    soft = cv2.blur(art[..., :3].astype(np.float32) * solid[..., None], (5, 5)) / np.maximum(cv2.blur(solid.astype(np.float32), (5, 5)), 0.05)[..., None]

    edge = np.pad(cv2.distanceTransform(np.pad(solid, 1).astype(np.uint8), cv2.DIST_L2, 5), 400)

    def at(p):
        return np.round(p / k + np.array(art.shape[1::-1]) / 2).astype(int)

    def depth(p):
        q = np.clip(at(p) + 401, 0, np.array(edge.shape[::-1]) - 1)
        return edge[q[:, 1], q[:, 0]]
    pts, pitch = _fill(depth, BIG / 2)
    q = at(pts)
    col = soft[q[:, 1], q[:, 0]]
    return pts, pitch, np.maximum(np.clip(col, 0, 255), 62).astype(np.uint8)


def _match(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """For every point of a its place in b; neighbours stay neighbours."""
    def order(p):
        cols = np.array_split(np.argsort(p[:, 0], kind="stable"), int(math.sqrt(len(p))))
        return np.concatenate([c[np.argsort(p[c, 1], kind="stable")] for c in cols])
    out = np.empty(len(a), np.int64)
    out[order(a)] = order(b)
    return out


@njit(cache=True)
def _swirl(x, y, woke, f, hx, hy, r, reach, turn, dt, want, seed):
    np.random.seed(seed)
    n, t = len(x), f * dt
    for i in range(n):
        if woke[i] >= 0:
            d = math.sqrt(x[i] * x[i] + y[i] * y[i]) + 1e-6
            s = min(1.0, (f - woke[i]) / 24) * dt
            v = 190.0 * min(1.0, d / 130) * turn
            x[i] += s * (-y[i] / d * v + 70 * math.sin(0.013 * y[i] + 1.7 * t))
            y[i] += s * (x[i] / d * v + 70 * math.sin(0.011 * x[i] - 1.3 * t))
    side = int(2 * ARENA / reach) + 3
    head = np.full(side * side, -1)
    nxt, cell = np.empty(n, np.int64), np.empty((n, 2), np.int64)
    for i in range(n):
        cell[i, 0] = min(max(int((x[i] + ARENA) / reach) + 1, 1), side - 2)
        cell[i, 1] = min(max(int((y[i] + ARENA) / reach) + 1, 1), side - 2)
        c = cell[i, 1] * side + cell[i, 0]
        nxt[i] = head[c]
        head[c] = i
    near = np.zeros(n, np.uint8)
    for turn_ in range(3):
        for i in range(n):
            for qy in range(cell[i, 1] - 1, cell[i, 1] + 2):
                for qx in range(cell[i, 0] - 1, cell[i, 0] + 2):
                    j = head[qy * side + qx]
                    while j != -1:
                        if j > i:
                            dx, dy = x[j] - x[i], y[j] - y[i]
                            dd = dx * dx + dy * dy
                            if dd < reach * reach:
                                if turn_ == 0 and (woke[i] >= 0) != (woke[j] >= 0):
                                    near[i if woke[i] < 0 else j] = 1
                                if 1e-9 < dd < 4 * r * r:
                                    dist = math.sqrt(dd)
                                    push = 0.48 * (2 * r - dist) / dist
                                    x[i] -= dx * push
                                    y[i] -= dy * push
                                    x[j] += dx * push
                                    y[j] += dy * push
                        j = nxt[j]
        for i in range(n):
            dx, dy = x[i] - hx, y[i] - hy
            d = math.sqrt(dx * dx + dy * dy) + 1e-6
            if d < HERO + r:
                x[i], y[i] = hx + dx / d * (HERO + r), hy + dy / d * (HERO + r)
            if turn_ == 0 and woke[i] < 0 and d < HERO + reach:
                near[i] = 1
            d = math.sqrt(x[i] * x[i] + y[i] * y[i])
            if d > ARENA - r - 4:
                x[i] *= (ARENA - r - 4) / d
                y[i] *= (ARENA - r - 4) / d
    ask = np.flatnonzero(near)
    np.random.shuffle(ask)
    for i in ask[: max(0, want)]:
        woke[i] = f


def _hero(t: float, turn: float, done: float) -> tuple[float, float]:
    """The bright ball: down from the top on a spiral to the middle, and back up while the picture forms."""
    if t < done:
        p = min(1.0, max(0.0, t - 0.1) / SPREAD_S)
        a, d = -math.pi / 2 + turn * 2 * math.pi * 2.2 * p, -TOP * (1 - 0.94 * p ** 1.2)
        return d * math.cos(a), d * math.sin(a)
    x, y = _hero(done - 1e-6, turn, done)
    p = float(_smooth((t - done) / 1.6))
    return x * (1 - p), y * (1 - p) + TOP * p


def plan(spec: dict, fps: int) -> dict:
    turn = 1.0 if spec["seed"] % 2 else -1.0
    rest, gap = crowd()
    goal, pitch, col = picture(spec["shape"])
    x, y = rest[:, 0].copy(), rest[:, 1].copy()
    woke, r = np.full(N, -1, np.int64), min(0.49 * pitch, 0.46 * gap)
    path, count = [], []
    while len(path) < 25 * fps and (woke < 0).any():
        f = len(path)
        path.append((x.astype(np.float32), y.astype(np.float32)))
        have = int((woke >= 0).sum())
        count.append(have)
        want = N * max(0.0, (f / fps - START_S) / SPREAD_S) ** 1.9
        reach = 1.25 * gap * (1 + 2 * float(_smooth(f / fps - START_S - SPREAD_S)))
        _swirl(x, y, woke, f, *_hero(f / fps, turn, 1e9), r, reach, turn, 1 / fps, int(want) + 1 - have, spec["seed"] + f)
    t_all = len(path) / fps
    for f in range(len(path), len(path) + int(MIX_S * fps)):
        path.append((x.astype(np.float32), y.astype(np.float32)))
        count.append(N)
        _swirl(x, y, woke, f, *_hero(f / fps, turn, t_all), r, 1.25 * gap, turn, 1 / fps, 0, spec["seed"] + f)
    return {"path": path, "count": count, "woke": woke, "t_all": t_all, "turn": turn, "rest": rest, "goal": goal, "col": col,
            "r": r, "last": np.stack([x, y], 1)}


def _round(r: float) -> tuple[np.ndarray, np.ndarray]:
    """Small shaded balls, ready for 4 x 4 positions between the pixels: how much they cover and how bright."""
    s = 2 * math.ceil(r) + 3
    fine = (np.arange(s * 8) + 0.5) / 8
    cover, light = np.empty((4, 4, s, s), np.uint8), np.empty((4, 4, s, s), np.int64)
    for ky in range(4):
        for kx in range(4):
            dx, dy = fine[None, :] - s / 2 - (kx + 0.5) / 4 + 0.5, fine[:, None] - s / 2 - (ky + 0.5) / 4 + 0.5
            area = (np.hypot(dx, dy) <= r).astype(np.float32)
            cover[ky, kx] = np.round(cv2.resize(area, (s, s), interpolation=cv2.INTER_AREA) * 255)
            shade = np.clip(1.04 - 0.3 * (dx + dy) / (1.4 * r), 0.7, 1.32).astype(np.float32)
            light[ky, kx] = np.round(cv2.resize(shade, (s, s), interpolation=cv2.INTER_AREA) * 128)
    return cover, light


@njit(cache=True)
def _dots(frame, x, y, col, cover, light):
    s = cover.shape[2]
    h, w = frame.shape[:2]
    for i in range(len(x)):
        fx, fy = x[i] - s / 2 + 0.5, y[i] - s / 2 + 0.5
        x0, y0 = int(math.floor(fx)), int(math.floor(fy))
        kx, ky = int((fx - x0) * 4), int((fy - y0) * 4)
        for sy in range(max(0, -y0), min(s, h - y0)):
            for sx in range(max(0, -x0), min(s, w - x0)):
                a = int(cover[ky, kx, sy, sx])
                if a:
                    g = light[ky, kx, sy, sx]
                    for c in range(3):
                        v = min(255, (int(col[i, c]) * g) >> 7)
                        frame[y0 + sy, x0 + sx, c] = (int(frame[y0 + sy, x0 + sx, c]) * (255 - a) + v * a) // 255


def _glow_ball(color: tuple[int, int, int]) -> np.ndarray:
    s = 200
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32) - (s - 1) / 2
    d = np.hypot(xx, yy)
    ball = np.clip(HERO + 0.5 - d, 0, 1)
    halo = 0.62 * np.clip(1 - (d - HERO) / (s / 2 - HERO), 0, 1) ** 2.4
    light = np.clip(1.15 - 0.55 * (np.hypot(xx + 7, yy + 8) / (1.3 * HERO)) ** 2, 0.45, 1.2)[..., None]
    spot = np.clip(1 - np.hypot(xx + 8, yy + 9) / 9, 0, 1)[..., None]
    rgb = np.array(color, np.float32) * np.where(ball[..., None] > 0, light, 1.0) * (1 - 0.8 * spot) + 255 * 0.8 * spot
    return np.dstack([np.clip(rgb, 0, 255), 255 * np.maximum(ball, halo)]).astype(np.uint8)


def render(spec: dict, writer, fps: int, log=print) -> dict:
    d = plan(spec, fps)
    path, count, woke, t_all, turn, rest, goal, last = (d[k] for k in ("path", "count", "woke", "t_all", "turn", "rest", "goal", "last"))
    t_form = len(path) / fps
    t_done, t_back = t_form + FORM_S, t_form + FORM_S + HOLD_S
    total = t_back + BACK_S
    log(f"One against 9,999: {spec['shape']}, all awake at {t_all:.1f}s, the picture at {t_done:.1f}s")
    colors, center, edge, _hue = PALETTES[int(spec["palette"]) % len(PALETTES)]
    sway = 1.1 * turn
    c, s = math.cos(sway), math.sin(sway)
    to = _match(last @ np.array([[c, s], [-s, c]]), goal)
    goal, col = goal[to], d["col"][to]
    home = rest[_match(goal, rest)]
    late = (BIG / 2 - goal[:, 1]) / BIG
    far = np.hypot(goal[:, 0], goal[:, 1] - TOP) / 1300
    rng = np.random.default_rng(spec["seed"])
    grey = np.clip(np.array(bgr("#6E748C")) * rng.uniform(0.82, 1.18, (N, 1)), 0, 255)
    cover, light = _round(d["r"])
    bg = radial_bg(center, edge)
    cv2.circle(bg, (CX, CY), RIM - 6, tuple(int(v * 0.45) for v in bgr(edge)), -1, cv2.LINE_AA)
    ring = np.zeros_like(bg)
    cv2.circle(ring, (CX, CY), RIM - 6, bgr(colors[0]), 8, cv2.LINE_AA)
    bg = np.maximum(bg, cv2.add(cv2.GaussianBlur(ring, (0, 0), 14), ring))
    line1, line2 = hook_lines(spec)
    head1 = text_sprite(line1, "Poppins Black", fit_size(line1, "Poppins Black", 960, 104, 50, 10), fill="#FFE600", stroke=10)
    head2 = text_sprite(line2, "Poppins Black", fit_size(line2, "Poppins Black", 960, 60, 30, 7), stroke=7)
    label = text_sprite("BALLS AWAKE", "Poppins ExtraBold", 36, fill="#D8DAE6", stroke=5)
    name = f"{spec['shape'].capitalize()}!"
    answer = text_sprite(name, "Poppins Black", fit_size(name, "Poppins Black", 900, 150, 60, 13), fill="#3BFF8A", stroke=13)
    bright, dull = _glow_ball(bgr("#FFE600")), _glow_ball(bgr("#B9BECF"))

    def scene(f):
        t = f / fps
        if f < len(path):
            x, y = path[f]
            age = np.where((woke >= 0) & (woke < f), f - woke, -1)[:, None]
            flash = np.clip(1 - age / (0.3 * fps), 0, 1)
            shown, awake = np.where(age >= 0, col * (1 - flash) + 255 * flash, grey), count[f] + 1
        elif t < t_back:
            p = (t - t_form) / FORM_S
            a = sway * float(_smooth(p))
            own = _smooth((p - 0.5 * late) / 0.5)[:, None]
            ca, sa = math.cos(a), math.sin(a)
            pos = last @ np.array([[ca, sa], [-sa, ca]]) * (1 - own) + goal * own
            x, y, shown, awake = pos[:, 0], pos[:, 1], col, N + 1
        else:
            since = t - t_back
            own = _smooth((since - far) / 1.0)[:, None]
            pos = goal * (1 - own) + home * own
            cold = np.clip((since - far) / 0.12, 0, 1)[:, None]
            x, y, shown = pos[:, 0], pos[:, 1], col * (1 - cold) + grey * cold
            awake = 1 + int((since < far).sum())
        frame = bg.copy()
        _dots(frame, x + CX, y + CY, shown.astype(np.uint8), cover, light)
        hx, hy = _hero(t, turn, t_form)
        blit(frame, bright if t < t_form or t > total - 0.35 else dull, CX + hx, CY + hy)
        if 0 <= t - t_back < 0.75:
            cv2.circle(frame, (CX, int(CY + TOP)), int(1300 * (t - t_back)), bgr("#D8DAE6"), 5, cv2.LINE_AA)
        blit(frame, head1, W / 2, 172)
        blit(frame, head2, W / 2, 278)
        if t_done - 0.35 < t < t_back:
            blit(frame, answer, W / 2, 1490, scale=pop_scale(t - t_done + 0.35, 0.3, 1.15))
        else:
            blit(frame, label, W / 2, 1440)
            blit(frame, text_sprite(f"{awake:,}", "Poppins Black", 100, fill="#3BFF8A" if awake > N else "#FFFFFF", stroke=9), W / 2, 1516)
        return frame

    first = None
    n = int(round(total * fps))
    for f in range(n):
        frame = scene(f) if f < n - 1 else first
        if first is None:
            first = frame.copy()
        writer.write(frame)
    return {"total": total, "t_all": t_all, "t_form": t_form, "t_done": t_done, "t_back": t_back, "count": count[:: max(1, fps // 60)],
            "cover_at": 0.7 * t_all}


def soundtrack(info: dict, spec: dict) -> np.ndarray:
    total, step = info["total"], info["t_all"] / max(1, len(info["count"]))
    scale = au.pentatonic(60, 93)
    notes, last = [], -1.0
    for k, have in enumerate(info["count"]):
        t = k * info["t_form"] / len(info["count"])
        p = min(1.0, t / info["t_all"])
        if have and t < info["t_all"] and t - last >= 0.15 - 0.09 * p:
            notes.append((t, scale[int((len(scale) - 6) * p) + FIGURE[len(notes) % len(FIGURE)]], 0.45 + 0.45 * p))
            last = t
    clacks = [(t, 1.0 + vel) for t, _, vel in notes]
    for start, end, up in ((info["t_form"], info["t_done"] - 0.2, True), (info["t_back"], info["t_back"] + 1.4, False)):
        for t in np.arange(start, end, 0.075):
            p = (t - start) / (end - start)
            notes.append((float(t), scale[int((len(scale) - 1) * (p if up else 1 - p))], 0.75))
    mix = au.render_notes(notes, total, spec["instrument"], min_gap=0.0, dur=0.5)
    for k, (t, pitch) in enumerate(clacks):
        au.place(mix, au.clack(pitch, seed=k % 7), t, 0.2)
    au.place(mix, au.thud(), 0.0, 0.7)
    au.place(mix, au.whoosh(1.2), info["t_form"], 0.6)
    au.place(mix, au.sweep_up(1.2), info["t_done"] - 1.3, 0.4)
    au.place(mix, au.thud(), info["t_done"] - 0.1, 0.8)
    au.place(mix, au.chord([60, 64, 67, 72, 76], 2.2, "bell", 0.9), info["t_done"] - 0.1, 0.7)
    au.place(mix, au.whoosh(1.0, seed=5), info["t_back"], 0.7)
    mix += au.pad(total, root=48, vol=0.05)[: len(mix)]
    return mix
