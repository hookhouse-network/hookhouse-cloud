"""The growing gear: a small gear rolls along the inside of a toothed ring and crushes every ball it pins against the wall.
Each crushed ball makes it bigger, until its teeth lock into the ring. The picture of the video sits on the gear and grows
with it. The last frame equals the first, so the Short loops. About 36 s."""
from __future__ import annotations

import functools
import math

import cv2
import numpy as np
from numba import njit

from . import audio as au
from .canvas import W, bgr, blit, ease_out, fit_size, pop_scale, radial_bg, text_sprite
from .multiply import PALETTES, PICTURES

CX, CY = 540, 880
RING = 462.0
RIM = 524
START = 84.0
GROW_S, HOLD_S, BACK_S = 34.0, 1.8, 0.45
SPIN = 2.3
SUB = 4
CAP = 2400
TEETH = (40, 44, 48, 52)
METALS = ["#D9DEE8", "#F2C14E", "#E8927C", "#7FD1C7", "#B9A7F0"]
SHARD_S = 0.3
CATCH = 1.1
GRIND_S = 0.1
FIGURE = (0, 2, 4, 1, 3, 5)


def hook_lines(spec: dict) -> tuple[str, str]:
    return f"Every ball makes the {spec['shape']} BIGGER", "...until it locks into the ring"


@njit(cache=True)
def _step(x, y, u, v, worn, n, b, wall, theta, spin, r, d, dt, subs, grind, pull, gone):
    side = int(wall / b) + 5
    head = np.empty(side * side, np.int64)
    nxt = np.empty(n, np.int64)
    cell = np.empty((n, 2), np.int64)
    ox, oy = np.empty(n), np.empty(n)
    for _ in range(subs):
        theta += spin * dt
        gx, gy = d * math.cos(theta), d * math.sin(theta)
        head[:] = -1
        for i in range(n):
            if gone[i]:
                continue
            ox[i], oy[i] = x[i], y[i]
            v[i] += pull * dt
            x[i] += u[i] * dt
            y[i] += v[i] * dt
            for k, p in ((0, x[i]), (1, y[i])):
                cell[i, k] = min(max(int((p + wall) / (2 * b)) + 1, 1), side - 2)
            c = cell[i, 1] * side + cell[i, 0]
            nxt[i] = head[c]
            head[c] = i
        for _pass in range(3):
            for i in range(n):
                if gone[i]:
                    continue
                for qy in range(cell[i, 1] - 1, cell[i, 1] + 2):
                    for qx in range(cell[i, 0] - 1, cell[i, 0] + 2):
                        j = head[qy * side + qx]
                        while j != -1:
                            if j > i and not gone[j]:
                                dx, dy = x[j] - x[i], y[j] - y[i]
                                dd = dx * dx + dy * dy
                                if 1e-9 < dd < 4 * b * b:
                                    dist = math.sqrt(dd)
                                    push = 0.45 * (2 * b - dist) / dist
                                    x[i] -= dx * push
                                    y[i] -= dy * push
                                    x[j] += dx * push
                                    y[j] += dy * push
                            j = nxt[j]
            for i in range(n):
                if gone[i]:
                    continue
                ex, ey = x[i] - gx, y[i] - gy
                e = math.sqrt(ex * ex + ey * ey)
                hit = e < r + b
                if hit:
                    k = (r + b) / max(e, 1e-6)
                    x[i], y[i] = gx + ex * k, gy + ey * k
                    worn[i] += dt / 3
                q = math.sqrt(x[i] * x[i] + y[i] * y[i])
                if hit and (q > wall - CATCH * b or worn[i] > grind):
                    gone[i] = 1
                elif q > wall:
                    x[i] *= wall / q
                    y[i] *= wall / q
        for i in range(n):
            if gone[i]:
                continue
            u[i], v[i] = (x[i] - ox[i]) / dt, (y[i] - oy[i]) / dt
            s = math.sqrt(u[i] * u[i] + v[i] * v[i])
            if s > 1100.0:
                u[i] *= 1100.0 / s
                v[i] *= 1100.0 / s
    return theta


