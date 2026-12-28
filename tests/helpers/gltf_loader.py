"""What more than one test module takes from ``tests/unit/gltf/test_gltf_loader.py``."""

import numpy as np
from pygltflib import Accessor, Attributes, Buffer, BufferView, GLTF2, Material, Mesh, Node, PbrMetallicRoughness, Primitive, Scene


def triangle_glb(indices=True):
    pos = np.array([[0, 0, 0], [2, 0, 0], [0, 2, 0]], dtype=np.float32)
    blob = pos.tobytes()
    accessors = [Accessor(bufferView=0, componentType=5126, count=3, type='VEC3',
                          max=pos.max(0).tolist(), min=pos.min(0).tolist())]
    views = [BufferView(buffer=0, byteOffset=0, byteLength=pos.nbytes)]
    attrs = Attributes(POSITION=0)
    prim_idx = None
    if indices:
        idx = np.array([0, 1, 2], dtype=np.uint32)
        views.append(BufferView(buffer=0, byteOffset=len(blob), byteLength=idx.nbytes))
        accessors.append(Accessor(bufferView=1, componentType=5125, count=3, type='SCALAR'))
        blob += idx.tobytes()
        prim_idx = 1

    g = GLTF2()
    g.scene = 0
    g.scenes = [Scene(nodes=[0])]
    g.nodes = [Node(mesh=0)]
    g.materials = [Material(pbrMetallicRoughness=PbrMetallicRoughness(
        baseColorFactor=[0.2, 0.8, 0.3, 0.5], metallicFactor=0.25, roughnessFactor=0.6),
        emissiveFactor=[0.1, 0.0, 0.0], alphaMode='BLEND', doubleSided=True)]
    g.meshes = [Mesh(primitives=[Primitive(attributes=attrs, indices=prim_idx, material=0)])]
    g.accessors = accessors
    g.bufferViews = views
    g.buffers = [Buffer(byteLength=len(blob))]
    g.set_binary_blob(blob)
    return b"".join(g.save_to_bytes())
