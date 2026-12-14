"""A skinned figure with the clip a population idles in, built in memory.

``Population.add_idle`` plays a named clip on a ``CharacterModel``. The figure here is a
column 1.8 m tall and 0.5 m across, skinned to a chain of four joints (hips, spine, chest,
head) with their bind poses, whose one-second ``Idle_Loop`` clip bends the spine and chest
forward through 0.35 radians and back. It needs no generated asset, so the tests of a population drawn on the GPU
run wherever there is a device.
"""
import math

import numpy as np
from pygltflib import (
    GLTF2, Accessor, Animation, AnimationChannel, AnimationChannelTarget, AnimationSampler,
    Attributes, Buffer, BufferView, Material, Mesh, Node, PbrMetallicRoughness, Primitive,
    Scene, Skin,
)

from OpenGLContext.character import CharacterModel
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from OpenGLContext.scenegraph import basenodes

__all__ = ['IDLE', 'figure_document', 'figure_glb', 'figure_model', 'placed_figure']

#: The clip every figure idles in.
IDLE = 'Idle_Loop'
JOINTS = ('Hips', 'Spine', 'Chest', 'Head')
#: The height of each joint above its parent, in metres; the hips are 0.9 m above the ground.
RISE = (0.9, 0.35, 0.35, 0.2)
RINGS = 10
SIDES = 12
RADIUS = 0.25
HEIGHT = 1.8
SWAY = 0.35


def _weights_at(height):
    """The joints holding a vertex at ``height`` and their weights: the two joints either side of it, blended linearly."""
    rest = np.cumsum(RISE)
    if height <= rest[0]:
        return (0, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)
    for index in range(1, len(rest)):
        if height <= rest[index]:
            share = (height - rest[index - 1]) / (rest[index] - rest[index - 1])
            return (index - 1, index, 0, 0), (1.0 - share, share, 0.0, 0.0)
    return (len(rest) - 1, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)


def figure_glb():
    """The bytes of the figure's GLB."""
    positions, normals, joints, weights, indices = [], [], [], [], []
    for ring in range(RINGS):
        height = HEIGHT * ring / (RINGS - 1)
        for side in range(SIDES):
            angle = 2.0 * math.pi * side / SIDES
            normal = (math.cos(angle), 0.0, math.sin(angle))
            positions.append((RADIUS * normal[0], height, RADIUS * normal[2]))
            normals.append(normal)
            held, share = _weights_at(height)
            joints.append(held)
            weights.append(share)
    for ring in range(RINGS - 1):
        for side in range(SIDES):
            a = ring * SIDES + side
            b = ring * SIDES + (side + 1) % SIDES
            indices += [a, a + SIDES, b, b, a + SIDES, b + SIDES]
    rest = np.cumsum(RISE)
    inverse_bind = np.stack([np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, -height, 0, 1]], '<f4') for height in rest])
    times = np.linspace(0.0, 1.0, 9).astype('<f4')
    angles = SWAY * (1.0 - np.cos(2.0 * math.pi * times)) / 2.0
    sway = np.zeros((len(times), 4), '<f4')
    sway[:, 2] = np.sin(angles / 2.0)
    sway[:, 3] = np.cos(angles / 2.0)
    arrays = [np.array(positions, '<f4'), np.array(normals, '<f4'), np.array(joints, '<u2'), np.array(weights, '<f4'),
              np.array(indices, '<u4'), inverse_bind, times, sway]
    blob, spans = b'', []
    for array in arrays:
        raw = np.ascontiguousarray(array).tobytes()
        spans.append((len(blob), len(raw)))
        blob += raw
    low, high = arrays[0].min(0).tolist(), arrays[0].max(0).tolist()
    document = GLTF2()
    document.scene = 0
    document.scenes = [Scene(nodes=[0, len(JOINTS)])]
    document.nodes = [Node(name=name, translation=[0.0, RISE[index], 0.0], children=[index + 1] if index + 1 < len(JOINTS) else None)
                      for index, name in enumerate(JOINTS)]
    document.nodes.append(Node(name='Body', mesh=0, skin=0))
    document.materials = [Material(pbrMetallicRoughness=PbrMetallicRoughness(baseColorFactor=[0.8, 0.5, 0.3, 1.0], metallicFactor=0.0, roughnessFactor=0.7))]
    document.meshes = [Mesh(primitives=[Primitive(attributes=Attributes(POSITION=0, NORMAL=1, JOINTS_0=2, WEIGHTS_0=3), indices=4, material=0)])]
    document.skins = [Skin(joints=list(range(len(JOINTS))), inverseBindMatrices=5, skeleton=0)]
    document.accessors = [
        Accessor(bufferView=0, componentType=5126, count=len(positions), type='VEC3', min=low, max=high),
        Accessor(bufferView=1, componentType=5126, count=len(normals), type='VEC3'),
        Accessor(bufferView=2, componentType=5123, count=len(joints), type='VEC4'),
        Accessor(bufferView=3, componentType=5126, count=len(weights), type='VEC4'),
        Accessor(bufferView=4, componentType=5125, count=len(indices), type='SCALAR'),
        Accessor(bufferView=5, componentType=5126, count=len(JOINTS), type='MAT4'),
        Accessor(bufferView=6, componentType=5126, count=len(times), type='SCALAR', min=[0.0], max=[1.0]),
        Accessor(bufferView=7, componentType=5126, count=len(sway), type='VEC4'),
    ]
    document.bufferViews = [BufferView(buffer=0, byteOffset=offset, byteLength=size) for offset, size in spans]
    document.buffers = [Buffer(byteLength=len(blob))]
    document.animations = [Animation(
        name=IDLE,
        samplers=[AnimationSampler(input=6, output=7, interpolation='LINEAR')],
        channels=[AnimationChannel(sampler=0, target=AnimationChannelTarget(node=node, path='rotation')) for node in (1, 2)])]
    document.set_binary_blob(blob)
    return b''.join(document.save_to_bytes())


def figure_document():
    """The parsed document of the figure, to be loaded once for each instance."""
    return parse_gltf(figure_glb())


def figure_model(document=None):
    """A ``CharacterModel`` of the figure, from ``document`` or a new one."""
    return CharacterModel(load_gltf(document=document or figure_document()))


def placed_figure(model, x, z, facing=math.pi):
    """``model`` in a ``Transform`` at ``(x, 0, z)`` turned ``facing`` radians about y."""
    return basenodes.Transform(translation=(x, 0.0, z), rotation=(0.0, 1.0, 0.0, facing), children=[model.group])
