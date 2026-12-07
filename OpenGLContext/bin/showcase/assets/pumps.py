"""Fuel pumps and the other roadside machines that glow: vending machines and newspaper boxes."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

from OpenGLContext.bin.showcase.assets import kit, materials, textures
from OpenGLContext.bin.showcase.assets.lamps import _hazard_sticker

__all__ = ['gas_pump', 'newspaper_box', 'vending_machine']

materials.image_material('sticker.hazard.pump', _hazard_sticker(), roughness=0.4)


def _display_image() -> Image.Image:
    image = Image.new('RGB', (384, 192), (4, 8, 6))
    draw = ImageDraw.Draw(image)
    mono = textures.font(44, False)
    small = textures.font(22, True)
    draw.rectangle([4, 4, 379, 187], outline=(30, 60, 40), width=2)
    rows = (('TOTAL', '$ 38.42', (255, 190, 60)), ('GALLONS', '10.158', (90, 255, 140)), ('PRICE/GAL', '3.782', (90, 255, 140)))
    for index, (label, value, colour) in enumerate(rows):
        y = 8 + index * 60
        draw.text((14, y + 14), label, font=small, fill=(150, 160, 150))
        draw.text((380 - draw.textlength(value, font=mono) - 14, y + 2), value, font=mono, fill=colour)
    return image


def _header_image() -> Image.Image:
    image = Image.new('RGB', (384, 96), (14, 14, 18))
    draw = ImageDraw.Draw(image)
    bands = (('REGULAR 87', (40, 140, 60)), ('PLUS 89', (230, 150, 30)), ('PREMIUM 93', (200, 30, 40)))
    font = textures.font(26, True)
    for index, (text, colour) in enumerate(bands):
        x = 6 + index * 126
        draw.rounded_rectangle([x, 8, x + 118, 88], radius=8, fill=colour)
        width = draw.textlength(text, font=font)
        draw.text((x + (118 - width) / 2, 32), text, font=font, fill=(255, 255, 255))
    return image


def _keypad_image() -> Image.Image:
    image = Image.new('RGB', (128, 192), (10, 10, 12))
    draw = ImageDraw.Draw(image)
    font = textures.font(22, True)
    draw.rounded_rectangle([8, 8, 120, 60], radius=6, fill=(30, 50, 90))
    draw.text((20, 20), 'CARD', font=font, fill=(200, 220, 255))
    for row in range(4):
        for column in range(3):
            x, y = 12 + column * 36, 76 + row * 28
            draw.rounded_rectangle([x, y, x + 28, y + 22], radius=4, fill=(200, 200, 205))
    return image


def _grades_image() -> Image.Image:
    image = Image.new('RGB', (192, 64), (225, 225, 222))
    draw = ImageDraw.Draw(image)
    font = textures.font(20, True)
    for index, (text, colour) in enumerate((('87', (40, 140, 60)), ('89', (230, 150, 30)), ('93', (200, 30, 40)))):
        x = 6 + index * 62
        draw.rectangle([x, 6, x + 54, 58], fill=colour)
        draw.text((x + 12, 20), text, font=font, fill=(255, 255, 255))
    return image


materials.image_material('screen.pump', _display_image(), emissive=2.6, roughness=0.1)
materials.image_material('screen.header', _header_image(), emissive=3.4, roughness=0.25)
materials.image_material('screen.keypad', _keypad_image(), emissive=0.9, roughness=0.2)
materials.image_material('sticker.grades', _grades_image(), roughness=0.4)


def _rounded_ring(half_x: float, half_z: float, y: float, count: int = 32, exponent: float = 4.0) -> np.ndarray:
    """A superellipse section (a rounded rectangle) in the plane ``y``, ``count`` points."""
    angles = np.linspace(0.0, 2 * math.pi, count, endpoint=False)
    c, s = np.cos(angles), np.sin(angles)
    power = 2.0 / exponent
    x = half_x * np.sign(c) * np.abs(c) ** power
    z = half_z * np.sign(s) * np.abs(s) ** power
    return np.stack([x, np.full(count, y), z], axis=1)


def _housing(stations: list[tuple[float, float, float]]) -> kit.Geometry:
    """A loft of rounded-rectangle sections: ``(y, half_x, half_z)`` for each station."""
    rings = np.stack([_rounded_ring(hx, hz, y) for y, hx, hz in stations])
    return kit.loft(rings, closed=True, repeat=0.6, outward=True, caps='fb')


def _face(builder: kit.Builder, turn: float) -> None:
    """One face of the pump, facing -z when ``turn`` is 0, rotated about y by ``turn``: display, keypad, grade stickers, the nozzle and its hose."""
    spin = (0.0, 1.0, 0.0, turn)

    def put(material: str, geometry: kit.Geometry, at: tuple[float, float, float] = (0, 0, 0), rotation: tuple[float, float, float, float] = (0, 1, 0, 0)) -> None:
        local = kit.trs(at, rotation)
        builder.add(material, geometry, matrix=kit.trs(rotation=spin) @ local)

    front = -0.255
    # the glass of the display, with a bezel, over the lit picture
    put('trim.black', kit.box((0.46, 0.27, 0.03), 0.012, 0.3), (0.0, 1.22, -0.285))
    put('screen.pump', kit.quad(0.4, 0.2), (0.0, 1.225, -0.3025))
    put('glass.dark', kit.quad(0.4, 0.2), (0.0, 1.225, -0.305))
    # keypad and card reader, on the right under the display
    put('trim.black', kit.box((0.17, 0.27, 0.04), 0.012, 0.3), (-0.17, 0.92, front - 0.014))
    put('screen.keypad', kit.quad(0.14, 0.21), (-0.17, 0.92, front - 0.036))
    put('plastic:#2a2d31', kit.box((0.12, 0.035, 0.05), 0.01, 0.3), (-0.17, 0.74, front - 0.02))
    put('steel.brushed', kit.box((0.04, 0.006, 0.03), 0.0, 0.3), (-0.17, 0.74, front - 0.046))
    # grade selector stickers and the hazard notice
    put('sticker.grades', kit.quad(0.2, 0.067), (0.13, 0.98, front - 0.002))
    put('sticker.hazard.pump', kit.quad(0.09, 0.09), (0.13, 0.84, front - 0.002))
    # recessed service door seams on the lower body
    for x in (-0.23, 0.23):
        put('trim.black', kit.box((0.006, 0.55, 0.006), 0.0), (x, 0.4, front - 0.004))
    for y in (0.12, 0.68):
        put('trim.black', kit.box((0.46, 0.006, 0.006), 0.0), (0.0, y, front - 0.004))
    put('steel.brushed', kit.box((0.03, 0.12, 0.012), 0.004), (0.2, 0.4, front - 0.012))
    # the holster on the right (+x) side: a cradle of black plastic, the nozzle hung in it, the hose looping to the body
    holster_x, holster_y = 0.37, 1.03
    put('plastic:#17191c', kit.box((0.1, 0.17, 0.11), 0.02, 0.3), (holster_x, holster_y - 0.02, front + 0.02))
    put('plastic:#17191c', kit.box((0.12, 0.03, 0.14), 0.01, 0.3), (holster_x, holster_y + 0.075, front + 0.02))
    # nozzle: a chrome spout up into the boot, a black body, a trigger guard and the hand grip
    nozzle_at = np.array([holster_x, holster_y + 0.02, front + 0.02])
    put('chrome', kit.bar((0, 0.0, 0), (0.0, 0.34, 0.0), 0.011, 8), tuple(nozzle_at + (0, -0.04, 0)), (0, 1, 0, 0))
    put('plastic:#e6e8ea', kit.bar((0, 0, 0), (0, 0.2, 0), 0.026, 10, end_radius=0.018), tuple(nozzle_at + (0, -0.17, 0)))
    put('plastic:#101214', kit.box((0.04, 0.14, 0.05), 0.012, 0.2), tuple(nozzle_at + (0, -0.27, 0.0)))
    put('plastic:#101214', kit.bar((0, 0, -0.03), (0, -0.08, 0.07), 0.01, 6), tuple(nozzle_at + (0.0, -0.18, 0.0)))
    put('steel.brushed', kit.bar((0, -0.02, 0), (0.0, -0.1, -0.05), 0.006, 6), tuple(nozzle_at + (0.0, -0.22, 0.0)))
    # swivel and hose: from the handle's base out in a slack loop and back into the body's side
    hose = kit.bezier([tuple(nozzle_at + (0.0, -0.36, 0.0)), tuple(nozzle_at + (0.12, -0.55, -0.04)), tuple(nozzle_at + (0.2, -0.95, -0.12)),
                       tuple(nozzle_at + (-0.04, -0.7, -0.2)), (0.31, 0.45, front + 0.12)], 26)
    put('rubber', kit.tube(hose, 0.019, 8, 0.4))
    put('steel.brushed', kit.cylinder(0.03, 0.06, 10), (0.32, 0.47, front + 0.12), (0, 0, 1, math.pi / 2))
    for t in (0.18, 0.5):
        spot = hose[int(t * len(hose))]
        put('steel.brushed', kit.cylinder(0.024, 0.03, 8), tuple(spot), (1, 0, 0, 0.0))


def gas_pump(seed: int = 0, tint: str = '#c9ced3') -> kit.Asset:
    """A two-sided fuel pump 1.65 m tall on a plinth, faces toward -z and +z.

    Each face has a lit display, a keypad and card reader, grade stickers, a hazard notice, service-door seams and a nozzle
    in its holster with a hose that loops into the body.  A header box on top shows the grades, lit.  ``seed`` is
    one of four panel finishes of the head; ``tint`` the sRGB body colour.
    """
    def make() -> kit.Builder:
        builder = kit.Builder('gas_pump')
        accents = ('#d4202a', '#1f5fb4', '#2e9a48', '#e08a10')
        accent = accents[seed % len(accents)]
        builder.add('concrete.dark', kit.box((0.86, 0.14, 0.74), 0.015, 0.5), matrix=kit.trs((0, 0.07, 0)))
        for sx in (-1, 1):
            for sz in (-1, 1):
                builder.add('steel.brushed', kit.cylinder(0.014, 0.04, 6), matrix=kit.trs((sx * 0.36, 0.14, sz * 0.3)))
        stations = [(0.14, 0.31, 0.26), (0.2, 0.32, 0.27), (0.8, 0.32, 0.27), (1.0, 0.31, 0.26), (1.04, 0.35, 0.285), (1.44, 0.35, 0.285), (1.48, 0.32, 0.26)]
        builder.add('paint:' + tint, _housing(stations))
        builder.add('paint:' + accent, kit.box((0.7, 0.045, 0.576), 0.012, 0.4), matrix=kit.trs((0.0, 0.2, 0.0)))
        builder.add('trim.black', _housing([(0.15, 0.322, 0.272), (0.16, 0.325, 0.275), (0.4, 0.325, 0.275), (0.41, 0.322, 0.272)]))
        builder.add('trim.black', kit.box((0.74, 0.04, 0.62), 0.01, 0.4), matrix=kit.trs((0.0, 1.5, 0.0)))
        # header box on top, lit on both faces
        builder.add('paint:#2c2f33', kit.box((0.66, 0.2, 0.5), 0.02, 0.4), matrix=kit.trs((0.0, 1.62, 0.0)))
        for turn in (0.0, math.pi):
            builder.add('screen.header', kit.quad(0.6, 0.15),
                        matrix=kit.trs(rotation=(0, 1, 0, turn)) @ kit.trs((0.0, 1.62, -0.252)))
            builder.add('paint:' + accent, kit.box((0.66, 0.03, 0.52), 0.01, 0.4), matrix=kit.trs((0, 1.735, 0)))
        _face(builder, 0.0)
        _face(builder, math.pi)
        return builder
    return kit.cached(('gas_pump', seed % 4, tint), make).instance()


# --- vending machine and newspaper box ----------------------------------------------------------------------------

def _drinks_image(seed: int = 0) -> Image.Image:
    image = Image.new('RGB', (256, 384), (240, 244, 250))
    draw = ImageDraw.Draw(image)
    rng = np.random.default_rng(seed)
    palette = [(200, 30, 30), (30, 90, 200), (240, 190, 30), (30, 150, 70), (230, 230, 235), (150, 40, 140), (240, 110, 20)]
    for row in range(5):
        y = 12 + row * 72
        draw.rectangle([0, y + 62, 256, y + 70], fill=(150, 156, 165))
        x = 8
        while x < 240:
            colour = palette[int(rng.integers(0, len(palette)))]
            for _ in range(int(rng.integers(2, 5))):
                if x > 236:
                    break
                draw.rounded_rectangle([x, y + 10, x + 26, y + 62], radius=5, fill=colour)
                draw.rectangle([x + 2, y + 28, x + 24, y + 38], fill=(250, 250, 250))
                x += 30
            x += 6
    return image


def _front_panel_image() -> Image.Image:
    image = Image.new('RGB', (128, 384), (18, 20, 24))
    draw = ImageDraw.Draw(image)
    draw.rectangle([10, 10, 118, 70], fill=(20, 90, 50))
    draw.text((20, 24), '1.50', font=textures.font(34), fill=(120, 255, 150))
    for row in range(5):
        for column in range(3):
            x, y = 14 + column * 36, 90 + row * 30
            draw.rounded_rectangle([x, y, x + 28, y + 22], radius=4, fill=(200, 200, 208))
    draw.rounded_rectangle([14, 258, 114, 276], radius=3, fill=(8, 8, 10))
    return image


materials.image_material('screen.vending', _drinks_image(1), emissive=1.6, roughness=0.3)
materials.image_material('screen.vending.panel', _front_panel_image(), emissive=0.5, roughness=0.3)


def vending_machine(accent: str = '#1f5fb4') -> kit.Asset:
    """A lit drinks machine 1.85 m tall: an enamel cabinet, a glass front over a lit rack of cans, a selection panel, a coin slot and a delivery flap.

    A ``PointLight`` named ``'vending'`` stands for the light of its lit window.  Its front is toward -z.
    """
    def make() -> kit.Builder:
        builder = kit.Builder('vending_machine')
        builder.add('paint:' + accent, kit.box((0.95, 1.8, 0.82), 0.03, 0.5), matrix=kit.trs((0, 0.97, 0)))
        builder.add('trim.black', kit.box((0.97, 0.07, 0.84), 0.015, 0.4), matrix=kit.trs((0, 0.035, 0)))
        builder.add('trim.black', kit.box((0.97, 0.05, 0.84), 0.012, 0.4), matrix=kit.trs((0, 1.88, 0)))
        builder.add('screen.vending', kit.quad(0.6, 1.2), matrix=kit.trs((-0.12, 1.12, -0.4)))
        builder.add('glass.clear', kit.quad(0.62, 1.22), matrix=kit.trs((-0.12, 1.12, -0.415)))
        builder.add('steel.brushed', kit.box((0.66, 0.03, 0.03), 0.008), matrix=kit.trs((-0.12, 1.75, -0.41)))
        builder.add('screen.vending.panel', kit.quad(0.22, 1.2), matrix=kit.trs((0.31, 1.12, -0.411)))
        builder.add('trim.black', kit.box((0.44, 0.3, 0.05), 0.012, 0.4), matrix=kit.trs((-0.12, 0.28, -0.4)))
        builder.add('trim.black', kit.box((0.34, 0.2, 0.01), 0.01, 0.4), matrix=kit.trs((-0.12, 0.28, -0.43)))
        builder.add('steel.brushed', kit.box((0.04, 0.12, 0.008), 0.0, 0.4), matrix=kit.trs((0.31, 0.62, -0.416)))
        builder.light('PointLight', 'vending', location=(-0.12, 1.12, -0.7), color=(0.85, 0.92, 1.0), intensity=5.0, radius=9.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(('vending_machine', accent), make).instance()


def _paper_image() -> Image.Image:
    image = Image.new('RGB', (192, 128), (222, 218, 208))
    draw = ImageDraw.Draw(image)
    draw.text((16, 8), 'THE DAILY', font=textures.font(34, True), fill=(20, 20, 20))
    for line in range(8):
        draw.rectangle([14, 56 + line * 8, 14 + 80 + (line * 37) % 90, 60 + line * 8], fill=(90, 90, 90))
    draw.rectangle([120, 56, 178, 112], fill=(120, 120, 130))
    return image


materials.image_material('screen.paper', _paper_image(), roughness=0.8)


def newspaper_box(colour: str = '#2050a0') -> kit.Asset:
    """A coin-operated newspaper box: an enamel pedestal, a body with a sloped glass window over a stack of papers, a handle and a coin slot, its window toward -z."""
    def make() -> kit.Builder:
        builder = kit.Builder('newspaper_box')
        for sx in (-1, 1):
            for sz in (-1, 1):
                builder.add('steel.galvanized.dirty', kit.bar((sx * 0.18, 0.0, sz * 0.15), (sx * 0.18, 0.85, sz * 0.15), 0.025, 8))
        builder.add('steel.galvanized.dirty', kit.box((0.5, 0.025, 0.42), 0.006, 0.5), matrix=kit.trs((0, 0.84, 0)))
        builder.add('enamel:' + colour + ':0.6', kit.box((0.52, 0.56, 0.44), 0.025, 0.5), matrix=kit.trs((0, 1.12, 0)))
        builder.add('enamel:' + colour + ':0.6', kit.box((0.54, 0.05, 0.46), 0.02, 0.5), matrix=kit.trs((0, 1.425, 0)))
        builder.add('screen.paper', kit.quad(0.38, 0.28), matrix=kit.trs((0, 1.22, -0.222)))
        builder.add('glass.clear', kit.quad(0.4, 0.3), matrix=kit.trs((0, 1.22, -0.231)))
        builder.add('chrome', kit.box((0.16, 0.025, 0.03), 0.01), matrix=kit.trs((0, 0.97, -0.235)))
        builder.add('trim.black', kit.box((0.1, 0.07, 0.02), 0.008), matrix=kit.trs((0.14, 0.97, -0.232)))
        builder.add('chrome', kit.box((0.012, 0.045, 0.004), 0.0), matrix=kit.trs((0.14, 0.97, -0.244)))
        return builder
    return kit.cached(('newspaper_box', colour), make).instance()
