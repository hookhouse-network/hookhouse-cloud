"""Tests for Brain Snack v3 (fast: physics and planning only, no video rendering)."""
import re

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
        assert all(3.5 <= a.duration <= spiral.CAP_S + 0.1 for a in atts)
        assert spiral.nearest(atts[-2]) < spiral.nearest(atts[0])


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
    assert maker.screen_hook(spec).startswith(f"Which try reaches the {spec['shape']}? Each try, the ")
    assert all(spec["shape"] in t for t in maker.titles_for(spec))
    assert f"{spec['shape']} in the center" in maker.describe(spec, {"attempts": 3, "win_at": 24, "total": 30})

    class Frames(list):
        def write(self, f):
            if len(self) % 40 == 0 or len(self) < 2:
                self.append(f.copy())
            else:
                self.append(None)
    frames = Frames()
    info = spiral.render(dict(spec, attempts=3), frames, 10, log=lambda *_: None)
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


def test_the_gear_crushes_all_the_time_grows_until_it_locks_and_loops(monkeypatch):
    from engine.snack import gear
    from engine.uniq import repeat_ratio
    spec = maker.new_spec("gear", [], seed=3)
    assert spec["shape"] in multiply.PICTURES and spec["teeth"] in gear.TEETH and spec["ball"] in (11, 12, 13)
    done = gear.plan(spec)
    times, sizes = [h[0] for h in done["hits"]], [f[4] for f in done["frames"]]
    assert times[0] < 1 and max(b - a for a, b in zip(times, times[1:])) < 1.2
    assert sum(t < 4 for t in times) > 15 and done["crushed"] == len(times) > 1500
    assert sizes[0] == gear.START and sizes[-1] == gear.RING and sizes == sorted(sizes)
    assert abs(done["t_fit"] - gear.GROW_S) < 1

    art = np.zeros((640, 640, 4), np.uint8)
    art[...] = (40, 60, 220, 255)
    monkeypatch.setattr(gear, "_emoji", lambda shape: art)
    monkeypatch.setattr(gear, "GROW_S", 1.5)
    frames = []

    class Sink:
        def write(self, f):
            frames.append(f[::4, ::4].copy())
    info = gear.render(spec, Sink(), 30, log=lambda *_: None)
    middle = [tuple(int(v) for v in f[gear.CY // 4, gear.CX // 4]) for f in (frames[0], frames[int((info["t_fit"] + 1) * 30)])]
    assert middle[0] != middle[1] == (40, 60, 220)
    assert (frames[0] == frames[-1]).all() and len(frames) == int(round(info["total"] * 30))
    assert len(info["hits"]) == info["crushed"] and info["cover_at"] < info["t_fit"] < info["total"]
    mix = gear.soundtrack(info, spec)
    assert abs(len(mix) - int(info["total"] * au.SR)) <= au.SR // 10 and np.isfinite(mix).all()

    titles, shown = maker.titles_for(spec), maker.describe(spec, info)
    assert all(maker.true_to(t, shown) and len(t) <= 80 for t in titles)
    assert max(repeat_ratio(a, b) for i, a in enumerate(titles) for b in titles[i + 1:]) < 0.8
    assert maker.screen_hook(spec) == f"Every ball makes the {spec['shape']} BIGGER ...until it locks into the ring"


def test_one_ball_wakes_the_crowd_and_it_becomes_the_picture(monkeypatch):
    from engine.snack import swarm
    from engine.uniq import repeat_ratio
    art = np.zeros((500, 640, 4), np.uint8)
    art[40:460, 60:580] = (40, 60, 220, 255)
    monkeypatch.setattr(swarm, "_emoji", lambda shape: art)
    monkeypatch.setattr(swarm, "N", 900)
    monkeypatch.setattr(swarm, "SPREAD_S", 2.0)
    spec = maker.new_spec("swarm", [], seed=3)
    assert spec["shape"] in multiply.PICTURES
    places, gap, colors = swarm.picture(spec["shape"])
    assert len(places) == len(swarm.crowd()[0]) == 900 and np.hypot(places[:, 0], places[:, 1]).max() <= swarm.ARENA
    assert np.abs(colors.astype(int) - (62, 62, 220)).max() <= 1
    frames = []

    class Sink:
        def write(self, f):
            frames.append(f[::4, ::4].copy())
    info = swarm.render(spec, Sink(), 20, log=lambda *_: None)
    count = info["count"]
    assert count[0] == 0 and count == sorted(count) and count[-1] == 900 and info["t_all"] < 5
    assert (frames[0] == frames[-1]).all() and len(frames) == int(round(info["total"] * 20))
    red = lambda f: int(((f[..., 2] > 170) & (f[..., 0] < 100) & (f[..., 1] < 100)).sum())
    assert red(frames[int((info["t_done"] + 1) * 20)]) > 8000 > 900 > red(frames[0])
    mix = swarm.soundtrack(info, spec)
    assert abs(len(mix) - int(info["total"] * au.SR)) <= au.SR // 10 and np.isfinite(mix).all()

    titles, shown = maker.titles_for(spec), maker.describe(spec, info)
    assert not any(spec["shape"] in t.lower() for t in titles + [shown, maker.screen_hook(spec)])
    assert all(maker.true_to(t, shown) and len(t) <= 80 for t in titles)
    assert max(repeat_ratio(a, b) for i, a in enumerate(titles) for b in titles[i + 1:]) < 0.8


def test_every_bounce_cuts_more_strings_and_frees_the_picture(monkeypatch):
    from engine.snack import strings
    from engine.uniq import repeat_ratio
    spec = maker.new_spec("strings", [], seed=3)
    assert spec["shape"] in multiply.PICTURES and spec["times"] in strings.BOUNCES
    for times in strings.BOUNCES:
        one = dict(spec, times=times)
        way = strings.plan(one)
        starts, ball, done = [t for t, _ in way["hits"]], way["ball"], int(way["t_done"] * 60) + 1
        assert strings.cuts(one)[:3] == [1, times, times ** 2] and len(starts) == len(strings.cuts(one))
        assert starts[0] < 0.5 and max(b - a for a, b in zip(starts, starts[1:])) < 2.6 and 14 < way["total"] < 24
        assert (np.diff(way["cut"]) >= 0).all() and way["cut"][done - 2] < strings.H == way["cut"][done]
        assert (ball[:done, 0] - ball[:done, 2]).min() > strings.LEFT and (ball[:done, 0] + ball[:done, 2]).max() < strings.RIGHT
        assert (ball[:done - 1, 1] + ball[:done - 1, 2]).max() < strings.H + 1 and ball[done, 2] > 4 * ball[0, 2]

    art = np.zeros((640, 640, 4), np.uint8)
    art[...] = (40, 60, 220, 255)
    monkeypatch.setattr(strings, "_emoji", lambda shape: art)
    monkeypatch.setattr(strings, "BOUNCES", {3: 5})
    monkeypatch.setattr(strings, "PITCH", 12)
    spec["times"], frames = 3, []

    class Sink:
        def write(self, f):
            frames.append(f[::4, ::4].copy())
    info = strings.render(spec, Sink(), 10, log=lambda *_: None)
    red = lambda f: int((np.abs(f.astype(int) - (40, 60, 220)).max(-1) <= 2).sum())
    assert (frames[0] == frames[-1]).all() and len(frames) == int(round(info["total"] * 10))
    assert red(frames[0]) < 200 and red(frames[int((info["t_done"] + 1.5) * 10)]) > 20000
    assert info["last"] == 81 and info["strings"] == 121 and info["cover_at"] < info["t_done"] < info["total"]
    mix = strings.soundtrack(info, spec)
    assert abs(len(mix) - int(info["total"] * au.SR)) <= au.SR // 10 and np.isfinite(mix).all()

    titles, shown = maker.titles_for(spec), maker.describe(spec, info)
    assert not any(spec["shape"] in t.lower() for t in titles + [shown, maker.screen_hook(spec)])
    assert all(maker.true_to(t, shown) and len(t) <= 80 for t in titles)
    assert max(repeat_ratio(a, b) for i, a in enumerate(titles) for b in titles[i + 1:]) < 0.8
    assert maker.screen_hook(spec) == "Every bounce cuts 3X MORE strings What is behind them?"


def test_the_instagram_version_of_a_loop_keeps_its_full_length(tmp_path, monkeypatch):
    from engine import reels
    cuts = []
    monkeypatch.setattr(reels, "trimmed_variant", lambda src, out, trim: cuts.append(trim))
    monkeypatch.setattr(reels.ffmpeg, "run", lambda args: cuts.append("full"))
    monkeypatch.setattr(reels, "_cover_from", lambda *a: None)
    for fmt in ("multiply", "gear", "swarm", "strings", "spiral"):
        reels.snack_reel(tmp_path, {"snack_format": fmt, "title": "One small gear"}, {"id": "brain_snack"})
    assert cuts == ["full", "full", "full", "full", 0.35]


def test_every_scam_round_is_clear_and_the_voice_names_the_right_card():
    from engine.snack import spot
    address = re.compile(r"[\w-]+\.[a-z]{2,}\b")
    for rid, r in spot.rounds().items():
        for kind in ("link", "plain", "real"):
            c = r[kind]
            assert c["mark"] in c["text"] and len(c["text"]) <= 72 and c["clue"] and c["say"].endswith("."), (rid, kind)
            assert bool(address.search(c["text"])) == (kind == "link"), (rid, kind)
        assert all("_" in a for a in address.findall(r["link"]["text"])), rid
    places = set()
    for seed in range(12):
        spec = {"seed": seed, "shape": "toll"}
        kinds, lines = spot.order(spec), spot.spoken(spec)
        places.add(kinds.index("real"))
        for line, kind in zip(lines[1:], ("plain", "link", "real")):
            assert line.startswith(f"Number {spot.NUMBERS[kinds.index(kind)]} is ") and ("scam" in line.split(".")[0]) == (kind != "real")
    assert places == {0, 1, 2}


def test_a_scam_round_is_not_repeated_on_any_channel(tmp_path, monkeypatch):
    from engine.snack import spot
    monkeypatch.setattr(maker, "ROOT", tmp_path)
    ids = list(spot.rounds())
    for i, s in enumerate(ids[:-1]):
        channel = ("hot_take_hq", "brain_snack")[i % 2]
        (tmp_path / "output" / channel / f"20261228_1010{i:02d}_{s}_spot").mkdir(parents=True)
    assert maker.new_spec("spot", [], seed=1)["shape"] == ids[-1]
    (tmp_path / "output" / "hot_take_hq" / f"20261229_101010_{ids[-1]}_spot").mkdir()
    (tmp_path / "output" / "hot_take_hq" / f"20261229_111010_{ids[0]}_spot").mkdir()
    assert maker.new_spec("spot", [], seed=1)["shape"] == ids[1]
    assert "spot" not in maker.READY


def test_a_campaign_video_is_the_scam_game_with_its_ad_label(tmp_path, monkeypatch):
    drawn, kept = [], []

    def fake_render(spec, out_dir, brain=None, channel=None, memory=None, log=print):
        drawn.append(dict(spec))
        return {"total": 24.0, "ai_voice": True, "cover_at": 4.6, "beats": [{"narration": "Number one is real."}]}
    monkeypatch.setattr(maker, "ROOT", tmp_path)
    monkeypatch.setattr(maker, "HISTORY", tmp_path / "history.json")
    monkeypatch.setattr(maker, "render_spec", fake_render)
    monkeypatch.setattr(maker.ffmpeg, "duration", lambda p: 24.0)
    monkeypatch.setattr(maker, "save_cover", lambda video, at, dest: kept.append(at))
    hot = {"id": "hot_take_hq", "name": "Hot Take HQ", "type": "clips", "hashtags": ["#podcast"]}
    old = {"format": "spiral", "seed": 1}
    out, meta = maker.make(None, hot, planned=old, campaign="brand-x")
    assert drawn[0]["format"] == "spot" and drawn[0]["campaign"] == "brand-x" and out.name.endswith("_spot")
    assert meta["disclosure"] and meta["ai_label"] and meta["beats"] and kept == [4.6]
    assert "#podcast" not in meta["description"] and "#scamalert" in meta["description"]
    assert "scams" in meta["description"] and not (out / "reel.mp4").exists()
    maker.make(None, hot, planned=drawn[0], campaign="brand-x")
    assert drawn[1]["shape"] == drawn[0]["shape"] and drawn[1]["seed"] == drawn[0]["seed"]
