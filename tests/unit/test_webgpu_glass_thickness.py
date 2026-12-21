"""The thickness glass is drawn with on WebGPU and Vulkan: the declared one, or the measured one where that is less.

The device pass draws the back faces of the frame's glass into a target of their own before the glass is lit, and a glass
fragment is drawn with the smaller of its declared thickness and its distance to the back face behind it, as the GL pass
draws it (``tests/unit/test_transmission_thickness.py``).  Which draws are drawn there and which read it, and the rule a
fragment follows, are plain functions of :mod:`~OpenGLContext.passes.webgpuglass`; the scenes below draw them.
"""
import math

import numpy as np
import pytest

from OpenGLContext.passes import webgpuglass as glass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context


class TestBackFacePoint:
    def test_a_recorded_texel_is_its_point(self):
        assert glass.back_face_point((0.5, -0.25, -4.0, 1.0)) == pytest.approx((0.5, -0.25, -4.0))

    def test_a_cleared_texel_records_none(self):
        assert glass.back_face_point((0.0, 0.0, 0.0, 0.0)) is None


class TestMeasuredThickness:
    """The rule of ``_lit_environment.slang``'s ``measured_thickness``, over a texel of the back-face target"""

    FRONT = (0.0, 0.0, -3.0)

    def test_a_thin_shell_is_its_wall(self):
        assert glass.measured_thickness(5.0, self.FRONT, (0.0, 0.0, -3.02, 1.0)) == pytest.approx(0.02)

    def test_the_distance_is_along_the_ray(self):
        assert glass.measured_thickness(9.0, self.FRONT, (0.3, 0.4, -4.2, 1.0)) == pytest.approx(math.sqrt(0.09 + 0.16 + 1.44))

    def test_a_declared_thickness_less_than_the_depth_is_kept(self):
        assert glass.measured_thickness(0.5, self.FRONT, (0.0, 0.0, -5.0, 1.0)) == 0.5

    def test_a_cleared_texel_keeps_the_declared_thickness(self):
        assert glass.measured_thickness(2.5, self.FRONT, (0.0, 0.0, 0.0, 0.0)) == 2.5

    def test_a_back_face_nearer_than_the_fragment_keeps_the_declared_thickness(self):
        assert glass.measured_thickness(2.5, self.FRONT, (0.0, 0.0, -1.0, 1.0)) == 2.5

    def test_a_back_facing_fragment_keeps_the_declared_thickness(self):
        assert glass.measured_thickness(2.5, self.FRONT, (0.0, 0.0, -4.0, 1.0), front_facing=False) == 2.5


class _Draw:
    def __init__(self, kind='mesh', glass=True, scatters=False, wire=None, clipped=False, blended=False, pick=False):
        self.kind, self.glass, self.scatters, self.wire, self.clipped = kind, glass, scatters, wire, clipped
        self.blended, self.pick = blended, pick


class TestWhichDraws:
    def test_the_triangles_of_glass_are_drawn_as_back_faces(self):
        draws = [_Draw(), _Draw(scatters=True)]
        assert glass.back_face_draws(draws) == draws

    @pytest.mark.parametrize('draw', [_Draw(glass=False), _Draw(kind='line'), _Draw(kind='point'), _Draw(wire='line'), _Draw(clipped=True)],
                             ids=['not glass', 'lines', 'points', 'edges', 'clipped'])
    def test_what_has_no_volume_to_measure_is_not(self, draw):
        assert glass.back_face_draws([draw]) == []

    def test_glass_reads_the_back_faces(self):
        assert glass.measures(_Draw())

    @pytest.mark.parametrize('draw', [_Draw(glass=False), _Draw(scatters=True), _Draw(blended=True), _Draw(pick=True)],
                             ids=['not glass', 'scatters', 'blended', 'pick'])
    def test_a_draw_that_does_not(self, draw):
        """Glass that scatters light beneath its surface reads the scatter buffer in the binding the back faces take"""
        assert not glass.measures(draw)


