"""A mirror floor and a mirror teapot in an emissive room, drawn by each way the engine has of reflecting, against Cycles.

``reflection_spike.py DIR`` writes the scene (``DIR/scene.json`` and its pictures) and one PNG for each mode; ``--only`` names
modes. Run the reference in Blender, then the comparison::

    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/reflection_spike.py /tmp/spike
    blender --background --python openglcontext/plans/lighting-decisions/scene_reference.py -- /tmp/spike
    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/reflection_spike.py /tmp/spike --compare

Every surface but the two mirrors is emissive, so a pixel's value is the radiance the room sends it and what is compared is where a
reflection falls, not how bright a lamp was thought to be. The modes:

``none``
    No environment, no reflection: the mirrors are black.
``ssr``
    ``screenSpaceReflections``: rays traced through the depth buffer, over an environment that is black. A ray that leaves the picture
    or goes behind something finds nothing, and there is nothing to fall back on.
``probe``
    A zone captures a cube at the teapot's middle, read through the room's box (``docs/zones.rst``): the reflection cube of a curved
    surface, and what the floor reads too.
``planar``
    The floor is a ``PlanarReflector`` (the scene drawn again, mirrored) and the teapot reads the probe.
``ssr+probe``
    Screen-space reflections over the probe, which is what they fall back to.
``floor-probe``
    The zone captures its cube from a point on the floor in front of the teapot, as a mirror probe is captured from a point on its
    mirror's plane (``docs/reflections.rst#mirror-probes``): what a flat surface reads when its reflection is baked once.
``planar+ssr``
    The floor is a ``PlanarReflector`` and the teapot is traced in screen space, over a black environment.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scene_spec import SceneSpec, grid_picture, quad  # noqa: E402 the import path is set above

from OpenGLContext import atomicfiles  # noqa: E402 the import path is set above
from OpenGLContext.scenegraph import basenodes  # noqa: E402 the import path is set above
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 the import path is set above

SIZE = (640, 480)
#: Half the room's width and its height, and the z of its far wall and of the wall behind the camera.
HALF_X, HEIGHT, FAR, NEAR = 4.0, 3.2, -5.0, 3.6
TEAPOT_AT = (0.0, 0.0, -0.4)
TEAPOT_SIZE = 0.6
#: Frames drawn before a picture is kept: the screen-space passes read the frame before, the probe is captured on the first.
SETTLE = 40
LINEAR = {'OPENGLCONTEXT_TONE_MAPPING': 'none', 'OPENGLCONTEXT_EXPOSURE': '1.0'}

#: mode -> (environment, floor reflector, zone probe)
MODES = {
    'none': (dict(LINEAR, OPENGLCONTEXT_IBL='off'), False, False),
    'ssr': (dict(LINEAR, OPENGLCONTEXT_IBL='full', OPENGLCONTEXT_IBL_INTENSITY='0', OPENGLCONTEXT_SSR='1', OPENGLCONTEXT_SSR_MAX_ROUGHNESS='1.0'), False, False),
    'probe': (dict(LINEAR, OPENGLCONTEXT_IBL='full'), False, True),
    'planar': (dict(LINEAR, OPENGLCONTEXT_IBL='full'), True, True),
    'ssr+probe': (dict(LINEAR, OPENGLCONTEXT_IBL='full', OPENGLCONTEXT_SSR='1', OPENGLCONTEXT_SSR_MAX_ROUGHNESS='1.0'), False, True),
    'floor-probe': (dict(LINEAR, OPENGLCONTEXT_IBL='full'), False, 'floor'),
    'planar+ssr': (dict(LINEAR, OPENGLCONTEXT_IBL='full', OPENGLCONTEXT_IBL_INTENSITY='0', OPENGLCONTEXT_SSR='1', OPENGLCONTEXT_SSR_MAX_ROUGHNESS='1.0'), True, False),
}
TITLES = {'none': 'no reflection', 'ssr': 'screen-space', 'probe': 'reflection cube at the teapot', 'planar': 'planar floor + cube teapot',
          'ssr+probe': 'screen-space over the cube', 'planar+ssr': 'planar floor + screen-space teapot',
          'floor-probe': 'cube captured at the floor'}

WALLS = [  # name, origin, u, v, hue
    ('far', (-HALF_X, 0.0, FAR), (2 * HALF_X, 0, 0), (0, HEIGHT, 0), (0.9, 0.35, 0.2)),
    ('left', (-HALF_X, 0.0, NEAR), (0, 0, FAR - NEAR), (0, HEIGHT, 0), (0.25, 0.7, 0.3)),
    ('right', (HALF_X, 0.0, FAR), (0, 0, NEAR - FAR), (0, HEIGHT, 0), (0.25, 0.4, 0.9)),
    ('ceiling', (-HALF_X, HEIGHT, FAR), (2 * HALF_X, 0, 0), (0, 0, NEAR - FAR), (0.8, 0.8, 0.3)),
    ('back', (HALF_X, 0.0, NEAR), (-2 * HALF_X, 0, 0), (0, HEIGHT, 0), (0.7, 0.3, 0.8)),
]


def sphere(centre: Any, radius: float, rings: int = 32, segments: int = 64) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(positions, triangles, normals)`` of a sphere."""
    theta, phi = np.meshgrid(np.linspace(0, np.pi, rings + 1), np.linspace(0, 2 * np.pi, segments + 1), indexing='ij')
    normals = np.stack([np.sin(theta) * np.cos(phi), np.cos(theta), np.sin(theta) * np.sin(phi)], axis=-1).reshape(-1, 3)
    index = np.arange((rings + 1) * (segments + 1)).reshape(rings + 1, segments + 1)
    a, b, c, d = index[:-1, :-1].ravel(), index[:-1, 1:].ravel(), index[1:, 1:].ravel(), index[1:, :-1].ravel()
    return np.asarray(centre) + radius * normals, np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)]), normals


