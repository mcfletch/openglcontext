"""What a frame whose shapes are drawn through ``Shape.Render`` asks of the pass for each shape.

A frame with zones, scoped lights, local fog, clip planes, a baked light grid or picking draws every
shape through ``Shape.Render``, which sets for itself what a draw from a record compares. A frame of that
kind with none of those in play, and a draw that is not picking, asks the pass for none of them.
"""
import numpy as np
import pytest
from vrml.x3d import nodes as x3d

from OpenGLContext.passes import renderpass
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.passes.shaderpass import VRML97ShaderProgram
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_depth_prepass import _quad

ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0', 'OPENGLCONTEXT_INSTANCING': '0',
               'OPENGLCONTEXT_SHAPE_RECORDS': '0'}
PER_SHAPE_STATE = ('applyZones', 'applyLightGrid', 'applyPlanarReflection', '_writeShapeId', '_restoreShapeId')


@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _scene(count=12, extra=(), looks=3):
    appearances = [Appearance(material=PhysicalMaterial(baseColor=(0.2 + 0.3 * i, 0.6, 0.3))) for i in range(looks)]
    shapes = [basenodes.Shape(geometry=_quad(x=-2.4 + 4.8 * i / count, half=2.4 / count), appearance=appearances[i % looks])
              for i in range(count)]
    return [*extra, *shapes]


def _warm(context, frames=4):
    for _ in range(frames):
        context.OnDraw(force=1)


class _Counted:
    """Counts the calls the pass receives of the named methods while the test lasts"""

    def __init__(self, monkeypatch, *names):
        self.counts = dict.fromkeys(names, 0)
        for name in names:
            self._wrap(monkeypatch, name)

    def _wrap(self, monkeypatch, name):
        real = getattr(FlatPass, name)
        counts = self.counts

        def counting(*args, **kwargs):
            counts[name] += 1
            return real(*args, **kwargs)

        monkeypatch.setattr(FlatPass, name, counting)


def test_a_frame_with_no_zones_grid_clips_fog_or_mirrors_asks_for_none_of_them(core, monkeypatch):
    with scene_context(_scene(), size=(96, 96), environment=ENVIRONMENT) as context:
        _warm(context)
        counted = _Counted(monkeypatch, *PER_SHAPE_STATE)
        context.OnDraw(force=1)
        assert renderpass.FLAT.stats.opaque == 12
        assert counted.counts == dict.fromkeys(PER_SHAPE_STATE, 0)


def test_a_clip_plane_enabled_after_quiet_frames_clips_the_next_one(core):
    plane = x3d.ClipPlane(plane=(0, 1, 0, 0), enabled=False)
    children = [basenodes.Viewpoint(position=(0, 0, 6)), plane, *_scene()]
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        _warm(context)
        whole = drawn_image(context).astype(int)
        plane.enabled = True
        clipped = drawn_image(context).astype(int)
        plane.enabled = False
        restored = drawn_image(context).astype(int)
    height = whole.shape[0]
    assert whole[: height // 2].sum() > 0
    assert clipped[height // 2:].sum() < whole[height // 2:].sum()
    assert np.array_equal(restored, whole)


def test_an_unchanged_int_or_float_uniform_is_answered_from_the_uniform_cache(core, monkeypatch):
    asked = []
    real = VRML97ShaderProgram._uniform_unchanged

    def counting(self, program, name, value):
        asked.append(name)
        return real(self, program, name, value)

    with scene_context(_scene(), size=(96, 96), environment=ENVIRONMENT) as context:
        _warm(context)
        shader = renderpass.FLAT.shader_program
        shader.use(lit=True)
        shader._set_uniform1i('unlit', 1)
        shader._set_uniform1f('shininess', 0.5)
        monkeypatch.setattr(VRML97ShaderProgram, '_uniform_unchanged', counting)
        shader._set_uniform1i('unlit', 1)
        shader._set_uniform1f('shininess', 0.5)
        assert not asked
        shader._set_uniform1i('unlit', 0)
        shader._set_uniform1f('shininess', 0.25)
        assert asked == ['unlit', 'shininess']
        shader._set_uniform1i('unlit', 0)
        assert asked == ['unlit', 'shininess']


def test_a_frame_of_unskinned_meshes_never_asks_for_the_joint_palette(core, monkeypatch):
    from OpenGLContext.scenegraph import skinning
    asked = []
    real = skinning.palette_for

    def counting(mode):
        asked.append(mode)
        return real(mode)

    monkeypatch.setattr(skinning, 'palette_for', counting)
    with scene_context(_scene(count=10), size=(96, 96), environment=ENVIRONMENT) as context:
        _warm(context)
        asked.clear()
        context.OnDraw(force=1)
        assert renderpass.FLAT.stats.opaque == 10
    assert not asked


def test_a_run_of_plain_meshes_does_not_set_their_state_again(core, monkeypatch):
    from OpenGLContext.passes.pbrpass import PBRShaderProgram
    set_calls = []
    for name in ('set_skinning', 'set_vertex_color', 'set_fog_depths'):
        real = getattr(PBRShaderProgram, name)
        monkeypatch.setattr(PBRShaderProgram, name,
                            lambda self, *args, _real=real, _name=name, **kw:
                            set_calls.append(_name) or _real(self, *args, **kw))
    with scene_context(_scene(count=20, looks=2), size=(96, 96), environment=ENVIRONMENT) as context:
        _warm(context)
        set_calls.clear()
        context.OnDraw(force=1)
        assert renderpass.FLAT.stats.opaque == 20
    assert len(set_calls) <= 3


def test_a_mesh_with_vertex_colours_between_plain_ones_still_sets_its_switch(core):
    children = _scene(count=9, looks=1)
    children[4].geometry.colors = np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f'), (4, 1))
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        _warm(context)
        image = drawn_image(context).astype(int)
    red, green = image[..., 0], image[..., 1]
    assert ((red > 60) & (red > 1.8 * green)).sum() > 10
