"""The lit program with its diffuse light worked out at the vertices: which draws are given it, and what it draws.

The class is chosen for a material by its own ``lighting`` field or, where that says ``auto``, by the context's
``drawing.vertexLighting``. The pure rules are tested without GL; the frames are drawn on the software rasteriser.
"""
import numpy as np
import pytest
from PIL import Image

from OpenGLContext.passes import shaderfeatures
from OpenGLContext.passes.shaderfeatures import (
    CUTOUT_DEPTH, appearance_needs, frame_needs, lighting_class, shape_needs,
)
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context


def _appearance(alpha_mode='OPAQUE', **material):
    return Appearance(material=PhysicalMaterial(**material), alphaMode=alpha_mode)


def _shape(alpha_mode='OPAQUE', **material):
    return basenodes.Shape(geometry=basenodes.Box(size=(1, 1, 1)), appearance=_appearance(alpha_mode, **material))


class TestAMaterialSaysHowItIsLit:
    def test_auto_is_the_default_and_asks_for_nothing(self):
        assert PhysicalMaterial().lighting == 'auto'
        assert 'vertex-lit' not in appearance_needs(_appearance())
        assert 'pixel-lit' not in appearance_needs(_appearance())

    def test_vertex_asks_for_the_vertex_lit_part(self):
        assert 'vertex-lit' in appearance_needs(_appearance(lighting='vertex'))

    def test_pixel_is_a_mark_the_context_s_rule_leaves_alone(self):
        assert 'pixel-lit' in appearance_needs(_appearance(lighting='pixel'))

    def test_setting_the_field_changes_the_answer(self):
        appearance = _appearance()
        assert 'vertex-lit' not in appearance_needs(appearance)
        appearance.material.lighting = 'vertex'
        assert 'vertex-lit' in appearance_needs(appearance)
        appearance.material.lighting = 'auto'
        assert 'vertex-lit' not in appearance_needs(appearance)

    def test_a_shape_s_answer_follows_its_material(self):
        shape = _shape(lighting='vertex')
        assert 'vertex-lit' in shape_needs(shape)
        shape.appearance.material.lighting = 'auto'
        assert 'vertex-lit' not in shape_needs(shape)


class TestTheContextsRuleIsAMarkOfTheFrame:
    def test_off_marks_nothing(self):
        assert frame_needs(vertex_lighting='off') == frozenset()

    def test_a_policy_is_a_mark(self):
        assert frame_needs(vertex_lighting='cutouts') != frozenset()
        assert frame_needs(vertex_lighting='all') != frame_needs(vertex_lighting='cutouts')

    @pytest.mark.parametrize('policy', ['cutouts', 'all'])
    def test_a_frame_with_zones_or_a_probe_grid_leaves_the_light_to_the_pixel(self, policy):
        assert 'vertex-lit' not in lighting_class(
            frozenset({'alpha-test'}) | frame_needs(vertex_lighting=policy, environment_zones=True))
        assert 'vertex-lit' not in lighting_class(
            frozenset({'alpha-test'}) | frame_needs(vertex_lighting=policy, probe_grid=True))

    def test_a_frame_marks_what_it_always_did(self):
        assert {'zone-probes', 'zone-loops'} <= frame_needs(environment_zones=True, vertex_lighting='cutouts')


