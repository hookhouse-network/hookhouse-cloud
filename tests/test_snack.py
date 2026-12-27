"""Tests for Brain Snack v3 (fast: physics and planning only, no video rendering)."""
import numpy as np
import pytest

from engine.snack import audio as au
from engine.snack import maker, multiply, readfast, spiral, versus
from engine.snack.canvas import blit, text_sprite


def test_melodies_are_playable_notes():
    for name, notes in au.MELODIES.items():
        assert len(notes) >= 12, name
        assert all(36 <= n <= 96 for n in notes), name
    clip = au.render_notes([(0.0, 60, 0.8), (0.05, 62, 0.8), (0.5, 64, 0.8)], 1.5, "marimba")
    assert clip.shape == (int(1.5 * au.SR),) and np.abs(clip).max() > 0.01


def test_spiral_story_always_ends_with_the_winning_try():
    segs = spiral.build_spiral()
    for rule in ("speed", "size", "boost"):
        atts = spiral.plan_attempts(segs, rule, 4, seed=3)
        assert atts[-1].outcome == 1, rule                      # last try reaches the center
        assert all(a.outcome != 1 for a in atts[:-1]), rule     # earlier tries fail
        assert all(a.duration >= 5 for a in atts)


def test_every_multiply_shape_is_a_usable_container():
    for shape in multiply.SHAPES:
        m = multiply.silhouette(shape, "B")
        area = (m > 0).mean()
        assert 0.08 < area < 0.45, shape                         # big, but inside the frame
        assert m[0].max() == 0 and m[-1].max() == 0              # nothing touches the frame edge


def test_multiply_fill_is_paced_not_instant():
    sim = multiply.Sim(multiply.silhouette("heart"), seed=5)
    sim.events = []
    frames = sim.run()
    assert 6.0 <= len(frames) / 60 <= 16.0
    assert len(frames[-1][0]) >= sim.target


def test_fights_end_in_a_ko_and_the_league_counts_head_to_head(tmp_path, monkeypatch):
    frames, events, winner, ko, fighters = versus.plan_fight("Gummo", "Mochi", 3)
    assert ko is not None and 20 <= ko <= 60 and winner in ("Gummo", "Mochi")
    assert min(f.hp for f in fighters) <= 0
    monkeypatch.setattr(versus, "LEAGUE", tmp_path / "league.json")
    assert versus.record("Gummo", "Mochi") == (1, 1, 0)
    assert versus.record("Mochi", "Gummo") == (1, 1, 1)


def test_readfast_words_speed_up_and_bounces_stay_inside():
    d = readfast.schedule(30)
    assert d[0] == pytest.approx(0.45) and d[-1] == pytest.approx(0.14)
    assert all(a > b for a, b in zip(d, d[1:]))
    pts = readfast.bounce_points(30, np.random.default_rng(1))
    assert all(np.hypot(x - readfast.CX, y - readfast.CY) <= readfast.R for x, y in pts)


def test_new_specs_do_not_repeat_recent_combinations():
    history = []
    seen = set()
    for i in range(25):
        spec = maker.new_spec("multiply", history, seed=i)
        key = maker._combo_key(spec)
        assert key not in seen
        seen.add(key)
        history.append(spec)
    assert maker.choose_format([{"format": "spiral"}]) != "spiral"   # never the same format twice in a row


def test_text_sprites_blend_onto_frames():
    frame = np.zeros((200, 400, 3), np.uint8)
    spr = text_sprite("HELLO", "Poppins Black", 60, stroke=6)
    assert spr.shape[2] == 4 and spr[..., 3].max() == 255
    blit(frame, spr, 200, 100)
    blit(frame, spr, -500, -500)                                   # fully off-screen is ignored
    assert frame.max() > 200


def test_a_picture_shape_is_not_used_twice_until_all_were_shown(tmp_path, monkeypatch):
    monkeypatch.setattr(maker, "ROOT", tmp_path)
    folder = tmp_path / "output" / "brain_snack"
    shapes = list(multiply.PICTURES)
    for i, s in enumerate(shapes[:-1]):
        (folder / f"20261201_1010{i:02d}_{s.replace(' ', '-')}_multiply").mkdir(parents=True)
    (folder / "20261202_101010_multiply").mkdir()
    (folder / "20261130_101010_heart_multiply").mkdir()
    assert set(maker.made_formats()) == {"multiply"}
    spec = maker.new_spec("multiply", [], seed=4)
    assert spec["shape"] == shapes[-1] and spec["ball"] in (8, 9, 11, 13)
    assert multiply.hook_lines(spec)[1] == f"Can it fill the {shapes[-1]}?"
    assert maker.new_spec("multiply", [spec], seed=5)["shape"] == shapes[0]
    assert len({maker.new_spec("colorsort", [], seed=i)["shape"] for i in range(9)}) > 3
    assert not set(multiply.PICTURES) & set(multiply.SHAPES)


