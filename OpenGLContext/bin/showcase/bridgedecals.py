"""Pictures stuck or sprayed on the bridge scene's concrete: spray-painted tags, pasted posters and a street's shop signs.  NumPy and Pillow, no GL.

Each picture is an RGBA image whose alpha is the paint or the paper, so a decal is a card cut out by its alpha and laid over a
wall a few millimetres proud of it.  The same ``seed`` draws the same picture.
"""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

__all__ = ['TAGS', 'flotsam', 'graffiti', 'poster', 'sign_board', 'wake']

#: The words tags are made of.
TAGS = ('KLEO', 'ZED', 'MOTH', 'RIOT', 'SKAT', 'NOVA', 'ORCA', 'JINX', 'FLUX', 'DUSK', 'VEX', 'TOMS')
_FONTS = ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/open-sans/OpenSans-ExtraBold.ttf',
          '/usr/share/fonts/truetype/open-sans/OpenSans-Bold.ttf', 'DejaVuSans-Bold.ttf', 'arialbd.ttf')
#: Fill and outline colours of a tag, in sRGB.
_PALETTES = (((255, 60, 150), (20, 20, 40)), ((255, 205, 30), (40, 20, 60)), ((40, 210, 230), (15, 30, 70)), ((140, 230, 60), (20, 50, 30)),
             ((250, 250, 245), (200, 40, 60)), ((255, 120, 30), (30, 30, 30)))


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _spray(alpha: np.ndarray, rng: np.random.Generator, softness: float = 1.8) -> np.ndarray:
    """``alpha`` with the grain of a spray can: a soft edge broken by speckle, and a thin overspray beyond it."""
    image = Image.fromarray((np.clip(alpha, 0, 1) * 255).astype('u1'))
    soft = np.asarray(image.filter(ImageFilter.GaussianBlur(softness)), 'f4') / 255.0
    wide = np.asarray(image.filter(ImageFilter.GaussianBlur(softness * 4.0)), 'f4') / 255.0
    speckle = rng.random(alpha.shape).astype('f4')
    return np.clip(soft * 1.4 - 0.2 * speckle + 0.35 * wide * (speckle > 0.8), 0.0, 1.0)


def graffiti(seed: int = 0, size: tuple[int, int] = (1024, 512), word: str | None = None) -> Image.Image:
    """A tag, ``size`` (width, height) pixels: a word in fat letters with a dark outline, a highlight on the upper left of each letter, a drop shadow, and
    drips running from the lower edges, over a transparent ground.  ``word`` defaults to one of :data:`TAGS` chosen by ``seed``."""
    rng = np.random.default_rng(seed)
    text = word or TAGS[int(rng.integers(len(TAGS)))]
    fill, outline = _PALETTES[int(rng.integers(len(_PALETTES)))]
    width, height = size
    face = _font(int(height * 0.62))
    layer = Image.new('L', size, 0)
    draw = ImageDraw.Draw(layer)
    box = draw.textbbox((0, 0), text, font=face, stroke_width=int(height * 0.04))
    left = (width - (box[2] - box[0])) // 2 - box[0]
    top = int(height * 0.12) - box[1]
    stroke = max(3, int(height * 0.035))
    draw.text((left, top), text, font=face, fill=255, stroke_width=stroke)
    body = np.asarray(layer, 'f4') / 255.0
    interior = Image.new('L', size, 0)
    ImageDraw.Draw(interior).text((left, top), text, font=face, fill=255)
    interior_mask = np.asarray(interior, 'f4') / 255.0
    # a highlight: the interior's top-left edge, from the interior moved down and right and taken away from itself
    shifted = np.roll(np.roll(interior_mask, int(height * 0.022), axis=0), int(height * 0.022), axis=1)
    highlight = np.clip(interior_mask - shifted, 0.0, 1.0)
    shadow = np.roll(np.roll(body, int(height * 0.03), axis=0), int(height * 0.025), axis=1)
    # drips: from the bottom edge of the letters, a line of the fill colour with a bead at its end
    drips = Image.new('L', size, 0)
    drip = ImageDraw.Draw(drips)
    columns = np.nonzero(interior_mask.max(axis=0) > 0.5)[0]
    for x in rng.choice(columns, size=min(len(columns), 7), replace=False):
        rows = np.nonzero(interior_mask[:, x] > 0.5)[0]
        y0 = int(rows.max())
        run = int(rng.uniform(0.08, 0.28) * height)
        w = max(2, int(height * rng.uniform(0.008, 0.016)))
        drip.line((x, y0 - 2, x, y0 + run), fill=255, width=w)
        drip.ellipse((x - w, y0 + run - w, x + w, y0 + run + w), fill=255)
    drip_mask = np.asarray(drips, 'f4') / 255.0
    paint = np.maximum(interior_mask, drip_mask)
    rgb = np.zeros(size[::-1] + (3,), 'f4')
    rgb[:] = np.asarray(outline, 'f4') / 255.0
    rgb = np.where(paint[..., None] > 0.5, np.asarray(fill, 'f4') / 255.0, rgb)
    rgb = rgb + 0.35 * highlight[..., None]
    alpha = np.maximum(np.maximum(body, shadow * 0.0), drip_mask)
    alpha = _spray(alpha, rng)
    # a few stray marks around it: a crown, a stroke, a dot
    out = np.concatenate([np.clip(rgb, 0, 1), alpha[..., None]], axis=-1)
    return Image.fromarray((out * 255).astype('u1'), 'RGBA')


