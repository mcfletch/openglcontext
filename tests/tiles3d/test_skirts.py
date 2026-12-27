"""Skirts hide the seams between levels of detail."""
import numpy as np

from OpenGLContext.loaders.tiles3d import procedural as P


def test_skirt_adds_geometry_below_the_surface():
    plain = P.terrain_patch(0, 400, 0, 400, 17, skirt_depth=0.0)
    skirted = P.terrain_patch(0, 400, 0, 400, 17, skirt_depth=30.0)
    assert len(skirted[0]) > len(plain[0])          # more vertices
    assert len(skirted[3]) > len(plain[3])          # more indices (skirt quads)
    # The skirt reaches below the lowest surface vertex.
    assert skirted[0][:, 1].min() < plain[0][:, 1].min() - 1.0


def test_skirt_only_lowers_the_border():
    skirted = P.terrain_patch(0, 400, 0, 400, 17, skirt_depth=30.0)
    plain = P.terrain_patch(0, 400, 0, 400, 17, skirt_depth=0.0)
    # The original grid vertices are unchanged; only appended skirt verts are lower.
    assert np.allclose(skirted[0][:len(plain[0])], plain[0])