def test_a_picture_is_one_solid_container_and_its_own_reveal(tmp_path, monkeypatch):
    import cv2
    art = np.zeros((512, 512, 4), np.uint8)
    cv2.circle(art, (256, 300), 190, (40, 60, 220, 255), -1)
    cv2.circle(art, (40, 40), 20, (0, 255, 0, 255), -1)
    cv2.imwrite(str(tmp_path / "x.png"), art)
    monkeypatch.setattr("engine.media.stickers.emoji_png", lambda e: tmp_path / "x.png")
    multiply._picture.cache_clear()
    mask = multiply.silhouette("panda")
    assert cv2.connectedComponents(mask)[0] == 2 and 0.08 < (mask > 0).mean() < 0.6
    reveal = multiply.reveal_art("panda", mask, 1)
    assert tuple(int(v) for v in reveal[multiply.CY + 100, multiply.CX]) == (40, 60, 220)
    multiply._picture.cache_clear()
    monkeypatch.setattr("engine.media.stickers.emoji_png", lambda e: None)
    with pytest.raises(RuntimeError):
        multiply.silhouette("panda")


def test_the_spiral_has_a_picture_as_its_goal(monkeypatch):
    art = np.zeros((1920, 1080, 4), np.uint8)
    art[500:1400, 100:980] = (40, 60, 220, 255)
    monkeypatch.setattr(multiply, "_picture", lambda shape: art)
    spec = maker.new_spec("spiral", [], seed=3)
    assert spec["shape"] in multiply.PICTURES and spec["palette"] in range(len(multiply.PALETTES))
    assert f"to reach the {spec['shape']}. Which try?" in maker.screen_hook(spec)
    assert "the center. Which try?" in maker.screen_hook({"format": "spiral", "rule": "speed"})
    assert all(spec["shape"] in t for t in maker.titles_for(spec))
    assert f"{spec['shape']} in the center" in maker.describe(spec, {"attempts": 3, "win_at": 24, "total": 30})

    class Frames(list):
        def write(self, f):
            if len(self) % 40 == 0 or len(self) < 2:
                self.append(f.copy())
            else:
                self.append(None)
    frames = Frames()
    info = spiral.render(dict(spec, attempts=3), frames, 10, None, log=lambda *_: None)
    assert len(frames) == int(info["total"] * 10)
    won = [t for t, what in info["sfx"] if what == "win"]
    assert len(won) == 1 and 0 <= won[0] - info["win_at"] < 0.11 and info["win_at"] < info["cover_at"] < info["total"]
    b, g, r = (int(v) for v in frames[0][int(spiral.CY), int(spiral.CX)])
    assert r > 180 and b < 90


def test_the_ball_video_opens_on_the_full_picture_and_loops(monkeypatch):
    art = np.zeros((1920, 1080, 4), np.uint8)
    art[560:1360, 140:940] = (40, 60, 220, 255)
    monkeypatch.setattr(multiply, "_picture", lambda shape: art)
    frames = []

    class Sink:
        def write(self, f):
            frames.append(f[::8, ::8].copy())
    info = multiply.render({"shape": "panda", "seed": 5, "ball": 13, "palette": 1}, Sink(), 20, log=lambda *_: None)
    red = lambda f: int(f[multiply.CY // 8 + 20, multiply.CX // 8 + 20][2])
    lead = int(0.7 * 20)
    assert red(frames[0]) > 180 and red(frames[lead]) < 90 and red(frames[-2]) > 180
    assert (frames[0] == frames[-1]).all() and len(frames) == int(round(info["total"] * 20))
    assert min(t for t, _ in info["clones"]) > 0.7 and info["t_fill"] < info["cover_at"] < info["total"]
    mix = multiply.soundtrack(info, {"instrument": "bell"})
    assert abs(len(mix) - int(info["total"] * au.SR)) <= au.SR // 10 and np.isfinite(mix).all()
