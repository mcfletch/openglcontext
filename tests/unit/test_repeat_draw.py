"""A shape drawn after one with the same appearance does not set its material again.

The pass sorts its opaque shapes by material, so a run of shapes shares an
appearance. The first of a run sets the program up; the rest draw their mesh.
What a frame shows is the same either way, and the tests hold that against the
same scene drawn with every shape setting its own state.
"""
import numpy as np
import pytest

from OpenGLContext.passes import renderpass
from OpenGLContext.passes.pbrpass import PBRShaderProgram
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.water.surface import WaterStyle
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_depth_prepass import _quad


class _Program:
    repeatState = None


class _Mode:
    def __init__(self, program):
        self.shader_program = program
        self.shadow_pass = False
        self.visible = True


# --- what a mesh says about itself --------------------------------------------

def test_a_plain_mesh_has_a_signature():
    assert _quad().drawSignature() is not None


def test_two_meshes_of_one_kind_have_the_same_signature():
    assert _quad(x=1.0).drawSignature() == _quad(x=2.0).drawSignature()


def test_a_waving_mesh_has_none():
    mesh = _quad()
    mesh.waveStyle = WaterStyle()
    assert mesh.drawSignature() is None


def test_a_generated_texture_coordinate_gives_none():
    mesh = _quad()
    mesh.texGen = object()
    assert mesh.drawSignature() is None


# --- when a shape repeats ------------------------------------------------------

def _shape(look, mesh=None):
    return basenodes.Shape(geometry=mesh if mesh is not None else _quad(), appearance=look)


def _held(shape, look):
    program = _Program()
    program.repeatState = (look, shape.geometry.drawSignature())
    return _Mode(program)


def test_a_shape_with_the_appearance_and_signature_left_repeats():
    look = Appearance(material=PhysicalMaterial())
    shape = _shape(look)
    assert shape.repeatsDrawState(_held(shape, look))


def test_another_appearance_does_not():
    look = Appearance(material=PhysicalMaterial())
    shape = _shape(look)
    assert not shape.repeatsDrawState(_held(shape, Appearance(material=PhysicalMaterial())))


def test_another_signature_does_not():
    look = Appearance(material=PhysicalMaterial())
    shape = _shape(look)
    mode = _held(shape, look)
    mode.shader_program.repeatState = (look, ('another',))
    assert not shape.repeatsDrawState(mode)


def test_a_program_with_nothing_left_does_not():
    shape = _shape(Appearance(material=PhysicalMaterial()))
    assert not shape.repeatsDrawState(_Mode(_Program()))


@pytest.mark.parametrize('name, value', [('shadow_pass', True), ('visible', False)])
def test_a_shadow_pass_and_a_selection_pass_do_not(name, value):
    look = Appearance(material=PhysicalMaterial())
    shape = _shape(look)
    mode = _held(shape, look)
    setattr(mode, name, value)
    assert not shape.repeatsDrawState(mode)


def test_a_geometry_with_no_signature_does_not():
    look = Appearance(material=PhysicalMaterial())
    shape = basenodes.Shape(geometry=basenodes.Box(), appearance=look)
    mode = _Mode(_Program())
    mode.shader_program.repeatState = (look, ())
    assert not shape.repeatsDrawState(mode)


# --- in the pass ---------------------------------------------------------------

@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _scene():
    """Shapes of two appearances and two mesh kinds, in an order that mixes them"""
    stone = Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.6, 0.5)))
    grass = Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.7, 0.2)))
    children = []
    for index in range(16):
        mesh = _quad(x=-3.3 + 0.95 * (index % 8), y=-1.1 + 2.2 * (index // 8),
                     z=-0.4 * (index % 2), half=0.45)
        if index % 4 == 3:
            mesh.colors = np.tile(np.array([1.0, 0.2, 0.2, 1.0], 'f'), (4, 1))
        children.append(_shape(stone if index % 2 else grass, mesh))
    return children


def _frame(monkeypatch, forced_slow):
    """The scene's frame, its image and how many shapes set the program up, drawn through ``Shape.Render``

    A draw from a shape's record (:mod:`OpenGLContext.passes.shapedraw`) does not call
    ``configure_appearance``, so the repeat check under test is the one ``Shape.Render`` makes.
    """
    calls = []
    real = PBRShaderProgram.configure_appearance

    def counting(self, *args, **kwargs):
        calls.append(1)
        return real(self, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(PBRShaderProgram, 'configure_appearance', counting)
        if forced_slow:
            patched.setattr(PBRMesh, 'drawSignature', lambda self: None)
        with scene_context(_scene(), size=(96, 96), drawing={'shapeRecords': False},
                           environment={'OPENGLCONTEXT_RENDERER': 'pbr',
                                        'OPENGLCONTEXT_DEPTH_PREPASS': '0',
                                        'OPENGLCONTEXT_INSTANCING': '0'}) as context:
            for _ in range(3):
                context.OnDraw(force=1)
            calls.clear()
            image = drawn_image(context)
            return image, len(calls), renderpass.FLAT.stats.opaque


def test_a_frame_with_repeated_draws_is_the_frame_with_every_shape_setting_its_state(core, monkeypatch):
    slow_image, slow_calls, _ = _frame(monkeypatch, forced_slow=True)
    fast_image, fast_calls, drawn = _frame(monkeypatch, forced_slow=False)
    assert drawn == 16
    assert np.array_equal(fast_image, slow_image)
    assert fast_calls < slow_calls


def test_a_mesh_with_vertex_colours_between_two_without_is_drawn_with_its_colours(core, monkeypatch):
    """The mesh sets its own colour switch, so a run of one appearance may mix them"""
    image, _calls, _drawn = _frame(monkeypatch, forced_slow=False)
    red, green = image[..., 0].astype(int), image[..., 1].astype(int)
    assert ((red > 60) & (red > 1.8 * green)).sum() > 20