class TestWhichDrawsTheRuleGivesTheVertexLitPart:
    def test_cutouts_gives_it_to_a_cutout(self):
        needs = frozenset({'alpha-test'}) | frame_needs(vertex_lighting='cutouts')
        assert lighting_class(needs) == {'alpha-test', 'vertex-lit'}

    def test_cutouts_leaves_an_opaque_surface_alone(self):
        needs = frame_needs(vertex_lighting='cutouts')
        assert lighting_class(needs) == frozenset()

    def test_all_gives_it_to_an_opaque_surface(self):
        assert lighting_class(frame_needs(vertex_lighting='all')) == {'vertex-lit'}

    @pytest.mark.parametrize('part', ['clearcoat', 'sheen', 'transmission', 'texture-layers', 'planar-reflection',
                                      'volume-scatter', 'phong', 'water'])
    def test_a_surface_that_needs_a_lobe_the_class_does_not_have_is_lit_by_the_pixel(self, part):
        needs = frozenset({'alpha-test', part}) | frame_needs(vertex_lighting='all')
        assert 'vertex-lit' not in lighting_class(needs)

    def test_the_marks_are_not_a_part_of_any_variant(self):
        needs = frozenset({'alpha-test', 'pixel-lit'}) | frame_needs(vertex_lighting='cutouts')
        assert lighting_class(needs) == {'alpha-test'}

    def test_a_material_that_says_vertex_has_it_whatever_the_rule(self):
        assert lighting_class(frozenset({'vertex-lit'})) == {'vertex-lit'}
        assert lighting_class(frozenset({'vertex-lit'}) | frame_needs(vertex_lighting='cutouts')) == {'vertex-lit'}

    def test_a_material_that_says_pixel_has_it_whatever_the_rule(self):
        needs = frozenset({'alpha-test', 'pixel-lit'}) | frame_needs(vertex_lighting='all')
        assert 'vertex-lit' not in lighting_class(needs)

    def test_the_depth_pass_of_the_cutouts_is_not_lit_at_all(self):
        needs = frozenset({'alpha-test', CUTOUT_DEPTH}) | frame_needs(vertex_lighting='all')
        assert 'vertex-lit' not in lighting_class(needs)

    def test_diffuse_transmission_stays_with_the_class(self):
        needs = frozenset({'alpha-test', 'extension-lobes'}) | frame_needs(vertex_lighting='cutouts')
        assert lighting_class(needs) == {'alpha-test', 'extension-lobes', 'vertex-lit'}


def test_the_part_is_one_of_the_names_shader_features_takes():
    assert 'vertex-lit' in shaderfeatures.SHADER_FEATURES
    assert shaderfeatures.shader_features('vertex-lit') == frozenset({'vertex-lit'})


# --- the frames -----------------------------------------------------------------

def _card(x, y, z, turn=0.0, half=1.0, material=None, alpha_mode='MASK'):
    """A quad card of four vertices, its texture clear in a disc, turned about y by ``turn``"""
    corners = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], 'f') * half
    mesh = PBRMesh(
        positions=corners, normals=np.array([(0, 0, 1)] * 4, 'f'),
        texcoords=np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f'),
        indices=np.array([0, 1, 2, 0, 2, 3], np.uint32))
    appearance = Appearance(material=material or PhysicalMaterial(baseColor=(0.25, 0.6, 0.15), metallic=0.0, roughness=0.9,
                                                                    baseTexture=_disc()),
                            alphaMode=alpha_mode, alphaCutoff=0.5)
    return basenodes.Transform(translation=(x, y, z), rotation=(0, 1, 0, turn),
                               children=[basenodes.Shape(geometry=mesh, appearance=appearance)])


def _disc():
    row, col = np.mgrid[0:16, 0:16]
    inside = (row - 7.5) ** 2 + (col - 7.5) ** 2 < 49
    pixels = np.full((16, 16, 4), 255, np.uint8)
    pixels[..., 3] = np.where(inside, 255, 0)
    return ImageDataTexture(image=Image.fromarray(pixels, 'RGBA'))


