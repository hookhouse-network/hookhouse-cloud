"""Documentary graphics, counters and Hindi shaping (fast, no internet)."""
import numpy as np
import pytest

from PIL import Image, ImageDraw

from engine.media.graphics import STYLES, _wrap2, count_frames, text_graphic
from engine.media.shaping import needs_shaping, text_rgba, text_width
from engine.media.fonts import font_file


def test_numbers_count_up_but_dates_and_years_stay_fixed():
    assert count_frames("55 MINERS", 3)[-1] == "55 MINERS" and count_frames("55 MINERS", 3)[0] != "55 MINERS"
    assert count_frames("$1,000,000,000", 2)[-1] == "$1,000,000,000"
    assert set(count_frames("DEC 4, 1872", 3)) == {"DEC 4, 1872"}
    assert set(count_frames("In 1983", 3)) == {"In 1983"}


@pytest.mark.parametrize("style", list(STYLES))
def test_every_style_renders_a_full_frame(tmp_path, style):
    ch = {"id": "x", "language": "hi" if style in ("parchment", "poster") else "en", "style": {"graphics": style}}
    p = text_graphic(ch, "३ पुत्र" if ch["language"] == "hi" else "17/5", "sub line", (540, 960), tmp_path / "g.png")
    import cv2
    img = cv2.imread(str(p))
    assert img.shape == (960, 540, 3) and img.std() > 5


def test_the_widest_line_sets_the_size_not_the_one_with_the_most_letters():
    d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    lines, f = _wrap2(d, "ITS HEAD IS SEE-THROUGH", "Poppins Black", 817, 200, 70, max_h=508)
    assert lines == ["ITS HEAD IS", "SEE-THROUGH"] and max(d.textlength(x, font=f) for x in lines) <= 817


def test_a_long_hook_stays_on_the_card_and_a_counting_number_never_moves_the_lines():
    d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    lines, f = _wrap2(d, "Everyone thought Beckham ruined England", "Poppins Black", 817, 200, 70, max_h=508)
    assert " ".join(lines) == "Everyone thought Beckham ruined England" and f.size > 80 and len(lines) * f.size * 1.05 <= 508
    assert max(d.textlength(x, font=f) for x in lines) <= 817
    laid = [_wrap2(d, x, "Poppins Black", 817, 200, 70, max_h=508) for x in count_frames("$200 MILLION ON A BOARD GAME", 9)]
    assert {([len(x.split()) for x in lines] == [2, 2, 2], f.size) for lines, f in laid} == {(True, laid[0][1].size)}
    assert count_frames("$700,008.50", 2) == ["$612,507.44", "$700,008.50"]


def test_hindi_is_shaped_not_broken():
    path = str(font_file("Mukta ExtraBold"))
    assert needs_shaping("पुत्र") and not needs_shaping("hello")
    joined = text_width("पुत्र", path, 80)
    apart = sum(text_width(ch, path, 80) for ch in "पुत्र")      # the conjunct must be narrower than loose letters
    assert 0 < joined < apart
    img = text_rgba("पुत्र", path, 80, stroke=4)
    assert img.shape[2] == 4 and img[..., 3].max() == 255


def test_graphic_shots_never_crop_the_card(tmp_path):
    import cv2
    from engine.media import compose
    img = np.zeros((960, 540, 3), np.uint8)
    img[:, :8] = 255                                            # a white border at the very left edge
    path = tmp_path / "card.png"
    cv2.imwrite(str(path), img)
    look = compose.Look(size=(540, 960), grain=0.0, vignette=0.0)
    shot = compose.Shot(0.0, 2.0, "image", path, "push_in", "graphic", "cut")
    r = compose.ShotRenderer(shot, look, compose.Grader(look))
    first = r.frame(0.0)
    assert first.shape == (960, 540, 3) and first[:, :4].mean() > 120   # the edge is still visible at the start


def test_an_underwater_animal_swims_and_a_wreck_stays_stiff():
    import numpy as np
    from engine.media import anime_motion
    from engine.media.parallax import Parallax
    pick = anime_motion.pick
    assert pick("the squid stretches its arms", "sea") == "sea+arms" and pick("a fish glows in the dark", "sea") == "sea"
    assert pick("the wreck on the ocean floor", "sea") == "sea+rigid" and pick("a jar in a laboratory", "sea") == ""
    depth = np.full((960, 540), 0.1, np.float32)
    depth[200:420, 170:370] = depth[420:740, 255:285] = depth[820:] = 0.9
    step = {}
    for fx in ("sea+arms", "sea+rigid"):
        m = anime_motion.AnimeMotion(fx, (540, 960), 1)
        px = Parallax(np.full((960, 540, 3), 40, np.uint8), (540, 960), "pan_right", depth=depth, motion=m)
        out = m.draw(px.frame(0.0, 0.0), px.near, 0.0)
        assert out.shape == (960, 540, 3) and out.max() > 60
        way = np.array([m.offsets(px.gx, px.gy, px.near, t)[0] for t in np.arange(0, 2, 0.1)])
        step[fx] = np.abs(np.diff(way, axis=0)).max(axis=0)
    arm, body, floor = (375, 135), (145, 135), (465, 135)
    assert step["sea+arms"][arm] > 2 and step["sea+arms"][arm] > 4 * step["sea+arms"][body]
    assert step["sea+arms"][floor] < 0.3 and step["sea+rigid"][arm] < 0.3


def test_anime_drawings_move_and_only_fire_flickers():
    import numpy as np
    from engine.media import anime_motion
    from engine.media.parallax import Parallax
    assert anime_motion.pick("the army charges as torches burn") == "embers+action"
    assert anime_motion.pick("मूसलाधार बारिश में") == "rain" and anime_motion.pick("a quiet study") == "motes"
    img = np.full((960, 540, 3), 40, np.uint8)
    img[100:260, 200:260] = (120, 220, 255)
    img[700:760, 100:400] = (120, 220, 255)
    depth = np.full((960, 540), 0.2, np.float32)
    m = anime_motion.AnimeMotion("embers", (540, 960), 1)
    px = Parallax(img, (540, 960), "pan_right", depth=depth, motion=m)
    out = m.draw(px.frame(0.0, 0.0), px.near, 0.0)
    assert out.shape == (960, 540, 3) and m.hot[90, 115] > 0.5 and m.hot[365, 125] < 0.05
    dx, _ = m.offsets(px.gx, px.gy, px.near, 0.13)
    assert abs(dx[90, 115]) > 0.3 and abs(dx[365, 125]) < 0.1
