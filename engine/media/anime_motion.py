from __future__ import annotations

import re

import cv2
import numpy as np

KINDS = (
    ("rain", re.compile(r"\brain(?!bow)|\bstorm|monsoon|downpour|बारिश|बरसात|तूफ़?ान", re.I)),
    ("snow", re.compile(r"\bsnow|blizzard|\bfrozen\b|बर्फ", re.I)),
    ("embers", re.compile(r"\bfire|flame|burn|torch|battle|\bwar\b|siege|explo|smoke|\bash(es)?\b|cannon|"
                          r"आग|जल(ा|ती|ते)|युद्ध|जंग|मशाल|लड़ाई", re.I)),
    ("petals", re.compile(r"\bgarden|blossom|petal|\bflower|wedding|temple|फूल|मंदिर|विवाह", re.I)),
)
ACTION = re.compile(r"\b(run|sprint|race|charg|leap|jump|dunk|shoot|shot|strik|smash|hit|punch|swing|throw|kick|dive|"
                    r"slam|attack|clash|chase|gallop|bowl|batt|swords?\b|explo)\w*|दौड़|हमला|प्रहार|छक्का|वार\b|टूट पड़", re.I)
ARMS = re.compile(r"\b(squids?|octopus\w*|jell(y|ies)\w*|tentacles?|arms?|eels?|worms?|siphonophores?|snakes?|ribbon\w*|"
                  r"anemones?|nautilus|cuttlefish|krakens?|pyrosomes?|sea dragons?|feelers?)\b", re.I)
RIGID = re.compile(r"\b(ships?|shipwrecks?|wrecks?|hulls?|submarines?|submersibles?|robots?|rovs?|boats?|anchors?|corals?|"
                   r"reefs?|rock\w*|cables?|crust|vents?|skeletons?|seafloor|sea floor|ocean floor)\b", re.I)
DRY = re.compile(r"\b(laborator\w*|labs?|microscop\w*|museums?|tables?|desks?|monitors?|screens?|maps?|aerial|satellite|sky|"
                 r"beach\w*|shore\w*|coast\w*|horizon|rulers?|cutaway|cross-section|diagram|jars?|deck|kitchen|street)\b", re.I)
ON_TWOS = 12.0
BURST_S = 0.75


def pick(text: str, look: str | bool = True) -> str:
    """look "sea" (an underwater channel): the animal swims; one with arms or a long body waves them, a ship stays stiff."""
    if look == "sea":
        return "" if DRY.search(text or "") else "sea+arms" if ARMS.search(text or "") else \
            "sea+rigid" if RIGID.search(text or "") else "sea"
    kind = next((k for k, rx in KINDS if rx.search(text or "")), "motes")
    return kind + ("+action" if ACTION.search(text or "") else "")


