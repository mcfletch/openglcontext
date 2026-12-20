"""The depth pre-pass writes the opaque surfaces' depth and changes nothing a frame shows.

What may go into it is decided from the appearance and the geometry: only a
surface that writes every fragment it covers. What it draws is checked against
the same scene drawn without it.
"""
from unittest import mock

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.passes import depthprepass, renderpass
from OpenGLContext.passes.depthprepass import (
    CUTOUT_MINIMUM, PREPASS_MINIMUM, DepthPrepassMixin, cutout_shape, depth_geometry, writes_cutout_surface, writes_whole_surface,
)
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.water.surface import WaterStyle
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scenes import drawn_image
from OpenGLContext.testing.scenes import scene_context as _scene_context


def scene_context(children, **definition):
    """A scene context in which the pre-pass is the one ``depthPrepass`` and ``depthPrepassCutouts`` name, unless the test asks for the choice by timing"""
    definition.setdefault('depthPrepassAuto', False)
    return _scene_context(children, **definition)


def _quad(x=0.0, y=0.0, z=0.0, half=1.0):
    """A quad facing +z, centred at ``(x, y, z)``; the vertices carry the place, so no two are alike"""
    corners = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], 'f') * half
    return PBRMesh(
        positions=corners + np.array([x, y, z], 'f'),
        normals=np.array([(0, 0, 1)] * 4, 'f'),
        texcoords=np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f'),
        indices=np.array([0, 1, 2, 0, 2, 3], np.uint32))


def _shape(mesh, colour=(0.8, 0.8, 0.8), **appearance):
    shape = basenodes.Shape(geometry=mesh, appearance=Appearance(
        material=PhysicalMaterial(baseColor=colour), **appearance))
    shape.objectsReady = True    # drawn before, as the pre-pass draws only such shapes
    return shape


def _half_clear_texture():
    pixels = np.full((8, 8, 4), 255, np.uint8)
    pixels[:, :4, 3] = 0
    return ImageDataTexture(image=Image.fromarray(pixels, 'RGBA'))


# --- which surfaces go in -----------------------------------------------------

def test_an_opaque_surface_is_written_whole():
    assert writes_whole_surface(Appearance(material=PhysicalMaterial()))


def test_a_shape_with_no_appearance_is_written_whole():
    assert writes_whole_surface(None)


@pytest.mark.parametrize('name, value', [
    ('alphaMode', 'MASK'),
    ('alphaMode', 'BLEND'),
])
def test_an_alpha_tested_or_blended_surface_is_left_to_the_lit_pass(name, value):
    assert not writes_whole_surface(Appearance(material=PhysicalMaterial(), **{name: value}))


def test_a_transmissive_surface_is_left_to_the_lit_pass():
    material = PhysicalMaterial()
    material.transmission = 0.5
    assert not writes_whole_surface(Appearance(material=material))


def test_an_impostor_is_left_to_the_lit_pass():
    material = PhysicalMaterial()
    material.octahedralViews = 8
    assert not writes_whole_surface(Appearance(material=material))


def test_a_back_face_with_a_material_of_its_own_is_left_to_the_lit_pass():
    assert not writes_whole_surface(
        Appearance(material=PhysicalMaterial(), backMaterial=PhysicalMaterial()))


def test_the_answer_follows_every_input_it_is_made_from():
    """Each edit turns the answer over, and the next puts the input back"""
    material = PhysicalMaterial()
    appearance = Appearance(material=material)
    clear = PhysicalMaterial()
    clear.transmission = 0.5
    check_memo_inputs(lambda: writes_whole_surface(appearance), [
        ('appearance.alphaMode', lambda: setattr(appearance, 'alphaMode', 'MASK')),
        ('appearance.alphaMode, cleared', lambda: setattr(appearance, 'alphaMode', 'OPAQUE')),
        ('material.transmission', lambda: setattr(material, 'transmission', 0.5)),
        ('material.transmission, cleared', lambda: setattr(material, 'transmission', 0.0)),
        ('material.octahedralViews', lambda: setattr(material, 'octahedralViews', 8)),
        ('material.octahedralViews, cleared', lambda: setattr(material, 'octahedralViews', 0)),
        ('appearance.material', lambda: setattr(appearance, 'material', clear)),
        ('appearance.material, put back', lambda: setattr(appearance, 'material', material)),
        ('appearance.backMaterial',
         lambda: setattr(appearance, 'backMaterial', PhysicalMaterial())),
        ('appearance.backMaterial, cleared', lambda: setattr(appearance, 'backMaterial', None)),
    ], fresh=lambda: depthprepass._compute(appearance, 'OPAQUE'))  # noqa: SLF001 the answer the cache holds, worked out afresh


