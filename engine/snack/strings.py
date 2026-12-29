"""The string cutter: every bounce cuts two to five times as many strings as the one before, and the ball grows. Behind the
strings stands the picture of the video, a dark shape until the last cut turns its light on. The cut strings are simulated ropes that whip back and
hang on their wall. At the end they fly back to their places, so the last frame equals the first. About 18 s."""
from __future__ import annotations

import math

import cv2
import numpy as np
from numba import njit

from . import audio as au
from .canvas import H, W, bgr, blit, ease_out, fit_size, pop_scale, radial_bg, text_sprite
from .gear import _emoji, _mix
from .multiply import PALETTES

LEFT, RIGHT, TOP, STACK, LAST = 80, 1000, 330, 600, 1450
PEAK = 490
BOUNCES = {2: 12, 3: 9, 4: 8, 5: 7}
PITCH = 3
NODES = 16
SUB = 3
PULL = 2600.0
LEAN = 0.09
SMALL, BIG = 24.0, 116.0
DIP_S, RIP_S, SHOW_S, BACK_S = 0.11, 0.8, 1.8, 0.9
PICTURE = 620


def hook_lines(spec: dict) -> tuple[str, str]:
    return f"Every bounce cuts {spec['times']}X MORE strings", "What is behind them?"


def cuts(spec: dict) -> list[int]:
    return [spec["times"] ** k for k in range(BOUNCES[spec["times"]])]


def plan(spec: dict, fps: int = 60) -> dict:
    """The ball's way: (x, y, radius) of every frame, the row it has cut down to, and the moment and length of each cut. The
    last layer reaches down to the edge of the screen; there the ball falls out."""
    rng = np.random.default_rng(spec["seed"])
    n = BOUNCES[spec["times"]]
    grow = 1.12 + 1.4 / n
    heights = grow ** np.arange(n)
    rows = STACK + np.concatenate([[0.0], np.cumsum(heights / heights.sum() * (LAST - STACK))])
    rows[-1] = H
    size = SMALL * (BIG / SMALL) ** (np.arange(n) / (n - 1))
    way = np.linspace(0.44, 1.25 - 0.033 * n, n)
    side = 1 if spec["seed"] % 2 else -1
    land = W / 2 + side * (-1.0) ** np.arange(n) * rng.uniform(50, 230, n)
    land[-1] = W / 2 + side * (-1.0) ** (n - 1) * 60
    keys = [(0.0, land[0], PEAK, "fall")]
    hits, t = [], 0.0
    for k in range(n):
        t += way[k]
        speed = 2 * (rows[k] - size[k] - PEAK) / way[k]
        took = RIP_S if k == n - 1 else (rows[k + 1] - rows[k]) / (0.75 * speed)
        hits.append((t, took))
        keys.append((t, land[k], rows[k] - size[k], "cut"))
        t += took
        if k == n - 1:
            break
        drift = float(np.clip((land[k + 1] - land[k]) * 0.12, -30, 30))
        keys.append((t, land[k] + drift, rows[k + 1] - size[k], "dip"))
        t += DIP_S
        keys.append((t, land[k] + drift, rows[k + 1] - size[k], "rise"))
        up = 0.92 * way[k + 1]
        mid = (land[k] + drift) + (land[k + 1] - land[k] - drift) * up / (up + way[k + 1])
        t += up
        keys.append((t, mid, PEAK, "fall"))
    keys.append((t, land[-1], H - size[-1], "out"))
    total = t + SHOW_S + BACK_S
    ball = np.zeros((int(round(total * fps)), 3))
    cut = np.full(len(ball), float(STACK))
    starts = np.array([key[0] for key in keys])
    for f in range(len(ball)):
        now = f / fps
        i = int(np.searchsorted(starts, now, side="right")) - 1
        t0, x0, y0, kind = keys[i]
        t1, x1, y1, _ = keys[min(i + 1, len(keys) - 1)]
        p = (now - t0) / (t1 - t0) if kind != "out" else 0.0
        x = x0 + (x1 - x0) * p
        y = {"fall": y0 + (y1 - y0) * p * p, "rise": y0 + (y1 - y0) * (1 - (1 - p) ** 2), "dip": y0,
             "cut": y0 + (y1 - y0) * ((4 * p - p * p) / 3 if i + 2 < len(keys) else 0.6 * p + 0.4 * p * p),
             "out": y0 + 1200 * (now - t0)}[kind]
        k = min(n - 1, sum(1 for h, took in hits if now >= h + took + DIP_S))
        since = now - (hits[k - 1][0] + hits[k - 1][1] + DIP_S) if k else 1.0
        r = size[k] if k == 0 or since > 0.25 else size[k - 1] + (size[k] - size[k - 1]) * ease_out(since / 0.25)
        done = sum(1 for h, took in hits if now >= h + took)
        cut[f] = rows[done]
        if kind == "cut":
            cut[f] = max(rows[done], min(rows[done + 1], y + r))
        ball[f] = x, y, r
    back = max(0, int(round((total - BACK_S * 0.55) * fps)))
    for f in range(back, len(ball)):
        p = (f - back + 1) / (len(ball) - back)
        ball[f] = land[0], -60 + (PEAK + 60) * (1 - (1 - p) ** 2), SMALL
    return {"ball": ball, "cut": cut, "rows": rows, "hits": hits, "t_done": hits[-1][0] + hits[-1][1], "total": total}