class AnimeMotion:
    def __init__(self, fx: str, size: tuple[int, int], seed: int = 0):
        self.kind, _, act = fx.partition("+")
        self.action, self.swim, self.rig = act == "action", act or "fish", None
        self.W, self.H = size
        self.w, self.h = size[0] // 2, size[1] // 2
        self.seed = seed
        rng = np.random.default_rng(seed)
        n = {"rain": 150, "snow": 110, "embers": 70, "petals": 34, "sea": 110}.get(self.kind, 55)
        self.p = rng.uniform(0, 1, (n, 5)).astype(np.float32)
        self.hot = None

    def _bones(self, gx: np.ndarray, gy: np.ndarray, near: np.ndarray) -> tuple:
        """What moves in an underwater picture: the body (it floats), and how much each part swings: thin parts far from
        the thick core (arms, tail, fins) the most, the sea floor not at all."""
        lo, hi = np.percentile(near, 15), np.percentile(near, 98)
        m = np.clip((near - (lo + 0.30 * (hi - lo))) / (0.22 * (hi - lo) + 1e-6), 0, 1).astype(np.float32)
        full = m.mean(axis=1) > 0.8
        floor = len(full) if full.all() else len(full) - int(np.argmin(full[::-1]))
        m[floor:] = 0
        s = near.shape[1]
        thick = cv2.GaussianBlur(m, (0, 0), s * 0.085)
        iy, ix = np.unravel_index(int(np.argmax(cv2.GaussianBlur(m, (0, 0), s * 0.13))), m.shape)
        rx, ry = gx - gx[iy, ix], gy - gy[iy, ix]
        r = np.hypot(rx, ry) + 1e-3
        limb = cv2.GaussianBlur(cv2.dilate(m, np.ones((9, 9), np.uint8)), (0, 0), s * 0.022)
        limb = limb * np.clip(r / (0.42 * self.W), 0, 1) ** 1.3 * np.clip(1.35 - thick / max(float(thick.max()), 1e-3), 0.12, 1)
        if floor < len(full):
            limb = limb * np.clip((floor - np.arange(len(full), dtype=np.float32)) / (0.08 * len(full)), 0, 1)[:, None]
        return cv2.GaussianBlur(m, (0, 0), s * 0.03), limb, rx / r, ry / r, r, np.arctan2(ry, rx)

    def _swim(self, gx: np.ndarray, gy: np.ndarray, near: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray]:
        if self.rig is None:
            self.rig = self._bones(gx, gy, near)
        body, limb, ux, uy, r, ang = self.rig
        amp = limb * self.W * (0.0 if self.swim == "rigid" else 0.034)
        if self.swim == "arms":
            ph = r * (2 * np.pi / (0.62 * self.W)) - t * 3.4 + 1.7 * np.sin(2 * ang + self.seed)
            side, along = amp * np.sin(ph), amp * 0.35 * np.sin(ph * 0.5 + 0.8)
        else:
            beat = np.sin(t * 5.2 - r * (2 * np.pi / (1.1 * self.W)))
            side, along = amp * 0.25 * beat, amp * 0.9 * beat
        sway = body * (0.35 if self.swim == "rigid" else 1.0)
        dx = ux * along - uy * side + sway * self.W * 0.007 * np.sin(t * 0.9 + self.seed)
        dy = uy * along + ux * side + sway * self.H * 0.006 * np.sin(t * 1.3 + 1.0)
        dx = dx + (1 - body) * self.W * 0.0022 * np.sin(t * 1.1 + gy * (2 * np.pi / (self.H * 0.3)))
        return dx.astype(np.float32), dy.astype(np.float32)

    def offsets(self, gx: np.ndarray, gy: np.ndarray, near: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray]:
        if self.kind == "sea":
            return self._swim(gx, gy, near, t)
        body = np.clip((near - 0.45) * 2.6, 0, 1)
        up = np.clip(0.5 - gy / self.H, 0, 1)
        gust = 0.75 + 0.25 * np.sin(t * 0.9 + self.seed)
        wave = np.sin(t * 2.6 - gy * (2 * np.pi / (self.H * 0.42)) + gx * (2 * np.pi / (self.W * 1.7)) + self.seed)
        dx = body * up * wave * gust * self.W * 0.0052
        dy = body * up * np.sin(t * 1.75 + self.seed) * self.H * 0.0022
        if self.hot is not None:
            lick = np.sin(t * 13 + gy * (2 * np.pi / (self.H * 0.045))) + 0.6 * np.sin(t * 21 + gx * (2 * np.pi / (self.W * 0.05)))
            dx = dx + self.hot * lick * self.W * 0.0042
            dy = dy + self.hot * (np.sin(t * 9 + self.seed) + 0.5 * lick) * self.H * 0.0034
        return dx.astype(np.float32), dy.astype(np.float32)

    def _find_fire(self, frame: np.ndarray, near: np.ndarray) -> None:
        small = (self.w // 4, self.h // 4)
        b, g, r = cv2.split(cv2.resize(frame, small, interpolation=cv2.INTER_NEAREST))
        core = ((r > 235) & (g > 175) & (cv2.resize(near, small) < 0.6)).astype(np.uint8)
        core = cv2.morphologyEx(core, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        n, lab, stat, _ = cv2.connectedComponentsWithStats(core)
        big = [k for k in range(1, n) if stat[k][4] >= 0.0008 * core.size and stat[k][3] >= 1.15 * stat[k][2]]
        m = np.isin(lab, big).astype(np.float32)
        share = float(m.mean())
        soft = cv2.GaussianBlur(cv2.dilate(m, np.ones((5, 5), np.uint8)), (0, 0), 1.6)
        self.hot = cv2.resize(soft, (self.w, self.h), interpolation=cv2.INTER_LINEAR) if 0 < share < 0.08 else None

    def _points(self, t: float):
        a, b, c, d, e = self.p.T
        depth = 0.25 + 0.75 * c
        if self.kind == "rain":
            y = (b + t * (1.5 + depth)) % 1.1 - 0.05
            return (a + 0.12 * y) % 1.0, y, depth, d
        if self.kind == "snow":
            return ((a + 0.03 * np.sin(t * 1.1 + 6.28 * d) + 0.02 * t) % 1.0, (b + t * 0.09 * (0.6 + depth)) % 1.06 - 0.03,
                    depth, d)
        if self.kind == "petals":
            return ((a + t * 0.07 * depth + 0.03 * np.sin(t * 1.6 + 6.28 * d)) % 1.1 - 0.05,
                    (b + t * 0.075 * (0.5 + depth)) % 1.08 - 0.04, depth, d)
        if self.kind == "embers":
            return ((a + 0.035 * np.sin(t * 1.9 + 6.28 * d) + 0.05 * t * depth) % 1.0,
                    1.04 - (b + t * 0.13 * (0.5 + depth)) % 1.08, depth, d)
        if self.kind == "sea":
            return ((a + 0.018 * np.sin(t * 0.8 + 6.28 * d) - 0.012 * t * depth) % 1.0, (b + t * 0.022 * (0.5 + depth)) % 1.0,
                    depth, d)
        return ((a + 0.02 * np.sin(t * 0.5 + 6.28 * d)) % 1.0, (b - 0.018 * t * (0.5 + depth)) % 1.0, depth, d)

    def _layer(self, t: float, near: np.ndarray) -> np.ndarray:
        layer = np.zeros((self.h, self.w, 3), np.uint8)
        x, y, depth, ph = self._points(t)
        unit = self.w / 540
        for px, py, dz, f in zip(x, y, depth, ph):
            ix, iy = int(px * self.w), int(py * self.h)
            if not (0 <= ix < self.w and 0 <= iy < self.h) or (dz < 0.7 and near[iy, ix] > 0.62):
                continue
            if self.kind == "rain":
                v = int(70 + 90 * dz)
                cv2.line(layer, (ix, iy), (ix - int(5 * dz * unit), iy - int(44 * dz * unit)), (v, v, int(v * 0.9)), 1,
                         cv2.LINE_AA)
            elif self.kind == "snow":
                v = int(130 + 110 * dz)
                cv2.circle(layer, (ix, iy), max(1, int(3.4 * dz * unit)), (v, v, v), -1, cv2.LINE_AA)
            elif self.kind == "petals":
                r = 7.5 * dz * unit
                cv2.ellipse(layer, (ix, iy), (max(2, int(r)), max(1, int(r * (0.25 + 0.5 * abs(np.sin(t * 2.4 + 6.28 * f)))))),
                            float(f * 360 + t * 70), 0, 360, (190, 165, 245), -1, cv2.LINE_AA)
            elif self.kind == "sea":
                v = int(45 + 95 * dz * (0.6 + 0.4 * np.sin(t * 0.9 + 6.28 * f)))
                cv2.circle(layer, (ix, iy), max(1, int(2.2 * dz * unit)), (v, int(v * 0.95), int(v * 0.8)), -1, cv2.LINE_AA)
            elif self.kind == "embers":
                lit = 0.55 + 0.45 * np.sin(t * 7 + 6.28 * f)
                cv2.circle(layer, (ix, iy), max(1, int(2.8 * dz * unit)),
                           (int(40 * lit), int(130 * lit + 40), int(200 * lit + 55)), -1, cv2.LINE_AA)
            else:
                lit = max(0.0, np.sin(t * 0.9 + 6.28 * f))
                cv2.circle(layer, (ix, iy), max(1, int(2.6 * dz * unit)),
                           (int(120 * lit), int(150 * lit), int(165 * lit)), -1, cv2.LINE_AA)
        if self.kind in ("embers", "motes"):
            halo = cv2.GaussianBlur(cv2.resize(layer, (self.w // 4, self.h // 4), interpolation=cv2.INTER_AREA), (0, 0), 1.3 * unit)
            layer = cv2.add(layer, cv2.resize(cv2.convertScaleAbs(halo, alpha=2.2), (self.w, self.h)))
        return layer

    def _speed_lines(self, t: float) -> np.ndarray:
        rng = np.random.default_rng(self.seed * 977 + int(t * ON_TWOS))
        mask = np.zeros((self.h, self.w), np.uint8)
        c = np.array([self.w / 2, self.h * 0.45])
        far = float(np.hypot(self.w, self.h))
        for ang in rng.uniform(0, 2 * np.pi, 64):
            d = np.array([np.cos(ang), np.sin(ang)])
            tip = c + d * np.array([self.w * 0.47, self.h * 0.36]) * rng.uniform(0.95, 1.35)
            side = np.array([-d[1], d[0]]) * rng.uniform(1.5, 6.5) * self.w / 540
            cv2.fillConvexPoly(mask, np.array([tip, c + d * far + side, c + d * far - side], np.int32), 255, cv2.LINE_AA)
        return mask

    def draw(self, frame: np.ndarray, near: np.ndarray, t: float) -> np.ndarray:
        if self.kind == "embers" and int(t * 30) % 3 == 0:
            self._find_fire(frame, near)
        layer = self._layer(t, near)
        out = cv2.add(frame, cv2.resize(layer, (self.W, self.H), interpolation=cv2.INTER_LINEAR))
        if self.action and t < BURST_S:
            a = cv2.resize(self._speed_lines(t), (self.W, self.H), interpolation=cv2.INTER_LINEAR)
            k = (a.astype(np.float32) * (0.62 * (1 - t / BURST_S) / 255))[..., None]
            out = (out * (1 - k) + 255 * k).astype(np.uint8)
        return out