def box(centre: Any, half: Any) -> tuple[np.ndarray, np.ndarray]:
    """``(positions, triangles)`` of a box, its faces outward and unshared (flat shading)."""
    centre, half = np.asarray(centre, dtype=float), np.asarray(half, dtype=float)
    positions, triangles = [], []
    for axis in range(3):
        for sign in (-1.0, 1.0):
            u, v = [i for i in range(3) if i != axis]
            origin = centre.copy()
            origin[axis] += sign * half[axis]
            origin[u] -= half[u]
            origin[v] -= half[v]
            span_u, span_v = np.zeros(3), np.zeros(3)
            span_u[u], span_v[v] = 2 * half[u], 2 * half[v]
            corners, tris, _n, _uv = quad(origin, span_u, span_v, toward=centre + (origin - centre) * 2.0)
            triangles.extend((tris + len(positions)).tolist())
            positions.extend(corners.tolist())
    return np.array(positions), np.array(triangles)


def teapot_triangles(path: str) -> dict[str, Any]:
    """The Utah teapot's shell: ``positions``, ``normals`` and ``triangles``, from the engine's tessellation without its reversed interior."""
    if os.path.exists(path):
        with open(path) as handle:
            return {key: np.asarray(value) for key, value in json.load(handle).items()}
    shape = basenodes.Shape(geometry=basenodes.Teapot(size=1.0, steps=4.0))
    with scene_context([shape], size=(64, 64)) as context:
        drawn_image(context)
        arrays = shape.geometry.meshArrays()
    positions = np.asarray(arrays.attributes['POSITION'], dtype=float)
    normals = np.asarray(arrays.attributes['NORMAL'], dtype=float)
    triangles = np.arange(len(positions)).reshape(-1, 3)
    centres = np.round(positions[triangles].mean(axis=1), 3)
    seen, keep = set(), []
    for number, key in enumerate(map(tuple, centres)):
        if key not in seen:
            seen.add(key)
            keep.append(number)
    found = {'positions': positions, 'normals': normals, 'triangles': triangles[keep]}
    atomicfiles.write_text(path, json.dumps({key: value.tolist() for key, value in found.items()}))
    return found


