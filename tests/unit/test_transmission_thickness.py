"""The thickness glass is drawn with: the declared one, or the measured one where that is less.

KHR_materials_volume gives a material's thickness as a number, and a file
converted from another format may give a thin pane the thickness of its
longest side. The desktop GL pass measures the distance from each glass
fragment to the nearest back face behind it and draws the glass with the
smaller of the two (``docs/pbr.rst``). The arithmetic is
:func:`~OpenGLContext.passes.transmission.eye_point_from_depth` and
:func:`~OpenGLContext.passes.transmission.measured_thickness`, which
``pbr.frag`` repeats; the scenes below draw it.
"""
import math

import numpy as np
import pytest
from OpenGL.GL import glIsTexture
from vrml.vrml97 import transformmatrix

from OpenGLContext.passes import transmission
from OpenGLContext.passes.pbrpass import (
    PBR_TEXTURE_BITS, SLOT_BASE, SLOT_LIGHTMAP, DrawSlots, transmission_depth_slot_free,
)
from OpenGLContext.passes.transmission import (
    TransmissionBackdrops, TransmissionBuffer, back_face_geometry, eye_point_from_depth, measured_thickness,
)
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import gl_available
from OpenGLContext.testing.scenes import drawn_image, scene_context


def _window_point(projection, point):
    """Where ``point`` (eye space) lands: its position in the view, 0 to 1, and its window depth"""
    clip = np.array([*point, 1.0]) @ np.asarray(projection, dtype=float)
    ndc = clip[:3] / clip[3]
    return (ndc[0] * 0.5 + 0.5, ndc[1] * 0.5 + 0.5), ndc[2] * 0.5 + 0.5


PERSPECTIVE = transformmatrix.perspectiveMatrix(math.radians(60.0), 1.5, 0.1, 500.0)
ORTHOGRAPHIC = transformmatrix.orthoMatrix(-4.0, 4.0, -3.0, 3.0, 0.5, 80.0)


def _jittered(projection):
    """``projection`` moved by a fraction of a pixel, as temporal anti-aliasing draws it"""
    matrix = np.array(projection, dtype=float)
    matrix[2][0] += 0.0007
    matrix[2][1] -= 0.0004
    return matrix


class TestEyePointFromDepth:
    @pytest.mark.parametrize('projection', [PERSPECTIVE, ORTHOGRAPHIC, _jittered(PERSPECTIVE)],
                             ids=['perspective', 'orthographic', 'jittered'])
    @pytest.mark.parametrize('point', [(0.0, 0.0, -1.0), (0.4, -0.3, -2.5), (-1.2, 0.8, -7.0), (2.0, 1.0, -40.0)])
    def test_a_point_comes_back_from_where_it_lands(self, projection, point):
        uv, depth = _window_point(projection, point)
        found = eye_point_from_depth(projection, uv, depth)
        assert np.allclose(found, point, rtol=1e-6, atol=1e-6), (found, point)

    def test_the_far_plane_is_at_the_far_distance(self):
        found = eye_point_from_depth(PERSPECTIVE, (0.5, 0.5), 1.0)
        assert found[2] == pytest.approx(-500.0, rel=1e-3)   # the matrix is single precision


class TestMeasuredThickness:
    FRONT = (0.0, 0.0, -3.0)

    def test_a_thin_shell_is_its_wall(self):
        assert measured_thickness(5.0, self.FRONT, (0.0, 0.0, -3.02)) == pytest.approx(0.02)

    def test_a_declared_thickness_less_than_the_depth_is_kept(self):
        assert measured_thickness(0.5, self.FRONT, (0.0, 0.0, -5.0)) == 0.5

    def test_the_distance_is_along_the_ray_not_the_axis(self):
        assert measured_thickness(9.0, self.FRONT, (0.3, 0.4, -3.0 - 1.2)) == pytest.approx(math.sqrt(0.09 + 0.16 + 1.44))

    def test_no_back_face_keeps_the_declared_thickness(self):
        assert measured_thickness(2.5, self.FRONT, None) == 2.5

    def test_a_back_face_in_front_of_the_fragment_keeps_the_declared_thickness(self):
        """The nearest back face belongs to other glass, nearer the eye than this fragment"""
        assert measured_thickness(2.5, self.FRONT, (0.0, 0.0, -1.0)) == 2.5

    def test_a_back_facing_fragment_keeps_the_declared_thickness(self):
        """A two-sided surface drawn from behind is the back face the pass recorded"""
        assert measured_thickness(2.5, self.FRONT, (0.0, 0.0, -3.0), front_facing=False) == 2.5

    def test_thin_walled_stays_thin_walled(self):
        """A thickness of zero is the specification's thin-walled surface"""
        assert measured_thickness(0.0, self.FRONT, (0.0, 0.0, -4.0)) == 0.0


