"""A shop front with a lit interior seen through its window."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

from OpenGLContext.bin.showcase.assets import kit, materials, signs

__all__ = ['shop_window']


def _goods_image(seed: int = 0) -> Image.Image:
    """Shelves of packaged goods: rows of coloured boxes and bottles."""
    image = Image.new('RGB', (512, 256), (30, 30, 34))
    draw = ImageDraw.Draw(image)
    rng = np.random.default_rng(seed)
    palette = [(220, 40, 40), (40, 100, 220), (240, 200, 40), (50, 170, 80), (235, 235, 240), (200, 80, 160), (240, 130, 30), (60, 60, 70)]
    for row in range(5):
        y = 8 + row * 50
        draw.rectangle([0, y + 40, 512, y + 48], fill=(190, 190, 195))
        x = 4
        while x < 505:
            colour = palette[int(rng.integers(0, len(palette)))]
            w = int(rng.integers(14, 34))
            h = int(rng.integers(26, 40))
            if rng.random() < 0.4:
                draw.rounded_rectangle([x, y + 40 - h - 4, x + w // 2 + 8, y + 40], radius=5, fill=colour)
                draw.rectangle([x + 3, y + 40 - h // 2, x + w // 2 + 5, y + 40 - h // 3], fill=(250, 250, 250))
            else:
                draw.rectangle([x, y + 40 - h, x + w, y + 40], fill=colour)
                draw.rectangle([x + 2, y + 40 - h + 6, x + w - 2, y + 40 - h + 12], fill=(250, 250, 245))
            x += w + 4
    return image


materials.image_material('shelf.goods', _goods_image(3), emissive=0.9, roughness=0.5)


def shop_window(width: float = 4.0, height: float = 2.6, lit: bool = True) -> kit.Asset:
    """A shop front ``width`` by ``height`` metres facing -z: piers, a lintel and a riser round a glass window onto a lit interior 3.2 m deep with shelves of goods, a counter and a till, a ceiling of light panels and a neon sign.

    With ``lit`` true the ceiling panels and the sign are emissive and a ``PointLight`` named ``'interior'`` stands for the room's light; unlit, the panels are dark and there is no light.
    """
    key = ('shop_window', round(float(width), 2), round(float(height), 2), bool(lit))

    def make() -> kit.Builder:
        builder = kit.Builder('shop_window')
        depth = 3.2
        wall = 0.25
        pier = 0.45
        riser = 0.55
        lintel = 0.5
        ceiling = height - lintel + 0.02
        builder.add('concrete', kit.box((pier, height, wall), 0.0, 0.5), matrix=kit.trs((-width / 2 + pier / 2, height / 2.0, 0)))
        builder.add('concrete', kit.box((pier, height, wall), 0.0, 0.5), matrix=kit.trs((width / 2 - pier / 2, height / 2.0, 0)))
        builder.add('concrete', kit.box((width - 2 * pier, lintel, wall), 0.0, 0.5), matrix=kit.trs((0, height - lintel / 2, 0)))
        builder.add('concrete.dark', kit.box((width - 2 * pier, riser, wall), 0.0, 0.5), matrix=kit.trs((0, riser / 2.0, 0)))
        frame = 'aluminium'
        opening = width - 2 * pier
        glass_h = height - lintel - riser
        for x in (-opening / 2, 0.0, opening / 2):
            builder.add(frame, kit.box((0.06, glass_h, 0.07), 0.01, 0.3), matrix=kit.trs((x, riser + glass_h / 2.0, -0.02)))
        for y in (riser, height - lintel):
            builder.add(frame, kit.box((opening, 0.06, 0.07), 0.01, 0.3), matrix=kit.trs((0, y, -0.02)))
        builder.add('glass.shop', kit.quad(opening, glass_h), matrix=kit.trs((0, riser + glass_h / 2.0, -0.03)))
        # the room: floor, walls, ceiling
        builder.add('concrete', kit.box((width - 2 * pier + 0.1, 0.05, depth), 0.0, 0.8, faces='yY'), matrix=kit.trs((0, 0.025, depth / 2)))
        builder.add('plastic:#c8c4b8', kit.box((width - 2 * pier + 0.1, ceiling, 0.05), 0.0, 0.8, faces='zZ'), matrix=kit.trs((0, ceiling / 2.0, depth)))
        for sx in (-1, 1):
            builder.add('plastic:#c8c4b8', kit.box((0.05, ceiling, depth), 0.0, 0.8, faces='xX'), matrix=kit.trs((sx * (opening / 2 + 0.05), ceiling / 2.0, depth / 2)))
        builder.add('plastic:#d8d4ca', kit.box((width - 2 * pier + 0.1, 0.05, depth), 0.0, 0.8, faces='yY'), matrix=kit.trs((0, ceiling, depth / 2)))
        # shelves of goods along the back and one side, and a counter with a till
        builder.add('shelf.goods', kit.quad(opening - 0.2, 1.9), matrix=kit.trs((0, 1.05, depth - 0.03)))
        builder.add('steel.brushed', kit.box((opening - 0.2, 0.05, 0.4), 0.01, 0.3), matrix=kit.trs((0, 1.98, depth - 0.2)))
        builder.add('enamel:#e8e4d8:0.3', kit.box((1.6, 0.95, 0.6), 0.02, 0.3), matrix=kit.trs((opening / 2 - 1.0, 0.475, 1.9)))
        builder.add('wood.bench', kit.box((1.7, 0.05, 0.7), 0.01, 0.3), matrix=kit.trs((opening / 2 - 1.0, 0.975, 1.9)))
        builder.add('plastic:#2a2d31', kit.box((0.35, 0.28, 0.3), 0.03, 0.3), matrix=kit.trs((opening / 2 - 1.5, 1.16, 1.9)))
        builder.add('screen.keypad', kit.quad(0.14, 0.2), matrix=kit.trs((opening / 2 - 1.5, 1.2, 1.75), (0, 1, 0, math.pi * 0 )) @ kit.trs(rotation=(1, 0, 0, 0.5)))
        for sx in (-1, 1):
            builder.add('shelf.goods', kit.quad(depth * 0.6, 1.7), matrix=kit.trs((sx * (opening / 2 - 0.02), 1.0, depth * 0.45), (0, 1, 0, sx * math.pi / 2)))
        tube = 'emit:#f4f8ff:%s' % ('3.5' if lit else '0.0')
        for k in range(3):
            builder.add(tube, kit.box((opening * 0.7, 0.02, 0.14), 0.0, 0.3), matrix=kit.trs((0, ceiling - 0.03, 0.8 + k * 0.9)))
            builder.add('steel.brushed', kit.box((opening * 0.72, 0.03, 0.2), 0.005, 0.3), matrix=kit.trs((0, ceiling - 0.012, 0.8 + k * 0.9)))
        sign = 'neon:#33e0ff:%s' % ('9' if lit else '0.0')
        paths, line = signs.glyph_paths('OPEN', 0.2)
        for outline in paths:
            points = [(line / 2.0 - float(x), 1.75 + float(y), 0.5) for x, y in outline]
            builder.add(sign, kit.tube(np.asarray(points + [points[0]]), 0.005, 5, 0.2, caps=False))
        if lit:
            builder.light('PointLight', 'interior', location=(0.0, ceiling - 0.3, 1.2), color=(0.95, 0.97, 1.0), intensity=9.0, radius=9.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(key, make).instance()