def test_a_plain_mesh_shape_is_drawn_by_the_pre_pass():
    mesh = _quad()
    assert depth_geometry(_shape(mesh), basenodes.Shape) is mesh


def test_a_shape_not_yet_drawn_in_the_colour_pass_is_not_drawn_by_the_pre_pass():
    shape = _shape(_quad())
    shape.objectsReady = False
    assert depth_geometry(shape, basenodes.Shape) is None


def test_a_shadow_only_shape_is_not():
    shape = _shape(_quad())
    shape.shadowOnly = True
    assert depth_geometry(shape, basenodes.Shape) is None


def test_a_waving_mesh_is_not():
    mesh = _quad()
    mesh.waveStyle = WaterStyle()
    assert depth_geometry(_shape(mesh), basenodes.Shape) is None


def test_a_skinned_mesh_is_not():
    mesh = _quad()
    mesh.skin_joints = np.zeros((4, 4), np.uint16)
    assert depth_geometry(_shape(mesh), basenodes.Shape) is None


def test_a_masked_shape_is_not():
    assert depth_geometry(_shape(_quad(), alphaMode='MASK'), basenodes.Shape) is None


@pytest.mark.parametrize('geometry', [basenodes.Box, basenodes.Sphere, basenodes.Cone, basenodes.Cylinder])
def test_a_geometry_drawn_at_a_level_chosen_by_distance_is_not(geometry):
    assert depth_geometry(_shape(geometry()), basenodes.Shape) is None


def test_a_triangle_set_is_drawn_by_the_pre_pass():
    shape = basenodes.Shape(geometry=basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(0, 0, 0), (1, 0, 0), (1, 1, 0)]), coordIndex=[0, 1, 2, -1]),
        appearance=Appearance(material=PhysicalMaterial()))
    shape.objectsReady = True
    assert depth_geometry(shape, basenodes.Shape) is shape.geometry


def test_a_node_that_is_not_a_shape_is_not():
    assert depth_geometry(basenodes.Transform(), basenodes.Shape) is None


# --- what it draws ------------------------------------------------------------