def build(directory: str, mask: bool = False) -> SceneSpec:
    """The room. With ``mask`` the floor is pure red and the teapot pure green, and nothing else is lit: the regions the numbers are taken over."""
    spec = SceneSpec(SIZE, fov_degrees=45.0)
    spec.look((2.6, 1.5, 3.1), (-0.2, 0.6, -1.4))
    textures = os.path.join(directory, 'textures')
    os.makedirs(textures, exist_ok=True)
    for name, origin, u, v, hue in WALLS:
        grid_picture(os.path.join(textures, name + '.png'), hue)
        corners, triangles, normals, uv = quad(origin, u, v, toward=(0.0, HEIGHT / 2, (FAR + NEAR) / 2))
        if mask:
            spec.add(name, corners, triangles, normals=normals, base_color=(0, 0, 0), emissive=(0.0, 0.0, 0.0))
        else:
            spec.add(name, corners, triangles, normals=normals, uv=uv, base_color=(0, 0, 0), emissive_texture='textures/%s.png' % name)
    floor = quad((-HALF_X, 0.0, NEAR), (2 * HALF_X, 0, 0), (0, 0, FAR - NEAR), toward=(0.0, 1.0, 0.0))
    if mask:
        spec.add('floor', floor[0], floor[1], normals=floor[2], base_color=(0, 0, 0), emissive=(1.0, 0.0, 0.0))
    else:
        spec.add('floor', floor[0], floor[1], normals=floor[2], base_color=(1.0, 1.0, 1.0), metallic=1.0, roughness=0.03)
    for name, centre, radius, colour in (('red ball', (-2.0, 0.45, -0.9), 0.45, (1.0, 0.1, 0.1)), ('yellow ball', (1.5, 0.3, -2.8), 0.3, (1.0, 0.9, 0.1))):
        positions, triangles, normals = sphere(centre, radius)
        spec.add(name, positions, triangles, normals=normals, base_color=(0, 0, 0), emissive=(0, 0, 0) if mask else colour)
    for name, centre, half, colour in (('green block', (2.0, 0.4, -0.2), (0.4, 0.4, 0.4), (0.1, 0.9, 0.2)), ('white pillar', (-1.2, 1.0, -3.4), (0.25, 1.0, 0.25), (0.95, 0.95, 0.95))):
        positions, triangles = box(centre, half)
        spec.add(name, positions, triangles, base_color=(0, 0, 0), emissive=(0, 0, 0) if mask else colour)
    teapot = teapot_triangles(os.path.join(directory, 'teapot.json'))
    lift = 0.75 * TEAPOT_SIZE
    spec.add('teapot', teapot['positions'] * TEAPOT_SIZE + np.array(TEAPOT_AT) + (0, lift, 0), teapot['triangles'], normals=teapot['normals'],
             base_color=(1.0, 1.0, 1.0) if not mask else (0, 0, 0), metallic=0.0 if mask else 1.0, roughness=0.03,
             emissive=(0.0, 1.0, 0.0) if mask else (0, 0, 0))
    spec.renders = [{'name': 'reference', 'diffuse': 0, 'glossy': 8, 'samples': 512}]
    return spec


def nodes_for(spec: SceneSpec, directory: str, planar_floor: bool, probe: Any) -> list[Any]:
    from OpenGLContext.scenegraph.reflector import PlanarReflector
    children = spec.nodes(directory)
    if planar_floor:
        for shape in children:
            if isinstance(shape, basenodes.Shape) and shape.geometry.positions.shape[0] == 4 and float(np.ptp(shape.geometry.positions[:, 1])) == 0.0 \
                    and float(shape.geometry.positions[0, 1]) == 0.0:
                shape.appearance.material.reflector = PlanarReflector(interval=1)
    if probe:
        middle = (0.0, HEIGHT / 2, (FAR + NEAR) / 2)
        captured = np.array((0.3, 0.15, 1.0)) if probe == 'floor' else np.array(TEAPOT_AT) + (0.0, 0.75 * TEAPOT_SIZE, 0.0)
        at = tuple(captured - np.array(middle))
        children.append(basenodes.Transform(translation=middle, children=[basenodes.Zone(
            size=(2 * HALF_X + 0.2, HEIGHT + 0.2, NEAR - FAR + 0.2), blend=0.0,
            settings=[basenodes.ZoneEnvironment(capture=True, intensity=1.0, captureCentre=at)])]))
    return children


def render(directory: str, name: str, mask: bool = False) -> None:
    environment, planar, probe = MODES[name if not mask else 'none']
    spec = build(directory, mask)
    with scene_context(nodes_for(spec, directory, planar and not mask, probe if not mask else False), size=SIZE, environment=environment) as context:
        for _frame in range(SETTLE):
            image = drawn_image(context)
    Image.fromarray(image).save(os.path.join(directory, ('mask' if mask else name.replace('+', '-')) + '.png'))
    print('rendered', 'mask' if mask else name, flush=True)


def frame_milliseconds(directory: str, name: str, frames: int = 60) -> float:
    """The median wall-clock milliseconds of a frame of ``name`` once it has settled, read back as a capture reads it."""
    import time
    environment, planar, probe = MODES[name]
    spec = build(directory)
    times = []
    with scene_context(nodes_for(spec, directory, planar, probe), size=SIZE, environment=environment) as context:
        for _frame in range(SETTLE):
            drawn_image(context)
        for _frame in range(frames):
            begin = time.perf_counter()
            drawn_image(context)
            times.append((time.perf_counter() - begin) * 1000.0)
    return float(np.median(times))


