"""What more than one test module takes from ``tests/unit/scenegraph/test_clump_glb.py``."""

import io
import json
import numpy as np
import struct
from PIL import Image


def glb_bytes(P, N, UV, idx):
    """Pack arrays + a tiny PNG into a valid single-mesh binary glTF."""
    P = np.asarray(P, '<f4')
    N = np.asarray(N, '<f4')
    UV = np.asarray(UV, '<f4')
    idx = np.asarray(idx, '<u4')
    png = io.BytesIO()
    Image.new("RGBA", (2, 2), (40, 120, 40, 255)).save(png, format="PNG")
    png_bytes = png.getvalue()

    blobs = [P.tobytes(), N.tobytes(), UV.tobytes(), idx.tobytes(), png_bytes]
    bin_data = bytearray()
    real_offsets = []
    for blob in blobs:
        real_offsets.append(len(bin_data))
        bin_data += blob
        while len(bin_data) % 4:                    # keep 4-byte alignment
            bin_data += b'\x00'

    n = len(P)
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": real_offsets[0], "byteLength": len(blobs[0])},
            {"buffer": 0, "byteOffset": real_offsets[1], "byteLength": len(blobs[1])},
            {"buffer": 0, "byteOffset": real_offsets[2], "byteLength": len(blobs[2])},
            {"buffer": 0, "byteOffset": real_offsets[3], "byteLength": len(blobs[3])},
            {"buffer": 0, "byteOffset": real_offsets[4], "byteLength": len(png_bytes)},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": n, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5126, "count": n, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": n, "type": "VEC2"},
            {"bufferView": 3, "componentType": 5125, "count": len(idx), "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{
            "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
            "indices": 3}]}],
        "images": [{"bufferView": 4, "mimeType": "image/png"}],
    }
    json_bytes = json.dumps(gltf).encode("utf-8")
    while len(json_bytes) % 4:
        json_bytes += b' '
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_data)
    out = bytearray()
    out += struct.pack('<III', 0x46546C67, 2, total)
    out += struct.pack('<II', len(json_bytes), 0x4E4F534A) + json_bytes
    out += struct.pack('<II', len(bin_data), 0x004E4942) + bytes(bin_data)
    return bytes(out)


def ribbon(n_rings=6, y0=0.0, x=0.0):
    """A single blade ribbon: n_rings cross-pairs stacked in +y, UV.v 0..1."""
    P, N, UV, idx = [], [], [], []
    base = 0
    for r in range(n_rings):
        v = r / (n_rings - 1)
        P += [(x - 0.05, y0 + v, 0.0), (x + 0.05, y0 + v, 0.0)]
        N += [(0, 0, 1), (0, 0, 1)]
        UV += [(0.0, v), (1.0, v)]
        if r > 0:
            a, b_, c, d = base - 2, base - 1, base, base + 1
            idx += [a, b_, c, b_, d, c]
        base += 2
    return P, N, UV, idx


def two_blades():
    P1, N1, UV1, I1 = ribbon(x=0.0)
    P2, N2, UV2, I2 = ribbon(x=1.0)
    off = len(P1)
    P = P1 + P2
    N = N1 + N2
    UV = UV1 + UV2
    idx = I1 + [i + off for i in I2]
    return P, N, UV, idx


def many_glb_bytes(parts):
    """Pack several named meshes against ONE embedded PNG.

    What a baked plant is: every variant of it and every geometry rung, sharing
    the one cutout texture they were all scanned from.
    """
    png = io.BytesIO()
    Image.new("RGBA", (2, 2), (40, 120, 40, 255)).save(png, format="PNG")
    png_bytes = png.getvalue()

    data, views, accessors, meshes = bytearray(), [], [], []

    def view(blob):
        views.append({"buffer": 0, "byteOffset": len(data),
                      "byteLength": len(blob)})
        data.extend(blob)
        while len(data) % 4:
            data.append(0)
        return len(views) - 1

    for name, P, N, UV, idx in parts:
        P = np.asarray(P, '<f4')
        N = np.asarray(N, '<f4')
        UV = np.asarray(UV, '<f4')
        idx = np.asarray(idx, '<u4')
        first = len(accessors)
        for blob, kind, count in ((P.tobytes(), "VEC3", len(P)),
                                  (N.tobytes(), "VEC3", len(N)),
                                  (UV.tobytes(), "VEC2", len(UV))):
            accessors.append({"bufferView": view(blob), "componentType": 5126,
                              "count": count, "type": kind})
        accessors.append({"bufferView": view(idx.tobytes()),
                          "componentType": 5125, "count": len(idx),
                          "type": "SCALAR"})
        meshes.append({"name": name, "primitives": [{
            "attributes": {"POSITION": first, "NORMAL": first + 1,
                           "TEXCOORD_0": first + 2},
            "indices": first + 3}]})
    image_view = view(png_bytes)

    gltf = {"asset": {"version": "2.0"},
            "buffers": [{"byteLength": len(data)}], "bufferViews": views,
            "accessors": accessors, "meshes": meshes,
            "images": [{"bufferView": image_view, "mimeType": "image/png"}]}
    js = json.dumps(gltf).encode("utf-8")
    while len(js) % 4:
        js += b' '
    out = bytearray()
    out += struct.pack('<III', 0x46546C67, 2,
                       12 + 8 + len(js) + 8 + len(data))
    out += struct.pack('<II', len(js), 0x4E4F534A) + js
    out += struct.pack('<II', len(data), 0x004E4942) + bytes(data)
    return bytes(out)
