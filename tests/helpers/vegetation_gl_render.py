"""What more than one test module takes from ``tests/unit/world/test_vegetation_gl_render.py``."""

import numpy as np
from PIL import Image


def species_npz(tmp_path):
    """Minimal one-triangle species (opaque + foliage parts) for InstancedMeshLOD."""
    P = np.array([[0, 0, 0], [1, 0, 0], [0, 2, 0]], 'f4')
    N = np.tile(np.array([0, 0, 1], 'f4'), (3, 1))
    U = np.array([[0, 0], [1, 0], [0, 1]], 'f4')
    I = np.array([0, 1, 2], np.uint32)
    npz = tmp_path / "tree.npz"
    np.savez(str(npz), oP=P, oN=N, oU=U, oI=I, bP=P, bN=N, bU=U, bI=I)
    otex = tmp_path / "bark.png"
    Image.new("RGBA", (4, 4), (90, 60, 40, 255)).save(otex)
    btex = tmp_path / "leaf.png"
    Image.new("RGBA", (4, 4), (40, 120, 40, 255)).save(btex)
    return dict(npz=str(npz), o_keys=("oP", "oN", "oU", "oI"), o_tex=str(otex),
                b_keys=("bP", "bN", "bU", "bI"), b_tex=str(btex))