def to_linear(srgb: np.ndarray) -> np.ndarray:
    c = srgb.astype(np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_display(linear: np.ndarray) -> np.ndarray:
    c = np.clip(linear, 0.0, 1.0)
    return (np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255.0 + 0.5).astype(np.uint8)


def compare(directory: str) -> None:
    """``metrics.json`` and ``sheet.png``: each mode's error against the reference over the floor and over the teapot, and the pictures."""
    reference = np.load(os.path.join(directory, 'reference.npy')).astype(np.float64)
    mask = np.asarray(Image.open(os.path.join(directory, 'mask.png')).convert('RGB')).astype(int)
    regions = {'floor': (mask[..., 0] > 128) & (mask[..., 1] < 64), 'teapot': (mask[..., 1] > 128) & (mask[..., 0] < 64)}
    metrics: dict[str, Any] = {'pixels': {key: int(value.sum()) for key, value in regions.items()}, 'modes': {}}
    tiles = [labelled(to_display(reference), 'path traced (Blender Cycles)', None)]
    for name in MODES:
        engine = to_linear(np.asarray(Image.open(os.path.join(directory, name.replace('+', '-') + '.png')).convert('RGB')))
        error = np.abs(engine - reference).mean(axis=-1)
        row = {}
        for region, where in regions.items():
            row[region] = {'mean_abs_error': float(error[where].mean()), 'within_0.05': float((error[where] < 0.05).mean())}
        metrics['modes'][name] = row
        tiles.append(labelled(to_display(engine), '%s: floor %.3f, teapot %.3f' % (TITLES[name], row['floor']['mean_abs_error'], row['teapot']['mean_abs_error']), error))
    atomicfiles.write_text(os.path.join(directory, 'metrics.json'), json.dumps(metrics, indent=1))
    close_up(directory, reference)
    width, height = tiles[0].size
    columns = 3
    rows = (len(tiles) + columns - 1) // columns
    sheet = Image.new('RGB', (columns * width, rows * height), (24, 24, 24))
    for number, tile in enumerate(tiles):
        sheet.paste(tile, ((number % columns) * width, (number // columns) * height))
    sheet.save(os.path.join(directory, 'sheet.png'))
    print(json.dumps(metrics, indent=1))


def close_up(directory: str, reference: np.ndarray) -> None:
    """``close-up.png``: the teapot and the floor around it, enlarged, in the reference and in each mode."""
    box = (130, 215, 450, 480)
    tiles = [labelled(to_display(reference)[box[1]:box[3], box[0]:box[2]], 'path traced (Blender Cycles)', None)]
    for name in MODES:
        picture = np.asarray(Image.open(os.path.join(directory, name.replace('+', '-') + '.png')).convert('RGB'))
        tiles.append(labelled(picture[box[1]:box[3], box[0]:box[2]], TITLES[name], None))
    tiles = [tile.resize((tile.width * 2, tile.height * 2), Image.Resampling.LANCZOS) for tile in tiles]
    width, height = tiles[0].size
    sheet = Image.new('RGB', (3 * width, 3 * height), (24, 24, 24))
    for number, tile in enumerate(tiles):
        sheet.paste(tile, ((number % 3) * width, (number // 3) * height))
    sheet.save(os.path.join(directory, 'close-up.png'))


def labelled(display: np.ndarray, text: str, error: Any) -> Image.Image:
    image = Image.fromarray(display)
    tile = Image.new('RGB', (image.width, image.height + 16), (24, 24, 24))
    tile.paste(image, (0, 16))
    ImageDraw.Draw(tile).text((4, 2), text, fill=(255, 255, 255))
    return tile


def main(argv: list[str]) -> int:
    arguments = argv[1:]
    directory = arguments[0]
    os.makedirs(directory, exist_ok=True)
    if '--time' in arguments:
        found = {name: frame_milliseconds(directory, name) for name in MODES}
        atomicfiles.write_text(os.path.join(directory, 'timing.json'), json.dumps(found, indent=1))
        print(json.dumps(found, indent=1))
        return 0
    if '--compare' in arguments:
        compare(directory)
        return 0
    spec = build(directory)
    spec.write(directory)
    only = [arguments[i + 1] for i, a in enumerate(arguments) if a == '--only']
    for name in MODES:
        if not only or name in only:
            render(directory, name)
    if not only:
        render(directory, 'none', mask=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