# -- scenes ---------------------------------------------------------------
STRONG_TINT = {'attenuationColor': (0.1, 0.5, 0.1), 'attenuationDistance': 1.0}


def _wall():
    material = basenodes.Material(diffuseColor=(0.9, 0.9, 0.9))
    return basenodes.Transform(translation=(0.0, 0.0, -3.0), children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=material), geometry=basenodes.Box(size=(8.0, 8.0, 0.2)))])


def _block(depth, front=0.5, **material):
    """A closed box of transmissive material whose front face is at z = ``front``"""
    fields = {'baseColor': (1.0, 1.0, 1.0), 'roughness': 0.05, 'metallic': 0.0, 'transmission': 1.0, **material}
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(**fields)),
                            geometry=basenodes.Box(size=(3.0, 3.0, depth)))
    return basenodes.Transform(translation=(0.0, 0.0, front - depth / 2.0), children=[shape])


@pytest.fixture(params=['webgpu', 'vulkan'])
def api(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    return request.param


def _centre(api, *children):
    scene = [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0),
             basenodes.DirectionalLight(direction=(-1, -1, -1), intensity=1.0, shadows=False), _wall(), *children]
    with scene_context(scene, size=(48, 48), api=api, ibl='off', transmission='full') as context:
        for _ in range(3):
            image = drawn_image(context)
    return image[20:28, 20:28].reshape(-1, image.shape[2])[:, :3].astype(float).mean(axis=0)


def test_a_thin_pane_declared_thick_is_nearly_clear(api):
    """A closed slab 2 cm deep declared 5 m thick: the measured wall wins"""
    bare = _centre(api)
    pane = _centre(api, _block(0.02, thickness=5.0, **STRONG_TINT))
    assert bare.min() > 80, bare
    assert (pane > 0.8 * bare).all(), (bare, pane)


def test_a_solid_block_declared_thinner_keeps_its_declared_tint(api):
    """A block 2 m deep declared 0.5 m thick is tinted as a block 0.6 m deep declared the same"""
    deep = _centre(api, _block(2.0, thickness=0.5, **STRONG_TINT))
    shallow = _centre(api, _block(0.6, thickness=0.5, **STRONG_TINT))
    assert deep[1] > 1.5 * deep[0], deep
    assert np.abs(deep - shallow).max() < 6.0, (deep, shallow)



def _back_faces_made(api, *children, transmission='full'):
    """Whether the pass made the back faces of the glass over two frames of ``children``"""
    scene = [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), _wall(), *children]
    with scene_context(scene, size=(48, 48), api=api, ibl='off', transmission=transmission) as context:
        for _ in range(2):
            drawn_image(context)
        return context._webgpuPass._back_faces is not None  # noqa: SLF001 the pass's own target, which this test is about


def test_a_frame_with_no_glass_draws_no_back_faces(api):
    assert not _back_faces_made(api)
    assert _back_faces_made(api, _block(0.5, thickness=1.0))


def test_blended_glass_draws_no_back_faces(api):
    assert not _back_faces_made(api, _block(0.5, thickness=1.0), transmission='blend')


def test_a_device_that_cannot_render_the_target_keeps_the_declared_thickness(api, monkeypatch):
    """The scatter buffer's format is the back faces'; where the device cannot render to it, the pane is tinted as declared"""
    from OpenGLContext.passes import webgpupass

    fit = webgpupass.WebGPUPass._fit

    def unfit(self, device):
        fit(self, device)
        self._scatter_fits = False  # noqa: SLF001 the capability the branch reads

    monkeypatch.setattr(webgpupass.WebGPUPass, '_fit', unfit)
    bare = _centre(api)
    pane = _centre(api, _block(0.02, thickness=5.0, **STRONG_TINT))
    assert pane[0] < 0.2 * bare[0], (bare, pane)
