"""4 Dec: a toddler pose cost ~2.4 s (a dozen full-canvas gradient layers + a full-canvas blur per pose, and almost
every frame of a kids episode needs a new pose: the 153 s Bloop episode took hours). Each glossy ball is now drawn
over its own box and the cheeks are blurred only around the cheeks; the picture must stay exactly the same."""
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from engine.media import toddler as td


def _full_canvas_ball(size, box, colour, light=(0.35, 0.3)):
    """The drawing as it was before 4 Dec (one layer the size of the whole canvas)."""
    w, h = size
    x0, y0, x1, y1 = box
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, max(1.0, (x1 - x0) / 2), max(1.0, (y1 - y0) / 2)
    d = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
    lx, ly = x0 + (x1 - x0) * light[0], y0 + (y1 - y0) * light[1]
    g = np.clip(np.sqrt(((xx - lx) / (rx * 1.6)) ** 2 + ((yy - ly) / (ry * 1.6)) ** 2), 0, 1)
    hi, lo = np.array(td._shade(colour, 0.35), np.float32), np.array(td._shade(colour, -0.22), np.float32)
    rgb = hi * (1 - g[..., None]) + lo * g[..., None]
    alpha = np.clip((1.0 - d) * max(rx, ry) * 0.9, 0, 1) * 255
    return Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA")


def _canvas(seed):
    rnd = random.Random(seed)
    img = Image.new("RGBA", (320, 240), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for _ in range(6):                                       # something already drawn underneath
        x, y = rnd.uniform(0, 300), rnd.uniform(0, 220)
        d.ellipse([x, y, x + rnd.uniform(5, 90), y + rnd.uniform(5, 90)],
                  fill=(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256), rnd.randrange(80, 256)))
    return img


def test_a_ball_drawn_in_its_box_matches_the_full_canvas_drawing():
    rnd = random.Random(4)
    boxes = [(10.3, 12.7, 80.9, 66.1), (-30.5, -20.2, 40.4, 35.6), (290.2, 200.8, 360.1, 290.3),   # off the edges
             (100.0, 100.0, 100.4, 100.4), (400.0, 10.0, 450.0, 60.0)]                             # tiny; off canvas
    boxes += [(x, y, x + rnd.uniform(1, 200), y + rnd.uniform(1, 200))
              for x, y in ((rnd.uniform(-60, 300), rnd.uniform(-60, 220)) for _ in range(25))]
    for k, box in enumerate(boxes):
        colour, light = (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)), (rnd.random(), rnd.random())
        want, got = _canvas(k), _canvas(k)
        want.alpha_composite(_full_canvas_ball(want.size, box, colour, light))
        td._put_ball(got, box, colour, light)
        assert np.array_equal(np.array(want), np.array(got)), box


def test_cheeks_blurred_in_their_box_match_the_full_canvas_blur():
    for k, (box, radius) in enumerate([((60, 100, 200, 140), 16.4), ((-10, 2, 90, 30), 6.0), ((250, 200, 330, 245), 9.5)]):
        layer = Image.new("RGBA", (320, 240), (0, 0, 0, 0))
        ImageDraw.Draw(layer).ellipse([box[0] + 5, box[1] + 3, box[2] - 5, box[3] - 3], fill=(255, 120, 130, 110))
        want, got = _canvas(k), _canvas(k)
        want.alpha_composite(layer.filter(ImageFilter.GaussianBlur(radius)))
        td._blur_into(got, layer, radius, box)
        assert np.array_equal(np.array(want), np.array(got)), box


def test_the_full_size_ball_layer_keeps_its_old_meaning():
    box, colour = (20.5, 30.5, 140.2, 120.8), (255, 123, 172)
    a = np.array(td._ball((200, 160), box, colour))
    b = np.array(_full_canvas_ball((200, 160), box, colour))
    assert np.array_equal(a[..., 3], b[..., 3])                       # same coverage
    seen = a[..., 3] > 0
    assert np.array_equal(a[seen], b[seen])                           # same colour wherever it shows
