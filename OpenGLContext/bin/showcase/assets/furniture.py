"""Street furniture and clutter: bins, cones, tyres, bollards, benches, shelters, hydrants, rooftop units, road signs, dumpsters, pallets."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

from OpenGLContext.bin.showcase.assets import kit, materials, textures, wheels

__all__ = [
    'air_conditioner_unit', 'bench', 'bollard', 'bus_shelter', 'dumpster', 'fire_hydrant', 'pallet_stack', 'road_sign', 'traffic_cone', 'trash_can',
    'tyre_stack',
]


def trash_can() -> kit.Asset:
    """A street litter bin: a cylinder of vertical galvanised slats between two rings on a foot, a domed lid with a round opening, and a bag and litter showing at the opening."""
    def make() -> kit.Builder:
        builder = kit.Builder('trash_can')
        r, h = 0.23, 0.92
        builder.add('steel.galvanized.dirty', kit.cylinder(r + 0.015, 0.05, 20, repeat=0.3, y0=0.12))
        builder.add('steel.galvanized.dirty', kit.cylinder(r + 0.015, 0.05, 20, repeat=0.3, y0=h - 0.2))
        builder.add('steel.galvanized.dirty', kit.cylinder(0.2, 0.12, 16, 0.24, 0.3, True, y0=0.0, bevel=0.01))
        for k in range(28):
            a = 2 * math.pi * k / 28
            builder.add('steel.galvanized', kit.box((0.026, h - 0.34, 0.008), 0.0, 0.2), matrix=kit.trs((math.cos(a) * r, 0.12 + (h - 0.34) / 2.0 + 0.05, math.sin(a) * r), (0, 1, 0, -a + math.pi / 2)))
        builder.add('steel.galvanized.dirty', kit.revolve([(r + 0.04, h - 0.2), (r + 0.04, h - 0.02), (0.13, h + 0.1), (0.13, h + 0.07)], 20, 0.3, sharp=[]))
        builder.add('trim.black', kit.cylinder(0.12, 0.16, 14, 0.11, 0.3, False, y0=h - 0.12))
        rng = np.random.default_rng(5)
        for _ in range(6):
            a = rng.random() * 6.28
            builder.add('plastic:#d6d6cc', kit.sphere((0.04, 0.03, 0.04), 6), matrix=kit.trs((math.cos(a) * 0.07, h + 0.05 + rng.random() * 0.02, math.sin(a) * 0.07)))
        return builder
    return kit.cached('trash_can', make).instance()


def _retro() -> materials.PhysicalMaterial:
    material = materials.PhysicalMaterial(baseColor=(0.8, 0.8, 0.78), metallic=0.0, roughness=0.3)
    material.retroreflection = 0.6
    return material


materials.register('reflective.white', _retro)


def traffic_cone() -> kit.Asset:
    """A 70 cm road cone: an orange hollow cone with two reflective bands on a square rubber base."""
    def make() -> kit.Builder:
        builder = kit.Builder('traffic_cone')
        builder.add('rubber', kit.box((0.4, 0.035, 0.4), 0.012, 0.3), matrix=kit.trs((0, 0.0175, 0)))
        orange = 'plastic:#ff5a06'
        builder.add(orange, kit.revolve([(0.0, 0.7), (0.035, 0.7), (0.07, 0.62), (0.13, 0.38), (0.165, 0.035), (0.0, 0.035)], 20, 0.3, sharp=[]))
        builder.add('reflective.white', kit.cylinder(0.14, 0.09, 20, 0.12, 0.3, False, y0=0.36))
        builder.add('reflective.white', kit.cylinder(0.108, 0.07, 20, 0.09, 0.3, False, y0=0.5))
        return builder
    return kit.cached('traffic_cone', make).instance()


def tyre_stack(n: int = 4) -> kit.Asset:
    """``n`` tyres lying on one another, each turned a little, from the tyre of a car wheel."""
    count = max(1, int(n))

    def make() -> kit.Builder:
        builder = kit.Builder('tyre_stack')
        tread, walls = wheels.tyre(0.31, 0.2, 0.2, 40)
        up = kit.trs(rotation=(0, 0, 1, math.pi / 2))
        rng = np.random.default_rng(count)
        for k in range(count):
            place = kit.trs((rng.normal() * 0.012, 0.1 + 0.2 * k, rng.normal() * 0.012), (0, 1, 0, rng.random() * 6.28)) @ up
            builder.add('rubber', tread, matrix=place)
            builder.add('tyre.sidewall', walls, matrix=place)
        return builder
    return kit.cached(('tyre_stack', count), make).instance()


def bollard() -> kit.Asset:
    """A steel bollard 0.9 m tall in a concrete collar: a yellow pipe with a domed cap and a reflective band, worn and scuffed."""
    def make() -> kit.Builder:
        builder = kit.Builder('bollard')
        builder.add('concrete', kit.cylinder(0.17, 0.08, 18, 0.16, 0.5, True, y0=0.0, bevel=0.01))
        builder.add('enamel:#e8c01c:0.8', kit.cylinder(0.075, 0.82, 16, 0.075, 0.4, False, y0=0.06))
        builder.add('enamel:#e8c01c:0.8', kit.revolve([(0.075, 0.88), (0.075, 0.9), (0.045, 0.925), (0.0, 0.93)], 16, 0.3, sharp=[]))
        builder.add('reflective.white', kit.cylinder(0.078, 0.07, 16, 0.078, 0.2, False, y0=0.72))
        builder.add('reflective.white', kit.cylinder(0.078, 0.07, 16, 0.078, 0.2, False, y0=0.55))
        return builder
    return kit.cached('bollard', make).instance()


def bench() -> kit.Asset:
    """A park bench 1.8 m long: four seat slats and three back slats of weathered wood on cast-iron style ends with armrests."""
    def make() -> kit.Builder:
        builder = kit.Builder('bench')
        length = 1.8
        for k in range(4):
            builder.add('wood.bench', kit.box((length, 0.035, 0.085), 0.008, 0.3), matrix=kit.trs((0, 0.44, -0.2 + k * 0.1)))
        for k in range(3):
            builder.add('wood.bench', kit.box((length, 0.1, 0.03), 0.008, 0.3), matrix=kit.trs((0, 0.62 + k * 0.12, 0.2 - 0.02 * k), (1, 0, 0, -0.18)))
        for sx in (-1, 1):
            x = sx * (length / 2.0 - 0.1)
            leg = kit.bezier([(x, 0.0, -0.22), (x, 0.4, -0.2), (x, 0.44, -0.1), (x, 0.44, 0.22)], 10)
            builder.add('enamel:#202428:0.5', kit.tube(leg, 0.018, 8, 0.3))
            back = kit.bezier([(x, 0.44, 0.22), (x, 0.62, 0.25), (x, 0.85, 0.22), (x, 0.9, 0.2)], 10)
            builder.add('enamel:#202428:0.5', kit.tube(back, 0.018, 8, 0.3))
            builder.add('enamel:#202428:0.5', kit.tube(kit.bezier([(x, 0.0, 0.2), (x, 0.2, 0.22), (x, 0.44, 0.22)], 6), 0.018, 8, 0.3))
            builder.add('enamel:#202428:0.5', kit.tube(kit.bezier([(x, 0.62, -0.18), (x, 0.66, 0.0), (x, 0.7, 0.2)], 8), 0.016, 8, 0.3))
            builder.add('enamel:#202428:0.5', kit.bar((x, 0.44, -0.18), (x, 0.62, -0.18), 0.014, 6))
            builder.add('wood.bench', kit.box((0.05, 0.03, 0.34), 0.008, 0.3), matrix=kit.trs((x, 0.69, 0.0)))
        return builder
    return kit.cached('bench', make).instance()


def _poster_image() -> Image.Image:
    image = Image.new('RGB', (256, 384), (20, 24, 60))
    draw = ImageDraw.Draw(image)
    for y in range(384):
        t = y / 384.0
        draw.line([(0, y), (256, y)], fill=(int(30 + 200 * t), int(20 + 60 * t), int(90 + 40 * t)))
    draw.ellipse([60, 80, 200, 220], fill=(255, 200, 80))
    draw.polygon([(0, 384), (60, 250), (120, 300), (170, 230), (256, 330), (256, 384)], fill=(30, 20, 50))
    draw.text((24, 12), 'NIGHT BUS', font=textures.font(44, True), fill=(255, 255, 255))
    draw.text((24, 336), 'every 12 min', font=textures.font(28, True), fill=(255, 230, 200))
    return image


materials.image_material('screen.poster', _poster_image(), emissive=1.8, roughness=0.3)


def bus_shelter() -> kit.Asset:
    """A bus shelter 3.2 m wide: a steel frame with a flat roof, glass back and ends, a bench and a lit poster box on one end, with a ``PointLight`` named ``'shelter'`` under the roof. Open toward -z."""
    def make() -> kit.Builder:
        builder = kit.Builder('bus_shelter')
        w, d, h = 3.2, 1.45, 2.55
        steel = 'enamel:#33383d:0.5'
        for sx in (-1, 1):
            for sz in (-1, 1):
                builder.add(steel, kit.box((0.08, h, 0.08), 0.012, 0.3), matrix=kit.trs((sx * (w / 2 - 0.04), h / 2.0, sz * (d / 2 - 0.04))))
        builder.add(steel, kit.box((w + 0.3, 0.1, d + 0.3), 0.025, 0.4), matrix=kit.trs((0, h + 0.05, 0)))
        builder.add('steel.galvanized.dirty', kit.box((w + 0.2, 0.012, d + 0.2), 0.0, 0.5), matrix=kit.trs((0, h + 0.106, 0)))
        builder.add(steel, kit.box((w, 0.06, 0.06), 0.01), matrix=kit.trs((0, 0.12, d / 2 - 0.04)))
        builder.add(steel, kit.box((w, 0.06, 0.06), 0.01), matrix=kit.trs((0, h - 0.06, d / 2 - 0.04)))
        builder.add('glass.clear', kit.box((w - 0.1, h - 0.3, 0.012), 0.0, 1.0, faces='zZ'), matrix=kit.trs((0, h / 2.0 + 0.02, d / 2 - 0.04)))
        for sx in (-1, 1):
            builder.add('glass.clear', kit.box((0.012, h - 0.3, d - 0.1), 0.0, 1.0, faces='xX'), matrix=kit.trs((sx * (w / 2 - 0.04), h / 2.0 + 0.02, 0.0)))
        # the poster box on the right end, outside the glass
        builder.add(steel, kit.box((0.12, 1.8, 1.2), 0.015, 0.3), matrix=kit.trs((w / 2 + 0.08, 1.12, 0.1)))
        builder.add('screen.poster', kit.quad(1.0, 1.55), matrix=kit.trs((w / 2 + 0.145, 1.12, 0.1), (0, 1, 0, -math.pi / 2)))
        builder.add('glass.clear', kit.quad(1.04, 1.6), matrix=kit.trs((w / 2 + 0.152, 1.12, 0.1), (0, 1, 0, -math.pi / 2)))
        # a bench along the back
        for k in range(4):
            builder.add('wood.bench', kit.box((2.4, 0.04, 0.09), 0.008, 0.3), matrix=kit.trs((-0.2, 0.46, d / 2 - 0.3 + k * 0.1 - 0.15)))
        for sx in (-1, 1):
            builder.add(steel, kit.box((0.05, 0.46, 0.5), 0.01), matrix=kit.trs((-0.2 + sx * 1.1, 0.23, d / 2 - 0.3)))
        builder.add('emit:#f0f4ff:2', kit.box((1.2, 0.012, 0.12), 0.0, 0.3), matrix=kit.trs((-0.2, h - 0.01, 0.0)))
        builder.light('PointLight', 'shelter', location=(-0.2, h - 0.2, 0.0), color=(0.9, 0.95, 1.0), intensity=7.0, radius=8.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached('bus_shelter', make).instance()


def fire_hydrant() -> kit.Asset:
    """A fire hydrant 0.8 m tall: a fluted barrel, a bonnet with a bolt and two side nozzles with chained caps, in worn red enamel."""
    def make() -> kit.Builder:
        builder = kit.Builder('fire_hydrant')
        red = 'enamel:#b81c14:0.9'
        builder.add(red, kit.revolve([(0.0, 0.0), (0.16, 0.0), (0.16, 0.05), (0.125, 0.09), (0.1, 0.12), (0.095, 0.55), (0.12, 0.58), (0.12, 0.62), (0.09, 0.66),
                                      (0.1, 0.7), (0.065, 0.74), (0.0, 0.77)], 18, 0.4, sharp=[1]))
        builder.add(red, kit.cylinder(0.14, 0.04, 18, 0.14, 0.3, True, y0=0.52))
        for sx in (-1, 1):
            builder.add(red, kit.bar((sx * 0.08, 0.42, 0.0), (sx * 0.22, 0.42, 0.0), 0.055, 12, 0.3))
            builder.add('steel.galvanized.dirty', kit.cylinder(0.063, 0.05, 12, 0.063, 0.3, True, y0=0.0, bevel=0.008), matrix=kit.trs((sx * 0.22, 0.42, 0.0), (0, 0, 1, -sx * math.pi / 2)))
        builder.add(red, kit.bar((0.0, 0.4, -0.08), (0.0, 0.4, -0.2), 0.07, 14, 0.3))
        builder.add('steel.galvanized.dirty', kit.cylinder(0.078, 0.05, 14, 0.078, 0.3, True, y0=0.0, bevel=0.008), matrix=kit.trs((0.0, 0.4, -0.2), (1, 0, 0, -math.pi / 2)))
        builder.add('steel.galvanized.dirty', kit.cylinder(0.035, 0.03, 6), matrix=kit.trs((0, 0.77, 0)))
        builder.add('wire', kit.tube(kit.catenary((0.0, 0.62, -0.1), (0.22, 0.45, 0.0), 0.06, 8), 0.005, 4, 0.2))
        return builder
    return kit.cached('fire_hydrant', make).instance()


def air_conditioner_unit() -> kit.Asset:
    """A rooftop condenser 1.2 m by 0.9 m: a galvanised cabinet with louvred sides, a fan grille of concentric rings over fan blades on top, insulated refrigerant pipes and a steel frame on feet."""
    def make() -> kit.Builder:
        builder = kit.Builder('air_conditioner_unit')
        w, d, h = 1.2, 0.9, 1.0
        builder.add('steel.galvanized.dirty', kit.box((w, h, d), 0.02, 0.5), matrix=kit.trs((0, 0.25 + h / 2.0, 0)))
        for sx in (-1, 1):
            for sz in (-1, 1):
                builder.add('enamel:#33383d:0.8', kit.box((0.08, 0.25, 0.08), 0.01, 0.3), matrix=kit.trs((sx * (w / 2 - 0.1), 0.125, sz * (d / 2 - 0.1))))
        builder.add('enamel:#33383d:0.8', kit.box((w + 0.1, 0.04, d + 0.1), 0.01, 0.4), matrix=kit.trs((0, 0.27, 0)))
        for k in range(14):
            for sx in (-1, 1):
                builder.add('trim.black', kit.box((0.015, 0.025, d * 0.8), 0.0, 0.3), matrix=kit.trs((sx * (w / 2 + 0.002), 0.4 + k * 0.04, 0.0), (0, 0, 1, sx * 0.4)))
        top = 0.25 + h
        builder.add('trim.black', kit.cylinder(0.38, 0.01, 24, 0.38, 0.3, True, y0=top - 0.02))
        for k in range(3):
            path = [((0.14 + 0.12 * k) * math.cos(a), top + 0.07, (0.14 + 0.12 * k) * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 28)]
            builder.add('steel.galvanized', kit.tube(path, 0.004, 4, 0.2, caps=False))
        for k in range(12):
            a = 2 * math.pi * k / 12
            builder.add('steel.galvanized', kit.bar((0.0, top + 0.07, 0.0), (0.4 * math.cos(a), top + 0.07, 0.4 * math.sin(a)), 0.003, 3, 0.2))
        for k in range(5):
            a = 2 * math.pi * k / 5
            builder.add('trim.black', kit.box((0.2, 0.01, 0.07), 0.0, 0.2), matrix=kit.trs((0.12 * math.cos(a), top - 0.05, 0.12 * math.sin(a)), (0, 1, 0, -a) ) @ kit.trs(rotation=(1, 0, 0, 0.0)))
        pipes = kit.bezier([(w / 2 + 0.0, 0.5, 0.2), (w / 2 + 0.4, 0.5, 0.2), (w / 2 + 0.5, 0.15, 0.2), (w / 2 + 1.2, 0.1, 0.2)], 14)
        builder.add('plastic:#18191b', kit.tube(pipes, 0.022, 8, 0.4))
        builder.add('steel.brushed', kit.tube(kit.bezier([(w / 2 + 0.0, 0.58, 0.28), (w / 2 + 0.4, 0.58, 0.28), (w / 2 + 0.5, 0.2, 0.28), (w / 2 + 1.2, 0.16, 0.28)], 14), 0.01, 6, 0.4))
        builder.add('enamel:#c8c8c0:0.5', kit.box((0.18, 0.12, 0.012), 0.004), matrix=kit.trs((-0.3, 0.9, -d / 2 - 0.006)))
        return builder
    return kit.cached('air_conditioner_unit', make).instance()


# --- road signs ------------------------------------------------------------------------------------------------

def _sign_image(kind: str) -> tuple[Image.Image, str]:
    size = 256
    image = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    big = textures.font(70, True)
    if kind == 'stop':
        pts = [(size / 2 + 122 * math.cos(math.pi / 8 + k * math.pi / 4), size / 2 + 122 * math.sin(math.pi / 8 + k * math.pi / 4)) for k in range(8)]
        draw.polygon(pts, fill=(235, 238, 238, 255))
        pts = [(size / 2 + 114 * math.cos(math.pi / 8 + k * math.pi / 4), size / 2 + 114 * math.sin(math.pi / 8 + k * math.pi / 4)) for k in range(8)]
        draw.polygon(pts, fill=(190, 20, 24, 255))
        w = draw.textlength('STOP', font=big)
        draw.text(((size - w) / 2, 88), 'STOP', font=big, fill=(240, 240, 240, 255))
        return image, 'octagon'
    if kind == 'yield':
        draw.polygon([(8, 20), (248, 20), (128, 236)], fill=(235, 238, 238, 255))
        draw.polygon([(34, 34), (222, 34), (128, 200)], fill=(190, 20, 24, 255))
        draw.polygon([(70, 52), (186, 52), (128, 150)], fill=(235, 238, 238, 255))
        return image, 'triangle'
    if kind == 'speed':
        draw.rounded_rectangle([40, 8, 216, 248], radius=14, fill=(238, 238, 234, 255), outline=(15, 15, 15, 255), width=6)
        draw.text((72, 20), 'SPEED', font=textures.font(34, True), fill=(15, 15, 15, 255))
        draw.text((72, 56), 'LIMIT', font=textures.font(34, True), fill=(15, 15, 15, 255))
        draw.text((62, 108), '25', font=textures.font(120, True), fill=(15, 15, 15, 255))
        return image, 'rectangle'
    if kind == 'oneway':
        draw.rounded_rectangle([4, 70, 252, 186], radius=10, fill=(12, 12, 14, 255), outline=(235, 235, 235, 255), width=5)
        draw.polygon([(24, 128), (110, 84), (110, 112), (200, 112), (200, 144), (110, 144), (110, 172)], fill=(235, 235, 235, 255))
        draw.text((136, 96), 'ONE', font=textures.font(26, True), fill=(235, 235, 235, 255))
        return image, 'rectangle'
    if kind == 'noparking':
        draw.rounded_rectangle([40, 8, 216, 248], radius=14, fill=(238, 238, 234, 255))
        draw.ellipse([60, 28, 196, 164], outline=(190, 20, 24, 255), width=14)
        draw.text((96, 56), 'P', font=textures.font(90, True), fill=(20, 20, 20, 255))
        draw.line([(76, 144), (180, 48)], fill=(190, 20, 24, 255), width=14)
        draw.text((58, 180), 'NO PARKING', font=textures.font(26, True), fill=(20, 20, 20, 255))
        return image, 'rectangle'
    draw.rounded_rectangle([4, 40, 252, 216], radius=14, fill=(18, 90, 60, 255), outline=(238, 238, 234, 255), width=6)
    draw.text((30, 70), 'EXIT', font=textures.font(70, True), fill=(238, 238, 234, 255))
    draw.text((30, 150), 'gas  food', font=textures.font(34, True), fill=(238, 238, 234, 255))
    return image, 'rectangle'


SIGN_KINDS = ('stop', 'yield', 'speed', 'oneway', 'noparking', 'exit')


def road_sign(kind: str = 'stop') -> kit.Asset:
    """A flat metal road sign on a galvanised post 2.5 m tall: ``kind`` is one of ``stop``, ``yield``, ``speed``, ``oneway``, ``noparking`` and ``exit``.

    The face is a picture with a reflective finish, on a plate with a rolled edge and a galvanised back, bolted to the post with two clamps.
    """
    if kind not in SIGN_KINDS:
        raise ValueError('no road sign %r; the kinds are %s' % (kind, ', '.join(SIGN_KINDS)))

    def make() -> kit.Builder:
        builder = kit.Builder('road_sign.' + kind)
        picture, _ = _sign_image(kind)
        name = 'sign.' + kind
        materials.image_material(name, picture, alpha='MASK', cutoff=0.5, solid=True, roughness=0.3, retroreflection=0.5)
        post_h = 2.5
        builder.add('steel.galvanized.dirty', kit.box((0.05, post_h, 0.05), 0.006, 0.3), matrix=kit.trs((0, post_h / 2.0, 0.04)))
        builder.add('steel.galvanized.dirty', kit.cylinder(0.04, 0.03, 6), matrix=kit.trs((0, post_h, 0.04)))
        centre = (0.0, post_h - 0.5, 0.0)
        size = 0.75 if kind != 'speed' else 0.62
        builder.add(name, kit.quad(size, size), matrix=kit.trs((0.0, centre[1], -0.012)))
        builder.add('steel.galvanized', kit.box((size * 0.96, size * 0.96, 0.012), 0.004, 0.3), matrix=kit.trs((0.0, centre[1], 0.0)))
        for dy in (-0.18, 0.18):
            builder.add('steel.brushed', kit.box((0.09, 0.02, 0.025), 0.005), matrix=kit.trs((0.0, centre[1] + dy, 0.024)))
        return builder
    return kit.cached(('road_sign', kind), make).instance()


def dumpster() -> kit.Asset:
    """A steel skip dumpster 2.0 m by 1.2 m: a ribbed body that widens toward the top, two hinged lids with handles, fork pockets and a worn green enamel with rust at its edges."""
    def make() -> kit.Builder:
        builder = kit.Builder('dumpster')
        green = 'enamel:#2d6244:0.45'
        length, depth, height = 2.0, 1.15, 1.2
        rings = []
        for y, w, d in ((0.2, length / 2 - 0.1, depth / 2 - 0.12), (0.4, length / 2 - 0.05, depth / 2 - 0.05), (height, length / 2, depth / 2)):
            ring = [(-w, y, -d), (w, y, -d), (w, y, d), (-w, y, d)]
            rings.append(ring)
        body = kit.loft(np.asarray(rings), True, 0.5, False, caps='f')
        builder.add(green, body)
        builder.add(green, kit.box((length - 0.2, 0.04, depth - 0.3), 0.01, 0.5), matrix=kit.trs((0, 0.2, 0)))
        for k in range(8):
            x = -length / 2 + 0.2 + k * (length - 0.4) / 7.0
            for sz in (-1, 1):
                builder.add(green, kit.box((0.05, 0.9, 0.025), 0.006, 0.3), matrix=kit.trs((x, 0.72, sz * (depth / 2 - 0.0) * (1.0)), (1, 0, 0, sz * 0.1)))
        for sx in (-1, 1):
            builder.add('steel.brushed', kit.box((0.05, 0.1, depth + 0.02), 0.01, 0.3), matrix=kit.trs((sx * (length / 2 - 0.4), 0.14, 0.0)))
        for sz in (-1, 1):
            builder.add('steel.galvanized.dirty', kit.box((length + 0.06, 0.06, 0.06), 0.012, 0.3), matrix=kit.trs((0, height, sz * (depth / 2))))
        for sx in (-1, 1):
            builder.add('steel.galvanized.dirty', kit.box((0.06, 0.06, depth), 0.012, 0.3), matrix=kit.trs((sx * (length / 2), height, 0)))
        for sx in (-1, 1):
            builder.add('enamel:#18191b:0.7', kit.box((length / 2 - 0.04, 0.03, depth + 0.02), 0.01, 0.5), matrix=kit.trs((sx * length / 4, height + 0.075, 0.0), (0, 0, 1, sx * 0.04)))
            builder.add('steel.brushed', kit.box((0.4, 0.035, 0.035), 0.008, 0.3), matrix=kit.trs((sx * 0.15, height + 0.12, -depth / 2 + 0.05)))
        for sz in (-1, 1):
            for sx in (-1, 1):
                builder.add('rubber', kit.cylinder(0.075, 0.06, 14, repeat=0.2), matrix=kit.trs((sx * (length / 2 - 0.2), 0.075, sz * (depth / 2 - 0.15)), (0, 0, 1, math.pi / 2)))
        return builder
    return kit.cached('dumpster', make).instance()


def pallet_stack(count: int = 5) -> kit.Asset:
    """A stack of ``count`` wooden pallets 1.2 m by 0.8 m, each of five top boards, three stringers and three bottom boards, nailed, stacked a little out of true."""
    count = max(1, int(count))

    def make() -> kit.Builder:
        builder = kit.Builder('pallet_stack')
        rng = np.random.default_rng(count)
        for k in range(count):
            at = (rng.normal() * 0.02, 0.145 * k, rng.normal() * 0.015)
            turn = rng.normal() * 0.03
            base = kit.trs(at, (0, 1, 0, turn))
            for i in range(5):
                z = -0.36 + i * 0.18
                builder.add('wood.pallet', kit.box((1.2, 0.022, 0.1), 0.003, 0.3), matrix=base @ kit.trs((0, 0.134, z)))
            for z in (-0.36, 0.0, 0.36):
                builder.add('wood.pallet', kit.box((1.2, 0.022, 0.1), 0.003, 0.3), matrix=base @ kit.trs((0, 0.011, z)))
            for x in (-0.55, 0.0, 0.55):
                builder.add('wood.pallet', kit.box((0.09, 0.1, 0.8), 0.003, 0.3), matrix=base @ kit.trs((x, 0.072, 0.0)))
            for i in range(5):
                for x in (-0.55, 0.0, 0.55):
                    builder.add('steel.brushed', kit.cylinder(0.006, 0.004, 5), matrix=base @ kit.trs((x, 0.145, -0.36 + i * 0.18)))
        return builder
    return kit.cached(('pallet_stack', count), make).instance()
