"""Light a scene's author stored in it (a lightmap, a ``LightProbeGrid``) under traced bounce light, which leaves it as it is.

Each scene has no light but the stored light, or a weak one, so a picture without it is dark.
"""
import os

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.bin.x3d_regression import default_samples_root  # noqa: E402 after the skip
from OpenGLContext.loaders.loader import Loader  # noqa: E402 after the skip
from OpenGLContext.passes.device import probegridbuffers  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: E402 after the skip


def picture(node, **definition):
    """The sample document of ``node`` as Vulkan draws it on the CPU"""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    scene = Loader.load(os.path.join(default_samples_root(), node + '.x3d'))
    with scene_context(scene, size=(160, 120), api='vulkan', software=True, toneMapping='none', **definition) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        return settled_image(context, limit=3000).astype(float)


@pytest.mark.parametrize('node', ['Lightmap', 'LightProbeGrid'])
def test_the_stored_light_is_kept(node):
    stored = picture(node)
    traced = picture(node, gi={'method': 'rays', 'far': 0.0})
    assert stored.mean() > 10
    lit = stored.max(axis=2) > 20
    assert np.abs(traced - stored)[lit].mean() < 3, 'the light that was stored is not what lights the surface'


class TestWhichGridsLightATracedFrame:
    @pytest.fixture
    def asked(self, monkeypatch):
        """What the grid's state is asked for: ``(declared, whether the engine lays one of its own)``"""
        grid = probegridbuffers.DeviceProbeGrid.__new__(probegridbuffers.DeviceProbeGrid)

        class State:
            def paths(self, declared, automatic, generation, box):
                return declared, automatic
        grid.state = State()
        monkeypatch.setattr(probegridbuffers.renderoptions, 'option_flag', lambda context, name: True)
        return lambda declared, traced: grid.paths(None, None, declared, 0, traced=traced)

    def test_a_grid_of_the_scene_s_own_does(self, asked):
        assert asked(['a grid'], True) == (['a grid'], False)

    def test_the_engine_s_does_not(self, asked):
        assert asked([], True) == ([], False)
        assert asked([], False) == ([], True)
