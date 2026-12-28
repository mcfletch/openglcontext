"""GLB clump loader (:func:`load_clump_glb`) — pure CPU, no GL.

Builds a minimal in-memory ``.glb`` (single mesh, embedded PNG) and drives the
loader that the forest demo uses to pull a grass-clump mesh: accessor/bufferView
parsing, height normalization, embedded-image decode, and the optional
length-decimation hand-off.
"""

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.scenegraph.vegetation.clumps import load_clump_glb
from tests.helpers.clump_glb import glb_bytes, many_glb_bytes, ribbon, two_blades


def _write_glb(tmp_path, P, N, UV, idx):
    path = tmp_path / "clump.glb"
    path.write_bytes(glb_bytes(P, N, UV, idx))
    return str(path)


def test_loads_mesh_arrays_and_texture(tmp_path):
    P, N, UV, idx = two_blades()
    path = _write_glb(tmp_path, P, N, UV, idx)
    lp, ln, luv, lidx, tex = load_clump_glb(path, normalize_height=False)
    assert lp.shape == (len(P), 3)
    assert ln.shape == (len(N), 3)
    assert luv.shape == (len(UV), 2)
    assert lidx.shape == (len(idx),)
    assert isinstance(tex, Image.Image) and tex.mode == "RGBA"


def test_normalize_height_makes_unit_tall_base_at_zero(tmp_path):
    # Raise the whole clump so base != 0 and height != 1 before normalizing.
    P, N, UV, idx = two_blades()
    P = [(x, y + 3.0, z) for (x, y, z) in P]       # shift up
    P = [(x, y * 4.0, z) for (x, y, z) in P]       # and make it 4x tall-ish
    path = _write_glb(tmp_path, P, N, UV, idx)
    lp, _n, _uv, _idx, _tex = load_clump_glb(path, normalize_height=True)
    assert lp[:, 1].min() == pytest.approx(0.0, abs=1e-6)
    assert lp[:, 1].max() == pytest.approx(1.0, abs=1e-6)


def test_length_samples_decimates_triangles(tmp_path):
    P, N, UV, idx = two_blades()
    path = _write_glb(tmp_path, P, N, UV, idx)
    _p_full, _n, _uv, idx_full, _t = load_clump_glb(path, length_samples=None)
    _p, _n2, _uv2, idx_dec, _t2 = load_clump_glb(path, length_samples=3)
    assert len(idx_dec) < len(idx_full)            # rings collapsed -> fewer tris
    assert len(idx_dec) % 3 == 0                    # still whole triangles


class TestOneFileHoldsEveryRungOfAPlant:
    """A baked plant is several meshes against one texture.

    A 1k cutout texture is about a megabyte; a file per variant and rung would
    carry it over and over. So the variants and the near/far rungs live in one
    file and are chosen by name or by index.
    """

    def _plant(self, tmp_path):
        near = two_blades()
        coarse = ribbon(n_rings=3)
        path = tmp_path / "fern.glb"
        path.write_bytes(many_glb_bytes([
            ("fern_a_near", *near), ("fern_a_far", *coarse)]))
        return str(path)

    def test_the_first_mesh_is_what_it_reads_by_default(self, tmp_path) -> None:
        path = self._plant(tmp_path)
        assert len(load_clump_glb(path)[3]) \
            == len(load_clump_glb(path, mesh=0)[3])

    def test_a_rung_can_be_asked_for_by_index(self, tmp_path) -> None:
        path = self._plant(tmp_path)
        assert len(load_clump_glb(path, mesh=1)[3]) \
            < len(load_clump_glb(path, mesh=0)[3])

    def test_a_rung_can_be_asked_for_by_name(self, tmp_path) -> None:
        path = self._plant(tmp_path)
        np.testing.assert_array_equal(load_clump_glb(path, mesh='fern_a_far')[3],
                                      load_clump_glb(path, mesh=1)[3])

    def test_every_rung_reads_the_same_texture(self, tmp_path) -> None:
        path = self._plant(tmp_path)
        assert load_clump_glb(path, mesh=0)[4].tobytes() \
            == load_clump_glb(path, mesh=1)[4].tobytes()

    def test_a_name_the_file_does_not_have_says_what_it_does(self,
                                                             tmp_path) -> None:
        path = self._plant(tmp_path)
        with pytest.raises(KeyError) as raised:
            load_clump_glb(path, mesh='fern_b_near')
        assert 'fern_a_near' in str(raised.value)      # names what there is


    @pytest.mark.parametrize('index', [-1, 2, 9])
    def test_a_position_the_file_does_not_have_says_what_it_does(
            self, tmp_path, index) -> None:
        path = self._plant(tmp_path)
        with pytest.raises(KeyError) as raised:
            load_clump_glb(path, mesh=index)
        assert 'fern_a_near' in str(raised.value)


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
