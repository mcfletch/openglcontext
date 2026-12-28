"""What more than one test module takes from ``tests/unit/gltf/test_gltf_animation_render.py``."""

import math
import numpy as np
from pygltflib import Accessor, Animation, AnimationChannel, AnimationChannelTarget, AnimationSampler, Attributes, Buffer, BufferView, GLTF2, Material, Mesh, Node, PbrMetallicRoughness, Primitive, Scene, Skin


def cube_arrays():
    v, n, idx = [], [], []
    for nrm, quad in FACES.values():
        b = len(v)
        for p in quad:
            v.append(p)
            n.append(nrm)
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    return np.array(v, '<f4'), np.array(n, '<f4'), np.array(idx, '<u4')


FACES = {
    'px': ([1, 0, 0], [(1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)]),
    'nx': ([-1, 0, 0], [(-1, -1, 1), (-1, 1, 1), (-1, 1, -1), (-1, -1, -1)]),
    'py': ([0, 1, 0], [(-1, 1, -1), (-1, 1, 1), (1, 1, 1), (1, 1, -1)]),
    'ny': ([0, -1, 0], [(-1, -1, 1), (-1, -1, -1), (1, -1, -1), (1, -1, 1)]),
    'pz': ([0, 0, 1], [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),
    'nz': ([0, 0, -1], [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)]),
}


def spinning_cube_glb():
    v, n, idx = [], [], []
    for nrm, quad in FACES.values():
        b = len(v)
        for p in quad:
            v.append(p)
            n.append(nrm)
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    pos = np.array(v, '<f4')
    nrm = np.array(n, '<f4')
    idx = np.array(idx, '<u4')
    times = np.array([0.0, 1.0, 2.0], '<f4')

    def qy(a):
        return [0.0, math.sin(a / 2), 0.0, math.cos(a / 2)]
    rot = np.array([qy(0), qy(2.094), qy(4.188)], '<f4')

    blob, spans = b"", []
    for arr in (pos, nrm, idx, times, rot):
        raw = np.ascontiguousarray(arr).tobytes()
        spans.append((len(blob), len(raw)))
        blob += raw
    views = [BufferView(buffer=0, byteOffset=o, byteLength=l) for o, l in spans]
    acc = [
        Accessor(bufferView=0, componentType=5126, count=len(pos), type='VEC3',
                 min=pos.min(0).tolist(), max=pos.max(0).tolist()),
        Accessor(bufferView=1, componentType=5126, count=len(nrm), type='VEC3'),
        Accessor(bufferView=2, componentType=5125, count=len(idx), type='SCALAR'),
        Accessor(bufferView=3, componentType=5126, count=len(times), type='SCALAR',
                 min=[0.0], max=[2.0]),
        Accessor(bufferView=4, componentType=5126, count=len(rot), type='VEC4'),
    ]
    g = GLTF2()
    g.scene = 0
    g.scenes = [Scene(nodes=[0])]
    g.nodes = [Node(mesh=0, name='cube')]
    g.materials = [Material(pbrMetallicRoughness=PbrMetallicRoughness(
        baseColorFactor=[0.8, 0.2, 0.2, 1.0], metallicFactor=0.0, roughnessFactor=0.6))]
    g.meshes = [Mesh(primitives=[Primitive(
        attributes=Attributes(POSITION=0, NORMAL=1), indices=2, material=0)])]
    g.accessors = acc
    g.bufferViews = views
    g.buffers = [Buffer(byteLength=len(blob))]
    g.animations = [Animation(
        name='spin',
        samplers=[AnimationSampler(input=3, output=4, interpolation='LINEAR')],
        channels=[AnimationChannel(
            sampler=0, target=AnimationChannelTarget(node=0, path='rotation'))])]
    g.set_binary_blob(blob)
    return b"".join(g.save_to_bytes())