class TestDepthSlot:
    """Which glass draws read the back faces through the lightmap's sampler"""

    PLAIN = DrawSlots(None, (SLOT_BASE, SLOT_LIGHTMAP))

    def test_a_draw_without_a_lightmap_reads_them(self):
        assert transmission_depth_slot_free(PBR_TEXTURE_BITS['baseColor'], self.PLAIN, layered=False)

    def test_a_lightmapped_draw_does_not(self):
        assert not transmission_depth_slot_free(PBR_TEXTURE_BITS['lightmap'], self.PLAIN, layered=False)

    def test_a_draw_whose_layers_take_the_slot_does_not(self):
        assert not transmission_depth_slot_free(0, self.PLAIN, layered=True)

    def test_layers_that_leave_the_slot_alone_do_not_stop_it(self):
        assert transmission_depth_slot_free(0, DrawSlots(None, (SLOT_BASE,)), layered=True)

    def test_a_phong_specular_map_on_the_slot_does_not(self):
        assert not transmission_depth_slot_free(0, DrawSlots(SLOT_LIGHTMAP, (SLOT_BASE,)), layered=False)


class TestBackFaceGeometry:
    """Which glass shapes the back-face pass draws"""

    class Shape:
        def __init__(self, geometry, shadowOnly=False, objectsReady=True):
            self.geometry, self.shadowOnly, self.objectsReady = geometry, shadowOnly, objectsReady

    class Drawn:
        def depthDraw(self, mode):
            return True

    class OwnProgram(Drawn):
        drawsOwnProgram = True

    def test_a_geometry_with_a_depth_draw(self):
        geometry = self.Drawn()
        assert back_face_geometry(self.Shape(geometry), self.Shape) is geometry

    @pytest.mark.parametrize('shape', [
        Shape(Drawn(), shadowOnly=True), Shape(Drawn(), objectsReady=False), Shape(None), Shape(object()),
        Shape(OwnProgram())], ids=['shadow only', 'not ready', 'no geometry', 'no depth draw', 'own program'])
    def test_one_it_cannot_draw(self, shape):
        assert back_face_geometry(shape, self.Shape) is None

    def test_a_node_that_is_not_a_shape(self):
        assert back_face_geometry(object(), self.Shape) is None


class TestBackFaceDepth:
    """The back faces' depth texture lives and dies with the backdrop beside it"""

    @pytest.mark.usefixtures('gl_context')
    def test_it_is_the_size_of_the_backdrop(self):
        buffer = TransmissionBuffer()
        try:
            buffer.ensure_size(64, 32)
            assert buffer.depth is not None
            assert (buffer.depth.width, buffer.depth.height) == (64, 32)
        finally:
            buffer.release()

    @pytest.mark.usefixtures('gl_context')
    def test_it_follows_a_resize(self):
        buffer = TransmissionBuffer()
        try:
            buffer.ensure_size(64, 32)
            buffer.ensure_size(16, 48)
            assert buffer.depth is not None
            assert (buffer.depth.width, buffer.depth.height) == (16, 48)
        finally:
            buffer.release()

    @pytest.mark.usefixtures('gl_context')
    def test_it_is_released_with_the_backdrop(self):
        buffer = TransmissionBuffer()
        buffer.ensure_size(32, 32)
        assert buffer.depth is not None
        name = buffer.depth.id
        assert glIsTexture(name)
        buffer.release()
        assert not glIsTexture(name)
        assert buffer.depth is None
        assert buffer.depth_target is None

    @pytest.mark.usefixtures('gl_context')
    def test_a_stale_size_releases_it(self):
        backdrops = TransmissionBackdrops()
        try:
            stale = backdrops.for_view(32, 32)
            backdrops.for_view(64, 64)
            assert stale.depth is None and stale.tex is None
        finally:
            backdrops.release()

    @pytest.mark.usefixtures('gl_context')
    def test_capturing_forgets_the_back_faces_of_the_frame_before(self):
        buffer = TransmissionBuffer()
        try:
            buffer.ensure_size(16, 16)
            buffer.measured = True
            buffer.capture()
            assert buffer.measured is False
        finally:
            buffer.release()


