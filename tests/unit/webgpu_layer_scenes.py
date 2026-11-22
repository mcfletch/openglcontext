"""Scenes of the layer nodes (terrain, vegetation, particles, the overlay, splats, volumes) the WebGPU parity tests draw on GL and WebGPU.

The layers draw through programs of their own, so each scene stands the layer in a small world and compares the
pictures of the two APIs.  Their pictures are made of textures written in code (:func:`material_files`), so no
scene reads a downloaded material.
"""
import os
import tempfile

import numpy as np
from PIL import Image

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.terrain.heightfield import HeightField
from OpenGLContext.scenegraph.terrain.splat import SplatTerrain

SIZE = (96, 96)

_DIRECTORY = []


def material_files():
    """The detail pictures of four layers (colour and normal each), written once: ``{name: {'color': path, 'normal': path}}``."""
    if not _DIRECTORY:
        _DIRECTORY.append(tempfile.mkdtemp(prefix='webgpu-layers-'))
    directory = _DIRECTORY[0]
    found = {}
    rng = np.random.default_rng(7)
    for index, (name, base) in enumerate((('grass', (60, 130, 50)), ('rock', (130, 125, 120)), ('dirt', (120, 85, 55)), ('sand', (200, 180, 120)))):
        colour = os.path.join(directory, name + '.png')
        normal = os.path.join(directory, name + '_n.png')
        if not os.path.exists(colour):
            noise = rng.integers(-40, 40, (64, 64, 1))
            picture = np.clip(np.array(base)[None, None, :] + noise, 0, 255).astype(np.uint8)
            picture[::8] = (picture[::8] * 0.6).astype(np.uint8)
            Image.fromarray(np.dstack([picture, np.full((64, 64, 1), 255, np.uint8)]), 'RGBA').save(colour)
            slope = np.zeros((64, 64, 4), np.uint8)
            slope[..., 0] = 128 + (np.sin(np.arange(64) * (0.4 + 0.2 * index))[None, :] * 60).astype(np.int32)
            slope[..., 1] = 128 + (np.cos(np.arange(64) * 0.3)[:, None] * 50).astype(np.int32)
            slope[..., 2] = 255
            slope[..., 3] = 255
            Image.fromarray(slope, 'RGBA').save(normal)
        found[name] = {'color': colour, 'normal': normal}
    return found


def lit(geometry, colour=(0.7, 0.7, 0.7)):
    material = basenodes.PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.8)
    return basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=geometry)


def hills(extent=16.0, relief=3.0, resolution=17):
    axis = np.linspace(0.0, 1.0, resolution)
    x, z = np.meshgrid(axis, axis)
    grid = 0.5 + 0.35 * np.sin(x * 5.0) * np.cos(z * 4.0) + 0.15 * np.sin(x * 11.0 + z * 7.0)
    return HeightField(np.clip(grid, 0.0, 1.0), extent, relief)


def control(layers, resolution=32):
    """A control map that blends ``layers`` (1 to 4) along the x axis and by a ring about the middle."""
    axis = np.linspace(0.0, 1.0, resolution)
    x, z = np.meshgrid(axis, axis)
    weights = np.zeros((resolution, resolution, 4))
    for channel in range(layers):
        centre = (channel + 0.5) / layers
        weights[..., channel] = np.clip(1.0 - np.abs(x - centre) * layers * 0.9, 0.05, 1.0) * (0.6 + 0.4 * np.cos(z * 6.0 + channel))
    weights /= np.maximum(weights.sum(axis=2, keepdims=True), 1e-6)
    return Image.fromarray((weights * 255).astype(np.uint8), 'RGBA')


def view(height=9.0, distance=14.0):
    return basenodes.Viewpoint(position=(0, height, distance), orientation=(1, 0, 0, -np.arctan2(height - 1.0, distance)), fieldOfView=0.9)


def sun():
    return basenodes.DirectionalLight(direction=(-0.5, -1, -0.4), intensity=1.0)