def plan(spec: dict, fps: int = 60) -> dict:
    rng = np.random.default_rng(spec["seed"])
    b, module = float(spec["ball"]), 2 * RING / spec["teeth"]
    wall = RING - 0.25 * module - b
    spin = SPIN if spec["seed"] % 2 else -SPIN
    theta = math.pi / 2 - spin * 0.9
    x, y, u, v, worn = (np.zeros(CAP) for _ in range(5))
    col = np.zeros(CAP, np.uint8)
    n, r, goal, crushed, frames, hits = 0, START, START, 0, [], []
    for f in range(int((GROW_S + 2) * fps)):
        t = f / fps
        half = RING - r
        pull = 1500.0 * min(1.0, t / 11) ** 2
        want = min(20 * 2 ** (t / 3.4), 0.62 * (RING ** 2 - r ** 2) / b ** 2, CAP)
        new = min(int(want) - n, 20)
        if new > 0 and half > 3 * b and t < GROW_S - 0.6:
            a, far = rng.uniform(0, 2 * math.pi, new), min(120.0, half - 2 * b) * np.sqrt(rng.random(new))
            x[n:n + new] = -r * math.cos(theta) + far * np.cos(a)
            y[n:n + new] = -r * math.sin(theta) + far * np.sin(a)
            fly = rng.uniform(0.5, 1.9, new)
            u[n:n + new] = (wall * np.cos(theta + spin * fly) - x[n:n + new]) / fly
            v[n:n + new] = (wall * np.sin(theta + spin * fly) - y[n:n + new]) / fly - pull * fly / 2
            col[n:n + new], worn[n:n + new] = rng.integers(0, 6, new), 0
            n += new
        frames.append((x[:n].astype(np.float32), y[:n].astype(np.float32), col[:n].copy(), theta, r, crushed))
        if r >= RING - 0.4 and n == 0:
            break
        gone = np.zeros(n, np.uint8)
        theta = _step(x, y, u, v, worn, n, b, wall, theta, spin, r + 0.45 * module, half, 1 / (fps * SUB), SUB, GRIND_S, pull, gone)
        dead = np.flatnonzero(gone)
        if len(dead):
            hits += [(t, float(x[i]), float(y[i]), int(col[i])) for i in dead]
            crushed += len(dead)
            p = min(1.0, t / GROW_S)
            goal = max(goal, START + (RING - START) * (0.5 * p + 0.5 * p ** 5))
            keep = np.flatnonzero(gone == 0)
            for arr in (x, y, u, v, worn, col):
                arr[:len(keep)] = arr[keep]
            n = len(keep)
        if t >= GROW_S - 0.3:
            goal = RING
        r += (goal - r) * 0.2
        if RING - r < 0.4:
            r = RING
    return {"frames": frames, "hits": hits, "t_fit": len(frames) / fps, "crushed": crushed, "module": module, "spin": spin}


def _outline(n: int, phase: float, tip: float, root: float) -> np.ndarray:
    q = 2 * math.pi / n
    a = phase + q * np.arange(n)[:, None] + q * np.array([-0.32, -0.17, 0.17, 0.32])
    r = np.array([root, tip, tip, root])
    return np.stack([np.cos(a) * r, np.sin(a) * r], -1).reshape(-1, 2)


def _fill(mask: np.ndarray, pts: np.ndarray, value: int = 255) -> None:
    cv2.fillPoly(mask, [np.round((pts + mask.shape[0] / 2) * 16).astype(np.int32)], value, cv2.LINE_AA, 4)