def _lines(draw: ImageDraw.ImageDraw, rng: np.random.Generator, box: tuple[int, int, int, int], face: ImageFont.FreeTypeFont | ImageFont.ImageFont,
           lines: Sequence[str], colour: tuple[int, int, int]) -> None:
    x0, y0, x1, y1 = box
    row = (y1 - y0) / max(1, len(lines))
    for index, text in enumerate(lines):
        draw.text(((x0 + x1) / 2, y0 + (index + 0.5) * row), text, font=face, fill=colour, anchor='mm')


_WORDS = (('LIVE', 'CANAL', 'FEST'), ('SALE', '50%', 'OFF'), ('DJ', 'NIGHT', 'FRI 9PM'), ('CIRCUS', 'IN TOWN', 'ALL WEEK'), ('OPEN', 'MIC', 'THURS'),
          ('VOTE', 'NOW', 'MAY 14'), ('DERBY', 'SAT', '3PM'), ('JAZZ', 'ON THE', 'WATER'))


def poster(seed: int = 0, size: tuple[int, int] = (512, 768)) -> Image.Image:
    """A pasted paper poster, ``size`` (width, height) pixels: a coloured ground with a band and headline lines, creased, with a torn lower edge and a
    corner lifted, transparent outside the paper."""
    rng = np.random.default_rng(seed)
    width, height = size
    grounds = ((235, 225, 190), (30, 60, 110), (200, 40, 50), (240, 240, 235), (20, 20, 25), (60, 130, 90))
    inks = ((200, 40, 50), (250, 220, 90), (250, 250, 245), (20, 30, 60), (250, 200, 40), (250, 245, 230))
    ground = grounds[int(rng.integers(len(grounds)))]
    ink = inks[int(rng.integers(len(inks)))]
    image = Image.new('RGB', size, ground)
    draw = ImageDraw.Draw(image)
    band = ink
    draw.rectangle((0, int(height * 0.06), width, int(height * 0.06) + int(height * 0.1)), fill=band)
    draw.ellipse((width * 0.15, height * 0.45, width * 0.85, height * 0.45 + width * 0.7), fill=ink if rng.random() < 0.5 else tuple(255 - v for v in ground))
    words = _WORDS[int(rng.integers(len(_WORDS)))]
    head = _font(int(height * 0.13))
    _lines(draw, rng, (0, int(height * 0.04), width, int(height * 0.19)), head, (words[0],), ground)
    _lines(draw, rng, (0, int(height * 0.58), width, int(height * 0.86)), _font(int(height * 0.1)), words[1:], ground)
    arr = np.asarray(image, 'f4') / 255.0
    # creases and the paper's wrinkle: soft diagonal shading, and the glue's dull sheen
    ys, xs = np.mgrid[0:height, 0:width].astype('f4')
    fold = np.zeros((height, width), 'f4')
    for _ in range(3):
        angle, offset = rng.uniform(0.0, math.pi), rng.uniform(0.2, 0.8) * (width + height)
        along = xs * math.cos(angle) + ys * math.sin(angle)
        fold += 0.08 * np.exp(-(((along - offset) % (0.5 * width + 40)) / 3.0) ** 2) * rng.choice([-1.0, 1.0])
    noise = np.asarray(Image.fromarray((rng.random((height // 8 + 1, width // 8 + 1)) * 255).astype('u1')).resize((width, height), Image.Resampling.BICUBIC), 'f4') / 255.0
    arr = np.clip(arr * (0.86 + 0.2 * noise[..., None] + fold[..., None]), 0, 1)
    # the paper's outline: a torn lower edge, one lifted corner cut away, and a margin of crumpled edge
    alpha = np.ones((height, width), 'f4')
    tear = height - (rng.random(width // 6 + 2) * height * 0.07)
    tear_line = np.interp(np.arange(width), np.linspace(0, width, len(tear)), tear)
    alpha[ys > tear_line[None, :]] = 0.0
    corner = int(width * rng.uniform(0.12, 0.25))
    for yy in range(corner):
        alpha[yy, : max(0, corner - yy)] = 0.0
    alpha[:2] = 0.0
    alpha[:, :2] = 0.0
    alpha[:, -2:] = 0.0
    out = np.concatenate([arr, alpha[..., None]], axis=-1)
    return Image.fromarray((out * 255).astype('u1'), 'RGBA')


def sign_board(text: str, size: tuple[int, int] = (512, 128), ground: tuple[int, int, int] = (24, 60, 52), ink: tuple[int, int, int] = (235, 215, 160),
               seed: int = 0) -> Image.Image:
    """A shop's fascia board of ``size`` (width, height) pixels: ``text`` in capitals centred on a painted ground with a ruled border, a little weathered."""
    rng = np.random.default_rng(seed)
    width, height = size
    image = Image.new('RGB', size, ground)
    draw = ImageDraw.Draw(image)
    draw.rectangle((4, 4, width - 5, height - 5), outline=ink, width=max(2, height // 24))
    face = _font(int(height * 0.5))
    size_px = int(height * 0.5)
    while face.getlength(text.upper()) > width * 0.86 and size_px > 8:
        size_px -= 3
        face = _font(size_px)
    draw.text((width / 2, height / 2), text.upper(), font=face, fill=ink, anchor='mm')
    arr = np.asarray(image, 'f4') / 255.0
    wear = np.asarray(Image.fromarray((rng.random((height // 4 + 1, width // 4 + 1)) * 255).astype('u1')).resize(size, Image.Resampling.BICUBIC), 'f4') / 255.0
    arr = arr * (0.82 + 0.25 * wear[..., None])
    return Image.fromarray((np.clip(arr, 0, 1) * 255).astype('u1'), 'RGB')


def wake(seed: int = 0, size: tuple[int, int] = (256, 512)) -> Image.Image:
    """A boat's wake of foam, ``size`` (width, height) pixels, for a strip whose u runs across the V and v away from the boat: bubbles along the two arms and in a
    churned band down the middle, fading with distance and broken up, over a transparent ground."""
    rng = np.random.default_rng(seed)
    width, height = size
    v = np.linspace(0.0, 1.0, height)[:, None]
    u = np.linspace(-1.0, 1.0, width)[None, :]
    noise = np.zeros((height, width), np.float32)
    for cells, weight in ((8, 0.5), (24, 0.3), (64, 0.2)):
        grid = rng.random((cells, cells)).astype('f4')
        noise += weight * np.asarray(Image.fromarray(grid, 'F').resize((width, height), Image.Resampling.BICUBIC), 'f4')
    arm = np.exp(-((np.abs(u) - (0.55 + 0.4 * v)) / 0.09) ** 2)
    core = np.exp(-(u / 0.22) ** 2) * (1.0 - v) ** 0.5
    foam = np.clip((arm * 0.9 + core) * (1.0 - v) ** 0.7, 0.0, 1.0)
    alpha = np.clip((foam * (0.4 + 1.2 * noise) - 0.25) * 3.0, 0.0, 1.0)
    rgb = np.broadcast_to(np.array([228, 230, 222], 'f4'), (height, width, 3)) * (0.82 + 0.25 * noise[..., None])
    out = np.concatenate([np.clip(rgb, 0, 255), alpha[..., None] * 255.0], axis=-1)
    return Image.fromarray(out.astype('u1'), 'RGBA')


def flotsam(seed: int = 0, size: tuple[int, int] = (1024, 256)) -> Image.Image:
    """What a current leaves against a wall, ``size`` (width, height) pixels: leaves, twigs, pale lumps of foam, flecks of plastic and a bottle or two, densest along the
    bottom edge (the wall's side) and thinning to the top, over a transparent ground."""
    rng = np.random.default_rng(seed)
    big = (size[0] * 2, size[1] * 2)
    image = Image.new('RGBA', big, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    width, height = big
    count = int(width * height / 2600)
    leaves = ((92, 66, 28), (120, 96, 36), (70, 78, 34), (136, 110, 50), (60, 44, 24), (150, 120, 44))
    for _ in range(count):
        x = rng.uniform(0, width)
        y = height * (1.0 - rng.random() ** 3.5)
        kind = rng.random()
        if kind < 0.6:
            length, breadth = rng.uniform(10, 30), rng.uniform(4, 11)
            angle = rng.uniform(0, math.pi)
            c, s = math.cos(angle), math.sin(angle)
            points = [(x + c * length * t - s * breadth * math.sin(math.pi * t) * side, y + s * length * t + c * breadth * math.sin(math.pi * t) * side)
                      for side in (-1, 1) for t in (np.linspace(0, 1, 6) if side < 0 else np.linspace(1, 0, 6))]
            tone = rng.uniform(0.8, 1.15)
            colour = tuple(int(min(255, v * tone)) for v in leaves[int(rng.integers(len(leaves)))])
            draw.polygon(points, fill=(*colour, 255))
        elif kind < 0.75:
            length = rng.uniform(20, 60)
            angle = rng.uniform(0, math.pi)
            draw.line((x, y, x + math.cos(angle) * length, y + math.sin(angle) * length), fill=(70, 52, 34, 255), width=int(rng.integers(2, 4)))
        elif kind < 0.93:
            radius = rng.uniform(4, 14)
            for _ in range(5):
                ox, oy = rng.normal(0, radius * 0.6), rng.normal(0, radius * 0.4)
                r = radius * rng.uniform(0.3, 0.7)
                shade = int(rng.integers(150, 205))
                draw.ellipse((x + ox - r, y + oy - r, x + ox + r, y + oy + r), fill=(shade, shade - 4, shade - 14, 255))
        elif kind < 0.99:
            w, h = rng.uniform(8, 22), rng.uniform(6, 16)
            colour = ((220, 220, 224), (60, 110, 190), (190, 60, 50), (60, 160, 90), (230, 200, 60))[int(rng.integers(5))]
            draw.rectangle((x, y, x + w, y + h), fill=(*colour, 255))
        else:
            draw.ellipse((x, y, x + 46, y + 14), fill=(168, 196, 176, 255))
            draw.rectangle((x + 44, y + 3, x + 54, y + 11), fill=(190, 40, 40, 255))
    return image.resize(size, Image.Resampling.LANCZOS)