def _foliage(lights='sun', cards=None):
    floor = basenodes.Transform(translation=(0, -1.3, 0), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(14, 0.1, 14)),
        appearance=Appearance(material=PhysicalMaterial(baseColor=(0.25, 0.22, 0.18), metallic=0.0, roughness=0.9)))])
    cards = cards if cards is not None else [_card(x, 0.0, z, turn) for x, z, turn in
                                              ((-2.0, 0.0, 0.3), (0.0, -1.0, -0.4), (2.0, 0.5, 1.2), (-0.5, 1.5, 2.2))]
    sun = basenodes.DirectionalLight(direction=(0.5, -1, -0.4), intensity=0.7, shadows=True)
    lamp = basenodes.PointLight(location=(-4.0, 6.0, 6.0), intensity=6.0)
    chosen = {'sun': [sun], 'lamp': [lamp], 'both': [sun, lamp]}[lights]
    eye = basenodes.Viewpoint(position=(0, 3.2, 6.0), orientation=(1, 0, 0, -0.45))
    return [eye, basenodes.NavigationInfo(headlight=False), *chosen, floor, *cards]


def _frame(children, **definition):
    definition.setdefault('shaderFeatures', 'auto')
    with scene_context(children, size=(160, 120), **definition) as context:
        for _ in range(4):
            context.OnDraw(force=1)
        return drawn_image(context).astype(int), _variants_of(context)


def _variants_of(context):
    from OpenGLContext.passes import renderpass
    shader = renderpass.current_pass().shader_program
    return {key for key, value in shader._variants.items() if value is not None}


def _held(variants):
    return any('vertex-lit' in key for key in variants)


class TestTheContextsRuleReachesTheProgramsDrawn:
    def test_off_draws_with_no_vertex_lit_program(self):
        _image, variants = _frame(_foliage(), drawing={'vertexLighting': 'off'})
        assert not _held(variants)

    def test_cutouts_draws_the_cards_with_one(self):
        _image, variants = _frame(_foliage(), drawing={'vertexLighting': 'cutouts'})
        assert any({'alpha-test', 'vertex-lit'} <= key for key in variants)

    def test_cutouts_leaves_the_opaque_floor_to_the_pixel(self):
        _image, variants = _frame(_foliage(), drawing={'vertexLighting': 'cutouts'})
        assert () in {tuple(key - {'zone-probes'}) for key in variants}

    def test_all_gives_the_floor_one_as_well(self):
        _image, variants = _frame(_foliage(), drawing={'vertexLighting': 'all'})
        assert sum('vertex-lit' in key for key in variants) >= 2 or any(key == {'vertex-lit', 'zone-probes'} for key in variants)

    def test_a_material_that_says_pixel_is_not_given_one(self):
        pixel = PhysicalMaterial(baseColor=(0.25, 0.6, 0.15), metallic=0.0, roughness=0.9, baseTexture=_disc(), lighting='pixel')
        cards = [_card(0, 0, 0, material=pixel)]
        _image, variants = _frame(_foliage(cards=cards), drawing={'vertexLighting': 'cutouts'})
        assert not _held(variants)

    def test_a_material_that_says_vertex_is_given_one_with_the_rule_off(self):
        vertex = PhysicalMaterial(baseColor=(0.25, 0.6, 0.15), metallic=0.0, roughness=0.9, baseTexture=_disc(), lighting='vertex')
        cards = [_card(0, 0, 0, material=vertex)]
        _image, variants = _frame(_foliage(cards=cards), drawing={'vertexLighting': 'off'})
        assert _held(variants)


@pytest.mark.parametrize('lights', ['sun', 'lamp', 'both'])
class TestTheCardsAreLitAsTheyAreAtThePixel:
    def test_the_frame_is_near_the_one_lit_at_the_pixel(self, lights):
        pixel, _ = _frame(_foliage(lights), drawing={'vertexLighting': 'off'})
        vertex, held = _frame(_foliage(lights), drawing={'vertexLighting': 'cutouts'})
        assert _held(held)
        difference = np.abs(pixel - vertex)
        assert difference.mean() < 2.0, 'mean difference %.2f' % difference.mean()
        # The class has no specular lobe: a card turned to catch the lamp at a grazing angle loses its glare.
        assert (difference.max(axis=2) > 48).mean() < 0.02

    def test_the_option_changes_the_frame(self, lights):
        pixel, _ = _frame(_foliage(lights), drawing={'vertexLighting': 'off'})
        vertex, _held_ = _frame(_foliage(lights), drawing={'vertexLighting': 'cutouts'})
        assert np.abs(pixel - vertex).max() > 0