def _metal(color: str) -> np.ndarray:
    yy, xx = np.mgrid[0:2 * RIM, 0:2 * RIM].astype(np.float32) / (2 * RIM)
    shine = 0.62 + 0.42 * np.cos((xx + yy - 0.55) * 4.2) ** 2 - 0.16 * yy
    brushed = cv2.GaussianBlur(np.random.default_rng(1).normal(0, 0.05, (2 * RIM, 2 * RIM)).astype(np.float32), (41, 1), 0)
    return np.clip((shine + brushed)[..., None] * np.array(bgr(color), np.float32), 0, 255).astype(np.uint8)


@njit(cache=True)
def _mix(roi, color, mask):
    for y in range(mask.shape[0]):
        for x in range(mask.shape[1]):
            a = int(mask[y, x])
            if a:
                for c in range(3):
                    roi[y, x, c] = (int(roi[y, x, c]) * (255 - a) + int(color[y, x, c]) * a + 127) // 255


def _ball_art(colors: list[str], b: int) -> tuple[np.ndarray, np.ndarray]:
    s = 2 * b + 2
    big = 8 * s
    yy, xx = np.mgrid[0:big, 0:big].astype(np.float32) / 8 - s / 2
    alpha = cv2.resize(((np.hypot(xx, yy) <= b) * 255).astype(np.float32), (s, s), interpolation=cv2.INTER_AREA)
    light = np.clip(1.12 - 0.62 * (np.hypot(xx + 0.3 * b, yy + 0.35 * b) / (1.35 * b)) ** 2, 0.3, 1.15)
    spot = np.clip(1 - np.hypot(xx + 0.36 * b, yy + 0.42 * b) / (0.42 * b), 0, 1) ** 0.8
    arts = []
    for c in colors:
        art = light[..., None] * np.array(bgr(c), np.float32) * (1 - 0.75 * spot[..., None]) + 255 * 0.75 * spot[..., None]
        arts.append(cv2.resize(np.clip(art, 0, 255), (s, s), interpolation=cv2.INTER_AREA))
    return np.array(arts).astype(np.uint8), alpha.astype(np.uint8)


@njit(cache=True)
def _stamp(frame, x, y, col, art, alpha):
    s = art.shape[1]
    h, w = frame.shape[:2]
    for i in range(len(x)):
        x0, y0 = int(math.floor(x[i] - s / 2 + 0.5)), int(math.floor(y[i] - s / 2 + 0.5))
        for sy in range(max(0, -y0), min(s, h - y0)):
            for sx in range(max(0, -x0), min(s, w - x0)):
                a = int(alpha[sy, sx])
                if a:
                    for c in range(3):
                        frame[y0 + sy, x0 + sx, c] = (int(frame[y0 + sy, x0 + sx, c]) * (255 - a)
                                                      + int(art[col[i], sy, sx, c]) * a) // 255


@functools.lru_cache(maxsize=2)
def _emoji(shape: str) -> np.ndarray:
    from ..media.stickers import emoji_png
    path = emoji_png(PICTURES[shape])
    if path is None:
        raise RuntimeError(f"the picture of the {shape} could not be loaded")
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    ys, xs = np.where(img[..., 3] > 127)
    img = img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    k = 640 / max(img.shape[:2])
    return cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)