def morph_cube_glb():
    """A cube whose single morph target doubles its size at weight 1.0."""
    pos, nrm, idx = cube_arrays()
    delta = pos.copy()                        # weight 1 -> pos + pos = 2x cube
    times = np.array([0.0, 1.0], '<f4')
    wout = np.array([[0.0], [1.0]], '<f4')
    blob, spans = b"", []
    for arr in (pos, nrm, idx, delta, times, wout):
        raw = np.ascontiguousarray(arr).tobytes()
        spans.append((len(blob), len(raw)))
        blob += raw
    views = [BufferView(buffer=0, byteOffset=o, byteLength=l) for o, l in spans]
    acc = [
        Accessor(bufferView=0, componentType=5126, count=len(pos), type='VEC3',
                 min=pos.min(0).tolist(), max=pos.max(0).tolist()),
        Accessor(bufferView=1, componentType=5126, count=len(nrm), type='VEC3'),
        Accessor(bufferView=2, componentType=5125, count=len(idx), type='SCALAR'),
        Accessor(bufferView=3, componentType=5126, count=len(delta), type='VEC3',
                 min=delta.min(0).tolist(), max=delta.max(0).tolist()),
        Accessor(bufferView=4, componentType=5126, count=len(times), type='SCALAR',
                 min=[0.0], max=[1.0]),
        Accessor(bufferView=5, componentType=5126, count=len(wout), type='SCALAR'),
    ]
    prim = Primitive(attributes=Attributes(POSITION=0, NORMAL=1), indices=2,
                     material=0, targets=[{'POSITION': 3}])
    g = GLTF2()
    g.scene = 0
    g.scenes = [Scene(nodes=[0])]
    g.nodes = [Node(mesh=0, name='morphcube')]
    g.materials = [Material(pbrMetallicRoughness=PbrMetallicRoughness(
        baseColorFactor=[0.2, 0.7, 0.3, 1.0], metallicFactor=0.0, roughnessFactor=0.6))]
    g.meshes = [Mesh(primitives=[prim])]
    g.accessors = acc
    g.bufferViews = views
    g.buffers = [Buffer(byteLength=len(blob))]
    g.animations = [Animation(
        name='grow',
        samplers=[AnimationSampler(input=4, output=5, interpolation='LINEAR')],
        channels=[AnimationChannel(
            sampler=0, target=AnimationChannelTarget(node=0, path='weights'))])]
    g.set_binary_blob(blob)
    return b"".join(g.save_to_bytes())


def skinned_bar_glb():
    """A tall bar; its top half is bound to a joint that swings 90deg about Z."""
    pos, nrm, idx = cube_arrays()
    pos = pos.copy()
    pos[:, 0] *= 0.25          # thin in x/z
    pos[:, 2] *= 0.25
    pos[:, 1] += 1.0           # y now in [0, 2]
    # top vertices bind to joint B (index 1), bottom to joint A (index 0)
    ji = np.zeros((len(pos), 4), '<u2')
    ji[pos[:, 1] > 1.0, 0] = 1
    wt = np.zeros((len(pos), 4), '<f4')
    wt[:, 0] = 1.0
    ibm = np.stack([np.eye(4), np.eye(4)]).astype('<f4')
    times = np.array([0.0, 1.0], '<f4')
    a = np.pi / 2
    rot = np.array([[0, 0, 0, 1], [0, 0, np.sin(a / 2), np.cos(a / 2)]], '<f4')

    blob, spans = b"", []
    for arr in (pos.astype('<f4'), nrm, idx, ji, wt, ibm, times, rot):
        raw = np.ascontiguousarray(arr).tobytes()
        spans.append((len(blob), len(raw)))
        blob += raw
    views = [BufferView(buffer=0, byteOffset=o, byteLength=l) for o, l in spans]
    acc = [
        Accessor(bufferView=0, componentType=5126, count=len(pos), type='VEC3',
                 min=pos.min(0).tolist(), max=pos.max(0).tolist()),
        Accessor(bufferView=1, componentType=5126, count=len(nrm), type='VEC3'),
        Accessor(bufferView=2, componentType=5125, count=len(idx), type='SCALAR'),
        Accessor(bufferView=3, componentType=5123, count=len(ji), type='VEC4'),
        Accessor(bufferView=4, componentType=5126, count=len(wt), type='VEC4'),
        Accessor(bufferView=5, componentType=5126, count=2, type='MAT4'),
        Accessor(bufferView=6, componentType=5126, count=2, type='SCALAR',
                 min=[0.0], max=[1.0]),
        Accessor(bufferView=7, componentType=5126, count=2, type='VEC4'),
    ]
    prim = Primitive(attributes=Attributes(POSITION=0, NORMAL=1, JOINTS_0=3,
                                           WEIGHTS_0=4), indices=2, material=0)
    g = GLTF2()
    g.scene = 0
    g.scenes = [Scene(nodes=[0, 1])]
    g.nodes = [
        Node(mesh=0, skin=0, name='bar'),
        Node(children=[2], name='jointA'),
        Node(name='jointB'),
    ]
    g.materials = [Material(pbrMetallicRoughness=PbrMetallicRoughness(
        baseColorFactor=[0.3, 0.5, 0.9, 1.0], metallicFactor=0.0, roughnessFactor=0.6))]
    g.meshes = [Mesh(primitives=[prim])]
    g.skins = [Skin(joints=[1, 2], inverseBindMatrices=5, skeleton=1)]
    g.accessors = acc
    g.bufferViews = views
    g.buffers = [Buffer(byteLength=len(blob))]
    g.animations = [Animation(
        name='bend',
        samplers=[AnimationSampler(input=6, output=7, interpolation='LINEAR')],
        channels=[AnimationChannel(
            sampler=0, target=AnimationChannelTarget(node=2, path='rotation'))])]
    g.set_binary_blob(blob)
    return b"".join(g.save_to_bytes())