def threads(spec: dict, rows: np.ndarray) -> list[tuple[float, int, float]]:
    """(row, layer, thickness) of every string that is drawn: the real number while they can be told apart, then one every
    3 px."""
    out = []
    for k, many in enumerate(cuts(spec)):
        height = rows[k + 1] - rows[k]
        shown = min(many, int(height / PITCH))
        out += [(rows[k] + (i + 0.5) * height / shown, k, min(7.0, max(2.5, 0.3 * height / shown))) for i in range(shown)]
    return out


def _cloth(lines: list[tuple[float, int, float]], tones: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The uncut strings as a picture of the whole stack, with its mask."""
    h, w, fine = H - STACK, RIGHT - LEFT, 8
    color, mask = np.zeros((h * fine, 3), np.float32), np.zeros(h * fine, np.float32)
    step = np.diff([line[0] for line in lines], append=H)
    for (y, _, thick), tone, gap in zip(lines, tones, step):
        if gap < 2 * PITCH:
            a = int(round((y - STACK - gap / 2) * fine))
            color[max(0, a):a + int(gap * fine) + 1], mask[max(0, a):a + int(gap * fine) + 1] = 0.42 * tone, 1
        a = int(round((y - STACK - thick / 2) * fine))
        color[max(0, a):a + int(thick * fine)], mask[max(0, a):a + int(thick * fine)] = tone, 1
    color, mask = color.reshape(h, fine, 3).mean(1), mask.reshape(h, fine).mean(1)
    shade = 0.78 + 0.22 * np.sin(np.linspace(0, math.pi, w))
    cloth = color[:, None, :] * shade[None, :, None]
    return np.clip(cloth, 0, 255).astype(np.uint8), np.repeat((mask * 255).astype(np.uint8)[:, None], w, 1)


@njit(cache=True)
def _drape(frame, cloth, mask, left, stack, top, dip, xb):
    """The uncut strings from the row `top` down; the landing ball presses them into a V and they swing."""
    h, w = mask.shape
    start = max(0, int(top - stack) - 34)
    for x in range(w):
        near = 1 - abs(x - xb) / (xb if x < xb else w - xb)
        bend = dip * max(0.0, near)
        for y in range(start, h):
            u = y - (top - stack)
            s = u
            if abs(bend) > 0.3:
                for _ in range(5):
                    s = u - bend * math.exp(-max(s, 0.0) / 72.0)
            if s < 0:
                continue
            row = s + top - stack
            i = int(row)
            if i >= h:
                continue
            p, j = row - i, min(i + 1, h - 1)
            a = mask[i, x] * (1 - p) + mask[j, x] * p
            if a < 1:
                continue
            for c in range(3):
                over = cloth[i, x, c] * (1 - p) + cloth[j, x, c] * p
                frame[stack + y, left + x, c] = int(min(255.0, over + frame[stack + y, left + x, c] * (1 - a / 255)))


@njit(cache=True)
def _swing(p, q, seg, right, n, bx, by, br, left_wall, right_wall, dt, subs, pull):
    m = p.shape[1]
    for _ in range(subs):
        for i in range(n):
            ax, ay = p[i, 0, 0], p[i, 0, 1]
            for j in range(1, m):
                x, y = p[i, j, 0], p[i, j, 1]
                p[i, j, 0] += (x - q[i, j, 0]) * 0.9915
                p[i, j, 1] += (y - q[i, j, 1]) * 0.9915 + pull * dt * dt
                q[i, j, 0], q[i, j, 1] = x, y
            for _pass in range(7):
                for j in range(1, m):
                    dx, dy = p[i, j, 0] - p[i, j - 1, 0], p[i, j, 1] - p[i, j - 1, 1]
                    d = math.sqrt(dx * dx + dy * dy) + 1e-9
                    k = (d - seg[i]) / d
                    if j == 1:
                        p[i, j, 0] -= dx * k
                        p[i, j, 1] -= dy * k
                    else:
                        p[i, j - 1, 0] += 0.5 * dx * k
                        p[i, j - 1, 1] += 0.5 * dy * k
                        p[i, j, 0] -= 0.5 * dx * k
                        p[i, j, 1] -= 0.5 * dy * k
            for j in range(1, m - 1):
                for c in range(2):
                    p[i, j, c] += 0.16 * ((p[i, j - 1, c] + p[i, j + 1, c]) / 2 - p[i, j, c])
            for j in range(1, m):
                ex, ey = p[i, j, 0] - bx, p[i, j, 1] - by
                e = math.sqrt(ex * ex + ey * ey)
                if 1e-6 < e < br:
                    p[i, j, 0], p[i, j, 1] = bx + ex * br / e, by + ey * br / e
                lean = LEAN * max(0.0, p[i, j, 1] - ay)
                if right[i]:
                    if p[i, j, 0] > right_wall - lean:
                        p[i, j, 0] = right_wall - lean
                        q[i, j, 0] = p[i, j, 0]
                elif p[i, j, 0] < left_wall + lean:
                    p[i, j, 0] = left_wall + lean
                    q[i, j, 0] = p[i, j, 0]


@njit(cache=True)
def _ball(frame, trail, color):
    """The glowing ball with its tail; trail: (x, y, radius) of the last frames, the newest first."""
    h, w = frame.shape[:2]
    x, y, r = trail[0]
    glow = 2.3 * r + 20
    for py in range(max(0, int(y - glow)), min(h, int(y + glow) + 1)):
        for px in range(max(0, int(x - glow)), min(w, int(x + glow) + 1)):
            d = math.sqrt((px - x) ** 2 + (py - y) ** 2)
            if r < d < glow:
                k = 0.42 * (1 - (d - r) / (glow - r)) ** 2.2
                for c in range(3):
                    frame[py, px, c] = int(min(255.0, frame[py, px, c] + color[c] * k))
    n = len(trail)
    y0, y1 = trail[:, 1].min() - r, trail[:, 1].max() + r
    x0, x1 = trail[:, 0].min() - r, trail[:, 0].max() + r
    for py in range(max(0, int(y0)), min(h, int(y1) + 2)):
        for px in range(max(0, int(x0)), min(w, int(x1) + 2)):
            best = 0.0
            for j in range(1, n):
                k = 0.5 * (1 - j / n) ** 1.5
                if k <= best:
                    break
                rr = trail[j, 2] * (1 - 0.35 * j / n)
                d = math.sqrt((px - trail[j, 0]) ** 2 + (py - trail[j, 1]) ** 2)
                if d < rr + 1:
                    best = max(best, k * min(1.0, rr + 1 - d))
            if best > 0:
                for c in range(3):
                    frame[py, px, c] = int(frame[py, px, c] * (1 - best) + color[c] * best)
    for py in range(max(0, int(y - r) - 1), min(h, int(y + r) + 2)):
        for px in range(max(0, int(x - r) - 1), min(w, int(x + r) + 2)):
            dx, dy = (px - x) / r, (py - y) / r
            d = math.sqrt(dx * dx + dy * dy)
            a = min(1.0, max(0.0, (1 - d) * r + 0.5))
            if a <= 0:
                continue
            light = min(1.12, max(0.4, 1.12 - 0.5 * ((dx + 0.3) ** 2 + (dy + 0.35) ** 2)))
            spot = max(0.0, 1 - math.sqrt((dx + 0.36) ** 2 + (dy + 0.42) ** 2) / 0.4) ** 0.9
            for c in range(3):
                tone = color[c] * light * (1 - 0.75 * spot) + 255 * 0.75 * spot
                frame[py, px, c] = int(min(255.0, tone * a + frame[py, px, c] * (1 - a)))


def render(spec: dict, writer, fps: int, log=print) -> dict:
    way = plan(spec, fps)
    ball, cut, rows, hits, total = way["ball"], way["cut"], way["rows"], way["hits"], way["total"]
    many = cuts(spec)
    log(f"Strings: {spec['shape']}, {len(many)} bounces, the last one cuts {many[-1]:,}, free at {way['t_done']:.1f}s")
    colors, center, edge, _hue = PALETTES[int(spec["palette"]) % len(PALETTES)]
    rng = np.random.default_rng(spec["seed"] + 1)
    lines = threads(spec, rows)
    tones = np.array([np.array(bgr(colors[k % len(colors)]), np.float32) * rng.uniform(0.74, 1.08) for _, k, _ in lines])
    cloth, mask = _cloth(lines, tones)
    ink = [tuple(int(min(255, c)) for c in tone) for tone in tones]
    at = np.array([line[0] for line in lines])
    bg = radial_bg(center, edge)
    emoji = _emoji(spec["shape"])
    k = PICTURE / max(emoji.shape[:2])
    art = cv2.resize(emoji, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    mid = LAST - 40 - art.shape[0] / 2
    yy, xx = np.mgrid[TOP:H, LEFT:RIGHT].astype(np.float32)
    lamp = np.clip(1 - np.hypot(xx - W / 2, yy - mid) / 560, 0, 1)[..., None] ** 1.5
    shaft = bg[TOP:, LEFT:RIGHT]
    shaft[:] = np.clip(0.42 * shaft + lamp * np.array(bgr(center), np.float32) * 0.9, 0, 255)
    line1, line2 = hook_lines(spec)
    head1 = text_sprite(line1, "Poppins Black", fit_size(line1, "Poppins Black", 990, 84, 40, 9), fill="#FFE600", stroke=9)
    head2 = text_sprite(line2, "Poppins Black", fit_size(line2, "Poppins Black", 990, 62, 30, 7), stroke=7)
    label = text_sprite("STRINGS CUT", "Poppins ExtraBold", 34, fill="#D8DAE6", stroke=5)
    ropes = 2 * len(lines)
    p, q = np.zeros((ropes, NODES, 2)), np.zeros((ropes, NODES, 2))
    seg, right, tint, wide = np.zeros(ropes), np.zeros(ropes, np.uint8), [], []
    n = next_line = 0
    straight = None
    first = None
    for f in range(len(ball)):
        t = f / fps
        x, y, r = ball[f]
        while next_line < len(lines) and at[next_line] <= cut[f] - 1e-6:
            for s in (0, 1):
                wall = RIGHT if s else LEFT
                xs = np.linspace(wall, x, NODES)
                p[n, :, 0], p[n, :, 1] = xs, at[next_line]
                snap = np.linspace(0, 1, NODES) ** 2
                q[n, :, 0] = xs - (1 if s else -1) * snap * rng.uniform(500, 1100) / (fps * SUB)
                q[n, :, 1] = at[next_line] - snap * rng.uniform(-420, 160) / (fps * SUB)
                seg[n], right[n] = abs(x - wall) / (NODES - 1), s
                tint.append(ink[next_line])
                wide.append(round(lines[next_line][2]))
                n += 1
            next_line += 1
        rewind = t - (total - BACK_S)
        frame = bg.copy()
        free = t - way["t_done"]
        pop = 1 + 0.1 * math.sin(math.pi * min(1.0, max(0.0, free) / 0.45))
        face = cv2.resize(art, None, fx=pop, fy=pop, interpolation=cv2.INTER_LINEAR) if pop > 1 else art
        if 0 < free < 0.5:
            cv2.circle(frame, (W // 2, int(mid)), int(260 + 900 * free), (255, 255, 255), max(1, int(26 * (1 - free / 0.5))), cv2.LINE_AA)
        fx, fy = int(round(W / 2 - face.shape[1] / 2)), int(round(mid - face.shape[0] / 2))
        light = float(np.clip(0.05 + max(0.0, free) / 0.2, 0.05, 1.0))
        _mix(frame[fy:fy + face.shape[0], fx:fx + face.shape[1]], cv2.convertScaleAbs(face[..., :3], alpha=light), face[..., 3].copy())
        landing = [(t - h - took, k) for k, (h, took) in enumerate(hits) if h + took <= t]
        if cut[f] < H:
            dip = 0.0
            if landing and landing[-1][0] < 1.0:
                age, k = landing[-1]
                dip = min(34.0, 12 + 3.2 * k) * math.exp(-5.5 * age) * math.cos(2 * math.pi * 5.5 * age - 0.35)
            _drape(frame, cloth, mask, LEFT, STACK, cut[f], dip, float(np.clip(x - LEFT, 60, RIGHT - LEFT - 60)))
        if rewind < 0:
            _swing(p, q, seg, right, n, x, y, r + 4, float(LEFT), float(RIGHT), 1 / (fps * SUB), SUB, PULL)
            shown = p[:n]
        else:
            if straight is None:
                straight = np.stack([np.stack([np.linspace(RIGHT if right[i] else LEFT, W / 2, NODES), np.full(NODES, p[i, 0, 1])], -1) for i in range(n)])
            back = min(1.0, rewind / (0.72 * BACK_S))
            back = back * back * (3 - 2 * back)
            shown = p[:n] * (1 - back) + straight * back
        if rewind < 0.72 * BACK_S:
            pts = np.round(shown * 16).astype(np.int32)
            for i in range(n):
                cv2.polylines(frame, [pts[i]], False, tint[i], wide[i], cv2.LINE_AA, 4)
        else:
            _drape(frame, cloth, mask, LEFT, STACK, float(STACK), 0.0, 460.0)
        cv2.polylines(frame, [np.array([(LEFT - 3, H), (LEFT - 3, TOP), (RIGHT + 3, TOP), (RIGHT + 3, H)])], False, (235, 235, 245), 4, cv2.LINE_AA)
        blit(frame, head1, W / 2, 172)
        blit(frame, head2, W / 2, 266)
        blit(frame, label, W / 2, 366)
        started = [(t - h, k) for k, (h, _) in enumerate(hits) if h <= t]
        count, age, hue = 0, 9.0, "#FFFFFF"
        if started and rewind < 0.5 * BACK_S:
            age, k = started[-1]
            count, hue = many[k], colors[k % len(colors)]
        waiting = len(started) == len(many) - 1 and started[-1][0] > hits[len(started) - 1][1] + 0.35
        text = "?" if waiting else f"{count:,}"
        size = pop_scale(age, 0.3, 1.2) if age < 0.3 else 1.0
        if waiting:
            size, hue = 1.05 + 0.1 * math.sin(t * 11), "#FFE600"
        if y < H + 2 * r:
            trail = ball[f:f + 1] if rewind >= 0 else ball[max(0, f - 9):f + 1][::-1]
            _ball(frame, trail.copy(), np.array(bgr(colors[0 if rewind >= 0 else len(landing) % len(colors)]), np.float64))
        blit(frame, text_sprite(text, "Poppins Black", 128, fill=hue, stroke=12), W / 2, 478, scale=size)
        if first is None:
            first = frame.copy()
        writer.write(first if f == len(ball) - 1 else frame)
    return {"total": total, "hits": [h for h, _ in hits], "took": [took for _, took in hits], "t_done": way["t_done"],
            "times": spec["times"], "last": many[-1], "strings": sum(many), "cover_at": hits[-2][0] + hits[-2][1] + 0.45}


def soundtrack(info: dict, spec: dict) -> np.ndarray:
    total, n = info["total"], len(info["hits"])
    scale = au.pentatonic(55, 98)
    notes = []
    for k, (t, took) in enumerate(zip(info["hits"], info["took"])):
        run = 3 + round(13 * k / (n - 1))
        low = round((len(scale) - 17) * k / (n - 1))
        for i in range(run):
            notes.append((t + (took + 0.02 * run) * i / run, scale[min(len(scale) - 1, low + i)], 0.5 + 0.4 * k / (n - 1)))
        notes.append((t + took + 0.03, scale[low] - 12, 0.7))
    mix = au.render_notes(notes, total, "pluck", min_gap=0.0, dur=1.1, transpose=spec["transpose"])
    for k, (t, took) in enumerate(zip(info["hits"], info["took"])):
        au.place(mix, au.whoosh(0.22 + took, seed=k), max(0.0, t - 0.05), 0.12 + 0.4 * k / (n - 1))
        au.place(mix, au.thud(), t + took, 0.25 + 0.55 * k / (n - 1))
    au.place(mix, au.sweep_up(1.0), info["hits"][-1] - 1.0, 0.4)
    au.place(mix, au.chord([60, 64, 67, 72, 76], 2.2, "bell", 0.9), info["t_done"] + 0.2, 0.7)
    au.place(mix, au.whoosh(0.8, seed=5), total - BACK_S, 0.6)
    mix += au.pad(total, root=48, vol=0.05)[: len(mix)]
    return mix