class TestWhatTheVerticesCarry:
    def test_a_card_in_the_shadow_of_a_wall_is_dark(self):
        wall = basenodes.Transform(translation=(-1.3, 0.8, 0.5), children=[basenodes.Shape(
            geometry=basenodes.Box(size=(0.2, 4.0, 4.0)),
            appearance=Appearance(material=PhysicalMaterial(baseColor=(0.5, 0.5, 0.5), metallic=0.0, roughness=0.9)))])
        children = _foliage('sun', cards=[_card(-0.2, 0.0, 0.5, 0.0), wall])
        pixel, _ = _frame(children, drawing={'vertexLighting': 'off'})
        vertex, _held_ = _frame(children, drawing={'vertexLighting': 'cutouts'})
        assert abs(pixel.mean() - vertex.mean()) < 3.0
        assert np.abs(pixel - vertex).mean() < 2.5

    def test_a_card_lit_from_behind_by_diffuse_transmission_is_lit(self):
        leaf = PhysicalMaterial(baseColor=(0.25, 0.6, 0.15), metallic=0.0, roughness=0.9, baseTexture=_disc(),
                                diffuseTransmission=0.7)
        sun = basenodes.DirectionalLight(direction=(0.0, -0.3, -1.0), intensity=8.0)
        eye = basenodes.Viewpoint(position=(0, 0.5, 4.0))
        children = [eye, basenodes.NavigationInfo(headlight=False), sun, _card(0, 0, 0, material=leaf)]
        pixel, _ = _frame(children, drawing={'vertexLighting': 'off'})
        vertex, _held_ = _frame(children, drawing={'vertexLighting': 'cutouts'})
        assert vertex[40:80, 60:100].mean() > 20, 'the card is dark'
        assert abs(pixel.mean() - vertex.mean()) < 3.0


class TestWithTheLightsOfAGrid:
    """More lights than the block has slots are listed by the cells of a grid, which the vertex stage walks as the fragment stage does"""

    def _lamps(self):
        return [basenodes.PointLight(location=(x, 1.5, z), radius=7.0, intensity=2.0, shadows=False)
                for z in (-10.0, -6.0, -2.0, 2.0, 6.0, 10.0) for x in (-10.0, -6.0, -2.0, 2.0, 6.0, 10.0)]

    def _children(self):
        eye = basenodes.Viewpoint(position=(0, 16.0, 0.0), orientation=(1, 0, 0, -1.5708), fieldOfView=0.9)
        floor = basenodes.Transform(translation=(0, -0.5, 0), children=[basenodes.Shape(
            geometry=basenodes.Box(size=(40, 1, 40)),
            appearance=Appearance(material=PhysicalMaterial(baseColor=(0.3, 0.3, 0.3), metallic=0.0, roughness=1.0)))])
        cards = [_card(x, 0.5, z, 1.5708 / 2, half=0.5) for x in (-8.0, -4.0, 0.0, 4.0, 8.0) for z in (-8.0, -4.0, 0.0, 4.0, 8.0)]
        return [eye, basenodes.NavigationInfo(headlight=False), *self._lamps(), floor, *cards]

    def test_the_cards_are_lit_by_the_lamps_listed_for_their_cells(self):
        pixel, _ = _frame(self._children(), drawing={'vertexLighting': 'off'}, ibl='off')
        vertex, variants = _frame(self._children(), drawing={'vertexLighting': 'cutouts'}, ibl='off')
        assert _held(variants)
        assert vertex.mean() > 20
        assert np.abs(pixel - vertex).mean() < 3.0


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