def ground(layers=2, canopy=None, **named):
    names = ['grass', 'rock', 'dirt', 'sand'][:layers]
    files = material_files()
    terrain = SplatTerrain(hills(), names, control(layers), material_fn=lambda name, _resolution: files[name], canopy=canopy, **named)
    return basenodes.Shape(geometry=terrain)


def one_layer():
    return [view(), sun(), ground(1)]


def two_layers():
    return [view(), sun(), ground(2)]


def four_layers():
    return [view(), sun(), ground(4)]


def under_canopy():
    trees = np.array([[x, 0.0, z] for x in (-5.0, 0.0, 4.0) for z in (-4.0, 1.0, 5.0)], 'd')
    return [view(), sun(), ground(2, canopy=trees)]


def a_tilted_ground():
    placed = basenodes.Transform(translation=(1.5, -0.5, -1.0), rotation=(0, 1, 0, 0.5), children=[ground(3)])
    return [view(), sun(), placed]


def in_fog():
    return [view(), sun(), basenodes.Fog(color=(0.7, 0.75, 0.85), fogType='EXPONENTIAL', visibilityRange=40), ground(2)]


def in_linear_fog():
    return [view(), sun(), basenodes.Fog(color=(0.7, 0.75, 0.85), fogType='LINEAR', visibilityRange=30), ground(2)]


def a_tile_of_a_streamed_ground():
    """A mesh drawn with a world's ground shading, placed away from the origin by its tile's transform."""
    from OpenGLContext.scenegraph.terrain.ground import GroundPatch, GroundShading

    files = material_files()
    field = hills()
    shading = GroundShading(extent=32.0, layers=['grass', 'rock'], control=control(2), shading=np.ones((8, 8), 'f'),
                            material_fn=lambda name, _resolution: files[name])
    vertices, indices = field.mesh()
    model = np.eye(4)
    model[3, :3] = (6.0, 0.0, -2.0)
    patch = GroundPatch(shading, vertices, indices, model=model)
    placed = basenodes.Transform(translation=(6.0, 0.0, -2.0), children=[basenodes.Shape(geometry=patch)])
    return [view(distance=20.0), sun(), placed]


def close_to_the_ground():
    """The camera 0.3 m above flat ground, so that each texel of a detail layer is several pixels."""
    flat = SplatTerrain(HeightField(np.zeros((9, 9)), 16.0, 1.0), ['grass', 'rock'], control(2),
                        material_fn=lambda name, _resolution: material_files()[name])
    return [basenodes.Viewpoint(position=(0, 0.3, 0), orientation=(1, 0, 0, -1.2), fieldOfView=0.9), sun(), basenodes.Shape(geometry=flat)]


def casting_a_shadow():
    floor = basenodes.Transform(translation=(0, -2.0, 0), children=[lit(basenodes.Box(size=(30, 0.2, 30)))])
    light = basenodes.DirectionalLight(direction=(-0.6, -1, -0.2), intensity=1.0, shadows=True)
    return [view(height=14.0, distance=18.0), light, floor, ground(2)]


SCENES = {
    'terrain of one layer': one_layer,
    'terrain of two layers': two_layers,
    'terrain of four layers': four_layers,
    'terrain under a canopy': under_canopy,
    'terrain placed by a transform': a_tilted_ground,
    'terrain in exponential fog': in_fog,
    'terrain in linear fog': in_linear_fog,
    'terrain casting a shadow': casting_a_shadow,
    'terrain close to the ground': close_to_the_ground,
    'terrain tile of a streamed ground': a_tile_of_a_streamed_ground,
}

DEFINITIONS = {name: {'ibl': 'off', 'shadowCascades': 2} for name in SCENES}
DEFINITIONS['terrain with the hill curve'] = {'ibl': 'off', 'toneMapping': 'aces_hill'}
SCENES['terrain with the hill curve'] = two_layers
DEFINITIONS['terrain at a stronger exposure'] = {'ibl': 'off', 'exposure': 2.0}
SCENES['terrain at a stronger exposure'] = two_layers