def render(spec: dict, writer, fps: int, log=print) -> dict:
    done = plan(spec, fps)
    frames, hits, t_fit, module = done["frames"], done["hits"], done["t_fit"], done["module"]
    log(f"Gear: {spec['shape']}, {done['crushed']} balls crushed, it locks at {t_fit:.1f}s")
    colors, center, edge, _hue = PALETTES[int(spec["palette"]) % len(PALETTES)]
    metal, emoji = _metal(METALS[int(spec["palette"]) % len(METALS)]), _emoji(spec["shape"])
    dark, hub, black = (metal * 0.5).astype(np.uint8), np.full_like(metal, bgr(edge)), np.zeros_like(metal)
    bolt = tuple(int(q * 0.45) for q in bgr(METALS[int(spec["palette"]) % len(METALS)]))
    art, alpha = _ball_art(colors, int(spec["ball"]))
    box = (slice(CY - RIM, CY + RIM), slice(CX - RIM, CX + RIM))
    ring = np.zeros((2 * RIM, 2 * RIM), np.uint8)
    cv2.circle(ring, (RIM, RIM), RIM - 2, 255, -1, cv2.LINE_AA)
    hole = np.zeros_like(ring)
    _fill(hole, _outline(spec["teeth"], 0.0, RING - 0.9 * module, RING + 1.1 * module))
    ring = cv2.subtract(ring, hole)
    bg = radial_bg(center, edge)
    bg[box][hole > 0] = (bg[box][hole > 0] * 0.35).astype(np.uint8)
    line1, line2 = hook_lines(spec)
    head1 = text_sprite(line1, "Poppins Black", fit_size(line1, "Poppins Black", 990, 84, 40, 9), fill="#FFE600", stroke=9)
    head2 = text_sprite(line2, "Poppins Black", fit_size(line2, "Poppins Black", 990, 58, 30, 7), stroke=7)
    fits = text_sprite("IT FITS!", "Poppins Black", 170, fill="#3BFF8A", stroke=14)
    labels = [text_sprite(s, "Poppins ExtraBold", 36, fill="#D8DAE6", stroke=5) for s in ("GEAR SIZE", "CRUSHED")]
    rng = np.random.default_rng(spec["seed"] + 1)
    kicks = rng.normal(0, 1, (len(hits), 3, 2)) * 240
    first_hit = np.searchsorted([h[0] for h in hits], [f / fps for f in range(len(frames) + 1)])

    def gear(roi, r, theta):
        n = max(6, round(2 * r / module))
        d = RING - r
        at = np.array([d * math.cos(theta), d * math.sin(theta)])
        phase = theta * (1 - spec["teeth"] / n) - math.pi / n
        root = r - 1.1 * module
        body = np.zeros((2 * RIM, 2 * RIM), np.uint8)
        _fill(body, _outline(n, phase, r + 0.9 * module, root) + at)
        x0, y0 = np.maximum(np.floor(at + RIM - r - module), 0).astype(int)
        x1, y1 = np.minimum(np.ceil(at + RIM + r + module), 2 * RIM).astype(int)
        cut = (slice(y0, y1), slice(x0, x1))
        _mix(roi[cut], black[cut], cv2.blur(body[cut], (25, 25)) // 2)
        _mix(roi[cut], metal[cut], body[cut])
        c = tuple(np.round((at + RIM) * 16).astype(int).tolist())
        turn = theta * (1 - RING / r)
        for size, tone in ((0.93, dark), (0.89, metal), (0.76, dark), (0.73, hub)):
            body[:] = 0
            cv2.circle(body, c, round(root * size * 16), 255, -1, cv2.LINE_AA, 4)
            _mix(roi[cut], tone[cut], body[cut])
        for k in range(8):
            a = turn + k * math.pi / 4
            p = (at + RIM + 0.825 * root * np.array([math.cos(a), math.sin(a)])) * 16
            cv2.circle(roi, tuple(np.round(p).astype(int).tolist()), round(max(2.0, 0.032 * root) * 16), bolt, -1, cv2.LINE_AA, 4)
        k = 1.12 * root / 640
        face = cv2.resize(emoji, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        fx, fy = (np.round(at + RIM - np.array(face.shape[1::-1]) / 2)).astype(int)
        _mix(roi[fy:fy + face.shape[0], fx:fx + face.shape[1]], face[..., :3], face[..., 3])

    def scene(f, r=None, theta=None, balls=True):
        x, y, col, th, size, crushed = frames[f]
        r, theta = r if r is not None else size, theta if theta is not None else th
        frame = bg.copy()
        roi = frame[box]
        if balls and len(x):
            _stamp(roi, x + RIM, y + RIM, col, art, alpha)
        for k in range(first_hit[max(0, f - int(SHARD_S * fps))], first_hit[f]) if balls else ():
            t0, hx, hy, c = hits[k]
            age = f / fps - t0
            for kx, ky in kicks[k][: 3 if first_hit[f] < 900 else 1]:
                px, py = hx * 0.97 + kx * age, hy * 0.97 + ky * age + 900 * age * age
                cv2.circle(roi, (int(px + RIM), int(py + RIM)), max(1, round(5 * (1 - age / SHARD_S))), bgr(colors[c]), -1, cv2.LINE_AA)
        _mix(roi, metal, ring)
        gear(roi, r, theta)
        return frame, round(100 * (r - START) / (RING - START)) if r < RING else 100, crushed

    def words(frame, size, crushed):
        blit(frame, head1, W / 2, 172)
        blit(frame, head2, W / 2, 268)
        hue = "#3BFF8A" if size >= 100 else "#FFE600" if size >= 45 else "#FFFFFF"
        for lab, value, at in zip(labels, (f"{size}%", f"{crushed:,}"), (285, 700)):
            blit(frame, lab, at, 1440)
            blit(frame, text_sprite(value, "Poppins Black", 88, fill=hue, stroke=9), at, 1508)

    first = None
    last = len(frames) - 1
    total = t_fit + HOLD_S + BACK_S
    for f in range(int(round(total * fps))):
        t = f / fps
        if f <= last:
            frame, size, crushed = scene(f)
        elif t < t_fit + HOLD_S:
            frame, size, crushed = scene(last, r=RING, balls=False)
            since = t - t_fit
            if since < 0.5:
                cv2.circle(frame, (CX, CY), int(RIM + 900 * since), (255, 255, 255), max(1, int(26 * (1 - since / 0.5))), cv2.LINE_AA)
            if since < 0.28:
                frame = cv2.addWeighted(frame, 1.0, np.full_like(frame, 255), 0.45 * (1 - since / 0.28), 0)
            blit(frame, fits, W / 2, 1240, scale=pop_scale(since - 0.12, 0.3, 1.15))
        else:
            p = ease_out((t - t_fit - HOLD_S) / BACK_S)
            frame, size, crushed = scene(0, r=RING + (START - RING) * p, theta=frames[0][3], balls=False)
        words(frame, size, crushed)
        if first is None:
            first = frame.copy()
        writer.write(first if t >= total - 1.5 / fps else frame)
    return {"total": total, "hits": [h[0] for h in hits], "t_fit": t_fit, "crushed": done["crushed"],
            "teeth": spec["teeth"], "cover_at": 0.82 * t_fit}


def soundtrack(info: dict, spec: dict) -> np.ndarray:
    total, t_fit = info["total"], info["t_fit"]
    scale = au.pentatonic(60, 93)
    notes, crunches, last = [], [], -1.0
    for t in info["hits"]:
        p = t / t_fit
        if t - last >= 0.13 - 0.07 * p:
            k = len(notes)
            notes.append((t, scale[int((len(scale) - 6) * p) + FIGURE[k % len(FIGURE)]], 0.4 + 0.5 * p))
            crunches.append((t, 0.55 + 0.5 * p, k % 7))
            last = t
    mix = au.render_notes(notes, total, spec["instrument"], min_gap=0.0, dur=0.45)
    for t, pitch, seed in crunches:
        au.place(mix, au.clack(pitch, seed=seed), t, 0.45)
    au.place(mix, au.thud(), 0.0, 0.7)
    au.place(mix, au.sweep_up(1.1), t_fit - 1.1, 0.45)
    au.place(mix, au.thud(), t_fit, 1.0)
    au.place(mix, au.clack(0.5), t_fit, 0.8)
    au.place(mix, au.chord([60, 64, 67, 72, 76], 2.2, "bell", 0.9), t_fit + 0.05, 0.7)
    au.place(mix, au.whoosh(0.5), total - BACK_S, 0.45)
    mix += au.pad(total, root=48, vol=0.05)[: len(mix)]
    return mix
