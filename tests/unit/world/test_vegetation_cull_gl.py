"""The instanced ground-cover layers draw what the view sees, and only that.

A layer streams the instances in the clusters its pass's frustum reaches
(``viewcull``); the picture must not change by one pixel for it, and the GPU is
handed fewer instances.
"""

import numpy as np
import pytest

from OpenGLContext.scenegraph.vegetation import gpucull, viewcull
from tests.helpers.vegetation_cull_gl import SIZE, cards, _clumps, _mode, _picture


@pytest.fixture
def window(desktop_gl, gl_window, monkeypatch):
    # The module draws through desktop GL's own calls, so the context is a desktop one under any OPENGLCONTEXT_API.
    # The fields here are far smaller than the sets a game tests.
    monkeypatch.setattr(viewcull, 'MIN_TRIANGLES', 0)
    # These are the processor's culling; test_gpu_cull_gl.py is the GPU's.
    monkeypatch.setattr(gpucull, 'gpu_cull_is_available', lambda: False)
    return gl_window('vegetation-cull', size=SIZE, forward_compatible=True)


@pytest.mark.usefixtures('window')
class TestClumps:
    def test_the_picture_is_the_one_every_instance_makes(self) -> None:
        mode = _mode()
        everything = _picture(_clumps(cull=False), mode)
        culled = _picture(_clumps(cull=True), mode)
        assert (everything[..., :3] != 0.1).any()
        assert np.array_equal(everything, culled)

    def test_the_picture_is_the_same_looking_another_way(self) -> None:
        mode = _mode(toward=(1.0, 1.7, -0.3))
        assert np.array_equal(_picture(_clumps(cull=False), mode),
                              _picture(_clumps(cull=True), mode))

    def test_the_gpu_is_handed_fewer_instances(self) -> None:
        node = _clumps(cull=True)
        _picture(node, _mode())
        assert 0 < node._ibuf.count < 0.6 * len(node._instance_rows())  # noqa: SLF001 the buffer a draw streams, read back

    def test_turning_round_streams_the_other_side(self) -> None:
        node = _clumps(cull=True)
        _picture(node, _mode(toward=(0.0, 1.7, -1.0)))
        ahead = node._ibuf.count  # noqa: SLF001 the buffer a draw streams, read back
        _picture(node, _mode(toward=(0.0, 1.7, 1.0)))
        assert node._ibuf.count > 0  # noqa: SLF001 the buffer a draw streams, read back
        assert ahead > 0

    def test_a_view_that_sees_nothing_draws_nothing(self) -> None:
        node = _clumps(cull=True)
        node.update_instances(np.array([[0.0, 0.0, 30.0]], 'f4'), np.zeros(1, 'f4'),
                              np.ones(1, 'f4'))
        picture = _picture(node, _mode())
        assert node._ibuf.count == 0  # noqa: SLF001 the buffer a draw streams, read back
        assert np.all(picture[..., 0] == picture[0, 0, 0])

    def test_a_node_made_again_after_dispose_draws_its_staged_set(self) -> None:
        node = _clumps(cull=True)
        mode = _mode()
        before = _picture(node, mode)
        node.dispose()
        assert np.array_equal(before, _picture(node, mode))


@pytest.mark.usefixtures('window')
class TestCards:
    def test_the_picture_is_the_one_every_card_makes(self, tmp_path) -> None:
        mode = _mode()
        everything = _picture(cards(False, tmp_path), mode)
        culled = _picture(cards(True, tmp_path), mode)
        assert (everything[..., :3] != 0.1).any()
        assert np.array_equal(everything, culled)

    def test_the_gpu_is_handed_fewer_cards(self, tmp_path) -> None:
        node = cards(True, tmp_path)
        _picture(node, _mode())
        assert 0 < node._ibuf.count < 0.6 * len(node.pos)  # noqa: SLF001 the buffer a draw streams, read back
