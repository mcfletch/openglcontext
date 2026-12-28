"""What more than one test module takes from ``tests/unit/passes/test_ibl_cubemap_render.py``."""

import numpy as np
from pygltflib import Accessor, Attributes, Buffer, BufferView, GLTF2, Material, Mesh, Node, PbrMetallicRoughness, Primitive, Scene


def uv_sphere(rings=24, sectors=48):
    verts, idx = [], []
    for i in range(rings + 1):
        phi = np.pi * i / rings
        for j in range(sectors + 1):
            th = 2 * np.pi * j / sectors
            verts.append((np.sin(phi) * np.cos(th), np.cos(phi), np.sin(phi) * np.sin(th)))
    for i in range(rings):
        for j in range(sectors):
            a = i * (sectors + 1) + j
            b = a + sectors + 1
            # CCW/outward winding (front faces face out); a reversed winding here
            # hid an env-reflection Y-flip because the mesh rendered inside-out.
            idx += [a, a + 1, b, a + 1, b + 1, b]
    p = np.array(verts, '<f4')
    return p, p.copy(), np.array(idx, '<u4')


def mirror_glb():
    pos, nrm, idx = uv_sphere()
    blob, spans = b"", []
    for arr in (pos, nrm, idx):
        raw = np.ascontiguousarray(arr).tobytes()
        blob += b"\x00" * ((-len(blob)) % 4)
        spans.append((len(blob), len(raw)))
        blob += raw
    views = [BufferView(buffer=0, byteOffset=o, byteLength=l) for o, l in spans]
    acc = [
        Accessor(bufferView=0, componentType=5126, count=len(pos), type='VEC3',
                 min=pos.min(0).tolist(), max=pos.max(0).tolist()),
        Accessor(bufferView=1, componentType=5126, count=len(nrm), type='VEC3'),
        Accessor(bufferView=2, componentType=5125, count=len(idx), type='SCALAR'),
    ]
    g = GLTF2()
    g.scene = 0
    g.scenes = [Scene(nodes=[0])]
    g.nodes = [Node(mesh=0)]
    g.meshes = [Mesh(primitives=[Primitive(
        attributes=Attributes(POSITION=0, NORMAL=1), indices=2, material=0)])]
    g.materials = [Material(pbrMetallicRoughness=PbrMetallicRoughness(
        baseColorFactor=[1, 1, 1, 1], metallicFactor=1.0, roughnessFactor=0.05))]
    g.accessors = acc
    g.bufferViews = views
    g.buffers = [Buffer(byteLength=len(blob))]
    g.set_binary_blob(blob)
    return b"".join(g.save_to_bytes())
