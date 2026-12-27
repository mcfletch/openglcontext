"""The lit program of a frame is compiled once, with the settings the frame is drawn with."""
import traceback

import pytest

from OpenGLContext.passes import pbrpass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import scene_context
from tests.unit.test_lazy_shadows import _scene


@pytest.fixture
def base_compiles(monkeypatch):
    """The compiles of the base lit program, one entry for each, as ``compile`` or something else made it"""
    made = []
    real = pbrpass._compile_shadow_frag

    def counted(vertex, fragment, *args, **kwargs):
        if fragment == 'pbr.frag' and any(frame.name == 'compile' for frame in traceback.extract_stack()):
            made.append(tuple(frame.name for frame in traceback.extract_stack()))
        return real(vertex, fragment, *args, **kwargs)
    monkeypatch.setattr(pbrpass, '_compile_shadow_frag', counted)
    return made


def _lamps():
    return [basenodes.PointLight(location=(x * 0.7 - 6, 1.5, z * 0.7 - 6), intensity=20.0, radius=3.0)
            for x in range(14) for z in range(14)]


def test_a_scene_with_listed_lights_and_eager_shadow_reads_compiles_the_base_program_once(base_compiles):
    with scene_context(_scene('all') + _lamps(), size=(96, 96), shaderFeatures='auto', shadowing={'mapReads': 'eager'}) as context:
        for _ in range(3):
            context.OnDraw(force=1)
    assert len(base_compiles) == 1