@pytest.fixture(autouse=True)
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _scene(fillers):
    """A green backdrop with a half-clear masked card before it and `fillers` small quads"""
    card = _shape(_quad(z=-6.0, half=2.0), alphaMode='MASK')
    card.appearance.material.baseTexture = _half_clear_texture()
    children = [_shape(_quad(z=-10.0, half=6.0), (0.1, 0.8, 0.1)), card]
    children.extend(
        _shape(_quad(x=-3.0 + 0.45 * (index % 14), y=-3.0 + 0.45 * (index // 14), z=-3.0,
                     half=0.15), (0.8, 0.2, 0.2))
        for index in range(fillers))
    return children


def _frame(fillers, prepass, size=(96, 96), shading='auto', **environment):
    with scene_context(_scene(fillers), size=size, depthPrepass=prepass, shading=shading,
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr', **environment}) as context:
        context.OnDraw(force=1)
        image = drawn_image(context)
        return image, renderpass.FLAT.stats.prepass


def test_a_frame_with_a_pre_pass_is_the_frame_without_one():
    without, none = _frame(PREPASS_MINIMUM, False)
    with_it, drawn = _frame(PREPASS_MINIMUM, True)
    assert none == 0
    assert drawn > 0
    assert np.array_equal(with_it, without)


def test_a_masked_card_leaves_what_is_behind_it_showing_through_its_clear_part():
    image, drawn = _frame(PREPASS_MINIMUM, True)
    assert drawn > 0
    height, width = image.shape[:2]
    clear = image[height // 2, int(width * 0.38)]
    assert clear[1] > clear[0] and clear[1] > clear[2], 'the backdrop shows through the card'


def test_the_pre_pass_draws_the_shapes_that_write_whole_surfaces_and_not_the_card():
    _image, drawn = _frame(PREPASS_MINIMUM, True)
    assert drawn == PREPASS_MINIMUM + 1


@pytest.mark.parametrize('shading', ['point', 'wireframe'])
def test_a_frame_of_points_or_lines_is_drawn_without_one(shading):
    _image, drawn = _frame(PREPASS_MINIMUM, True, shading=shading)
    assert drawn == 0


def test_a_few_shapes_are_drawn_without_one():
    _image, drawn = _frame(PREPASS_MINIMUM - 4, True)
    assert drawn == 0


def test_the_frame_is_the_same_where_batching_is_off():
    without, _ = _frame(PREPASS_MINIMUM, False, OPENGLCONTEXT_INSTANCING='0')
    with_it, drawn = _frame(PREPASS_MINIMUM, True, OPENGLCONTEXT_INSTANCING='0')
    assert drawn > 0
    assert np.array_equal(with_it, without)


def test_the_environment_switches_it_where_the_definition_names_nothing():
    with scene_context(_scene(PREPASS_MINIMUM), size=(96, 96),
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr',
                                    'OPENGLCONTEXT_DEPTH_PREPASS': '0'}) as context:
        context.OnDraw(force=1)
        assert renderpass.FLAT.stats.prepass == 0


# --- the alpha-masked surfaces -------------------------------------------------

def test_a_masked_surface_is_a_cutout_and_an_opaque_or_blended_one_is_not():
    assert writes_cutout_surface(Appearance(material=PhysicalMaterial(), alphaMode='MASK'))
    assert not writes_cutout_surface(Appearance(material=PhysicalMaterial()))
    assert not writes_cutout_surface(Appearance(material=PhysicalMaterial(), alphaMode='BLEND'))
    assert not writes_cutout_surface(None)


def test_a_masked_transmissive_surface_is_not_a_cutout():
    material = PhysicalMaterial()
    material.transmission = 0.5
    assert not writes_cutout_surface(Appearance(material=material, alphaMode='MASK'))


def test_the_cutout_answer_follows_every_input_it_is_made_from():
    material = PhysicalMaterial()
    appearance = Appearance(material=material, alphaMode='MASK')
    check_memo_inputs(lambda: writes_cutout_surface(appearance), [
        ('appearance.alphaMode', lambda: setattr(appearance, 'alphaMode', 'OPAQUE')),
        ('appearance.alphaMode, put back', lambda: setattr(appearance, 'alphaMode', 'MASK')),
        ('material.transmission', lambda: setattr(material, 'transmission', 0.5)),
        ('material.transmission, cleared', lambda: setattr(material, 'transmission', 0.0)),
        ('appearance.backMaterial', lambda: setattr(appearance, 'backMaterial', PhysicalMaterial())),
        ('appearance.backMaterial, cleared', lambda: setattr(appearance, 'backMaterial', None)),
    ], fresh=lambda: depthprepass._compute(appearance, 'MASK'))  # noqa: SLF001 the answer the cache holds, worked out afresh


def test_a_masked_mesh_shape_is_drawn_by_the_cutout_step_and_a_waving_or_skinned_one_is_not():
    masked = _shape(_quad(), alphaMode='MASK')
    assert cutout_shape(masked, basenodes.Shape)
    assert not cutout_shape(_shape(_quad()), basenodes.Shape)
    waving = _shape(_quad(), alphaMode='MASK')
    waving.geometry.waveStyle = WaterStyle()
    assert not cutout_shape(waving, basenodes.Shape)
    unready = _shape(_quad(), alphaMode='MASK')
    unready.objectsReady = False
    assert not cutout_shape(unready, basenodes.Shape)


def _cards(count):
    """``count`` half-clear masked cards in a row before a green backdrop, and ``PREPASS_MINIMUM`` red quads before them"""
    texture = _half_clear_texture()
    children = [_shape(_quad(z=-10.0, half=6.0), (0.1, 0.8, 0.1))]
    for index in range(count):
        card = _shape(_quad(x=-3.0 + 1.5 * index, z=-6.0, half=0.7), (0.9, 0.9, 0.2), alphaMode='MASK')
        card.appearance.material.baseTexture = texture
        children.append(card)
    children.extend(
        _shape(_quad(x=-3.0 + 0.45 * (index % 14), y=-3.0 + 0.45 * (index // 14), z=-3.0, half=0.15), (0.8, 0.2, 0.2))
        for index in range(PREPASS_MINIMUM))
    return children


def _cutout_frame(cutouts, features='auto'):
    with scene_context(_cards(CUTOUT_MINIMUM), size=(96, 96), depthPrepass=True, depthPrepassCutouts=cutouts,
                       shaderFeatures=features, environment={'OPENGLCONTEXT_RENDERER': 'pbr'}) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        program = renderpass.FLAT.shader_program
        return (drawn_image(context), renderpass.FLAT.stats.prepass,
                [key for key in program._variants if 'cutout-depth' in key])  # noqa: SLF001 what the pass compiled for this scene


def test_the_cutouts_are_drawn_by_the_pre_pass_and_the_frame_is_the_frame_without_them():
    without, drawn_without, variants_without = _cutout_frame(False)
    with_them, drawn, variants = _cutout_frame(True)
    assert drawn == drawn_without + CUTOUT_MINIMUM
    assert not variants_without
    assert variants, 'a program that ends after the alpha test was made'
    assert np.array_equal(with_them, without)


def test_the_cutouts_leave_the_clear_part_of_a_card_clear():
    image, _drawn, _variants = _cutout_frame(True)
    height, width = image.shape[:2]
    clear = image[int(height * 0.45), int(width * 0.30)]
    assert clear[1] > clear[0] and clear[1] > clear[2], 'the backdrop shows through the card'


def test_a_fixed_program_leaves_the_cutouts_to_the_lit_pass():
    _image, drawn, variants = _cutout_frame(True, features='all')
    assert drawn == PREPASS_MINIMUM + 1
    assert not variants


# --- the setting chosen by timing -------------------------------------------

def _auto_frames(count, **definition):
    """The image of the last of ``count`` frames of the cards, the arm each frame's stretch was drawn with and what the pre-pass drew"""
    arms, drawn = [], []
    settings = dict({'depthPrepassAuto': True}, **definition)
    with scene_context(_cards(CUTOUT_MINIMUM), size=(96, 96), shaderFeatures='auto',
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr'}, **settings) as context:
        real = DepthPrepassMixin.renderDepthPrepass

        def watching(self, records):
            arms.append(self._prepass_arm)  # noqa: SLF001 the arm the frame under test was given
            found = real(self, records)
            drawn.append(found)
            return found
        with mock.patch.object(DepthPrepassMixin, 'renderDepthPrepass', watching):
            for _ in range(count):
                context.OnDraw(force=1)
        return drawn_image(context), arms, drawn


def test_the_pre_pass_is_drawn_in_each_of_its_forms_while_the_pass_chooses_among_them():
    _image, arms, drawn = _auto_frames(60)
    assert set(arms) == {'off', 'opaque', 'cutouts'}
    by_arm = {arm: {count for found, count in zip(arms, drawn) if found == arm} for arm in set(arms)}
    assert by_arm['off'] == {0}
    assert by_arm['opaque'] == {PREPASS_MINIMUM + 1}
    assert by_arm['cutouts'] == {PREPASS_MINIMUM + 1 + CUTOUT_MINIMUM}


def test_the_frame_is_the_same_in_every_form_of_the_pre_pass():
    fixed = _cutout_frame(False)[0]
    chosen, _arms, _drawn = _auto_frames(60)
    assert np.array_equal(chosen, fixed)


def test_a_frame_the_pre_pass_cannot_take_is_drawn_without_one():
    _image, arms, drawn = _auto_frames(5, depthPrepassAuto=False)
    assert set(arms) == {None} and set(drawn) == {0}


# --- surfaces at one depth ----------------------------------------------------

def _coplanar_scene(first, second):
    """Two overlapping quads in one plane, drawn in the order given, and enough small ones that a pre-pass is made"""
    children = [_shape(_quad(x=-0.3, z=-3.0, half=1.2), first), _shape(_quad(x=0.3, z=-3.0, half=1.2), second)]
    children.extend(
        _shape(_quad(x=-3.0 + 0.45 * (index % 14), y=-3.4 - 0.45 * (index // 14), z=-3.0, half=0.15), (0.8, 0.8, 0.2))
        for index in range(PREPASS_MINIMUM))
    return children


def _coplanar_frame(first, second, prepass):
    with scene_context(_coplanar_scene(first, second), size=(96, 96), depthPrepass=prepass,
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr'}) as context:
        context.OnDraw(force=1)
        return drawn_image(context), renderpass.FLAT.stats.prepass


@pytest.mark.parametrize('order', [((0.9, 0.1, 0.1), (0.1, 0.1, 0.9)), ((0.1, 0.1, 0.9), (0.9, 0.1, 0.1))])
def test_surfaces_at_one_depth_are_won_by_the_same_one_with_or_without_a_pre_pass(order):
    without, _ = _coplanar_frame(*order, False)
    with_it, drawn = _coplanar_frame(*order, True)
    assert drawn > 0
    assert np.array_equal(with_it, without)


def test_polygon_offset_is_off_after_a_frame_with_a_pre_pass():
    from OpenGL.GL import GL_POLYGON_OFFSET_FILL, glIsEnabled

    with scene_context(_scene(PREPASS_MINIMUM), size=(64, 64), depthPrepass=True,
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr'}) as context:
        context.OnDraw(force=1)
        assert renderpass.FLAT.stats.prepass > 0
        assert not glIsEnabled(GL_POLYGON_OFFSET_FILL)