# -- scenes ---------------------------------------------------------------
STRONG_TINT = {'attenuationColor': (0.1, 0.5, 0.1), 'attenuationDistance': 1.0}


def _wall():
    """A white wall behind the glass, lit from the front"""
    material = basenodes.Material(diffuseColor=(0.9, 0.9, 0.9))
    return basenodes.Transform(translation=(0.0, 0.0, -3.0), children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=material), geometry=basenodes.Box(size=(8.0, 8.0, 0.2)))])


def _block(depth, front=0.5, **material):
    """A closed box of transmissive material whose front face is at z = ``front``"""
    fields = {'baseColor': (1.0, 1.0, 1.0), 'roughness': 0.05, 'metallic': 0.0, 'transmission': 1.0, **material}
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(**fields)),
                            geometry=basenodes.Box(size=(3.0, 3.0, depth)))
    return basenodes.Transform(translation=(0.0, 0.0, front - depth / 2.0), children=[shape])


def _centre(*children):
    if not gl_available():
        pytest.skip('no GL')
    scene = [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0),
             # Off the view axis, so the highlight is beside the pixels read, and with no shadow
             # map, so what is behind a block is the same lit wall whatever its depth
             basenodes.DirectionalLight(direction=(-1, -1, -1), intensity=1.0, shadows=False), _wall(), *children]
    with scene_context(scene, size=(48, 48), api='gl', ibl='off', transmission='full') as context:
        for _ in range(2):
            image = drawn_image(context)
    return image[20:28, 20:28].reshape(-1, image.shape[2])[:, :3].astype(float).mean(axis=0)


def test_a_thin_pane_declared_thick_is_nearly_clear():
    """A closed slab 2 cm deep declared 5 m thick: the measured wall wins"""
    bare = _centre()
    pane = _centre(_block(0.02, thickness=5.0, **STRONG_TINT))
    assert bare.min() > 80, bare
    assert (pane > 0.8 * bare).all(), (bare, pane)


def test_a_solid_block_declared_thinner_keeps_its_declared_tint():
    """A block 2 m deep declared 0.5 m thick is tinted as a block 0.6 m deep declared the same"""
    deep = _centre(_block(2.0, thickness=0.5, **STRONG_TINT))
    shallow = _centre(_block(0.6, thickness=0.5, **STRONG_TINT))
    assert deep[1] > 1.5 * deep[0], deep            # visibly green, not cleared and not black
    assert np.abs(deep - shallow).max() < 6.0, (deep, shallow)


@pytest.mark.tolerates_failures
def test_a_failing_back_face_draw_keeps_the_declared_thickness(monkeypatch):
    """A geometry whose depth draw raises is reported, and its glass drawn as declared"""
    from OpenGLContext.passes import _flat
    from OpenGLContext.scenegraph.meshgeometry import MeshDrawn

    def failing(self, mode):
        raise RuntimeError('no depth here')

    failures = []
    recorded = _flat.FlatPass.renderFailed
    monkeypatch.setattr(MeshDrawn, 'depthDraw', failing)
    monkeypatch.setattr(_flat.FlatPass, 'renderFailed', lambda self, where, node, err: (
        failures.append(where), recorded(self, where, node, err)))
    bare = _centre()
    pane = _centre(_block(0.02, thickness=5.0, **STRONG_TINT))
    assert 'transmission back faces' in failures
    assert pane[0] < 0.2 * bare[0], (bare, pane)
