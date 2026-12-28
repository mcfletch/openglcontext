"""MultiTexture layers and texture projectors on WebGPU: the blocks, the textures and what a frame does with them."""

import contextlib
import logging

import numpy as np
import pytest

from OpenGLContext.passes import webgpulayers, webgpuweather
from OpenGLContext.scenegraph import texgen, texturelayers
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


def layer(kind=texturelayers.KIND_2D, coordinate=texturelayers.COORD_SET, **named):
    fields = dict(texture=None, kind=kind, coordinate=coordinate, set=0, generator=0, parameters=(0.0,) * 8,
                  transform=np.eye(4, dtype=np.float32)[:3], mode=1, alpha_mode=1, source=0, function=0)
    fields.update(named)
    return texturelayers.Layer(**fields)


def table(*layers, factor=(1.0, 1.0, 1.0, 1.0)):
    return texturelayers.LayerTable(tuple(layers), factor)


def words(block, start, count):
    return np.frombuffer(block, np.uint32, count, start)


class TestThePlan:
    def test_no_chain_is_a_block_of_the_size_the_shader_reads_with_no_layers(self):
        plan = webgpulayers.plan_layers(None, ())
        assert len(plan.block) == webgpulayers.LAYER_BYTES == 496
        assert plan.kinds == ()
        assert words(plan.block, 0, 4).tolist() == [0, 0, 0, 0]

    def test_a_layer_is_packed_as_the_gl_pass_packs_it(self):
        found = layer(coordinate=texturelayers.COORD_SET, set=1, generator=5, mode=3, alpha_mode=9, source=2, function=1)
        plan = webgpulayers.plan_layers(table(found), [True])
        info = words(plan.block, 16, 4)
        assert info[0] == 1 | (0 << 2) | (1 << 5) | (5 << 6)
        assert info[1] == 3 | (9 << 5)
        assert info[2] == 2 | (1 << 2)
        assert info[3] == 0
        assert words(plan.block, 0, 1)[0] == 1
        assert plan.kinds == (1,)

    def test_each_layer_has_its_own_place_in_the_chain(self):
        plan = webgpulayers.plan_layers(table(layer(), layer(), layer()), [True] * 3)
        assert [int(words(plan.block, 16 + 16 * index, 4)[3]) for index in range(3)] == [0, 1, 2]

    def test_a_layer_with_no_pixels_is_left_out_unless_its_source_names_a_colour(self):
        plan = webgpulayers.plan_layers(table(layer(), layer(source=3), layer()), [False, False, True])
        assert plan.kinds == (0, 1, 1)

    def test_only_the_first_cube_map_and_the_first_volume_are_read(self, caplog):
        webgpulayers._reported.clear()
        chain = table(layer(texturelayers.KIND_CUBE, texturelayers.COORD_REFLECTION), layer(texturelayers.KIND_CUBE),
                      layer(texturelayers.KIND_3D, texturelayers.COORD_BOX), layer(texturelayers.KIND_3D))
        with caplog.at_level(logging.WARNING, logger=webgpulayers.log.name):
            plan = webgpulayers.plan_layers(chain, [True] * 4)
        assert plan.kinds == (texturelayers.KIND_CUBE, 0, texturelayers.KIND_3D, 0)
        said = [record.getMessage() for record in caplog.records]
        assert any('cube map layer is left out' in message for message in said)
        assert any('3D texture layer is left out' in message for message in said)

    def test_the_transforms_and_generator_parameters_are_the_layers_own(self):
        moved = np.eye(4, dtype=np.float32)[:3].copy()
        moved[0, 3] = 0.25
        plan = webgpulayers.plan_layers(table(layer(), layer(transform=moved, parameters=(1, 2, 3, 4, 5, 6, 7, 8))), [True] * 2)
        rows = np.frombuffer(plan.block, np.float32, 12 * 4, 16 + 64).reshape(12, 4)
        assert rows[3].tolist() == [1.0, 0.0, 0.0, 0.25]
        parameters = np.frombuffer(plan.block, np.float32, 8 * 4, 16 + 64 + 192).reshape(8, 4)
        assert parameters[2].tolist() == [1.0, 2.0, 3.0, 4.0]
        assert parameters[3].tolist() == [5.0, 6.0, 7.0, 8.0]

    def test_the_factor_and_the_bounds_follow_the_parameters(self):
        chain = table(layer(texturelayers.KIND_3D, texturelayers.COORD_BOX), factor=(0.1, 0.2, 0.3, 0.4))
        plan = webgpulayers.plan_layers(chain, [True], bounds=((-1.0, -2.0, -3.0), (2.0, 4.0, 6.0)))
        tail = np.frombuffer(plan.block, np.float32, 12, 16 + 64 + 192 + 128).reshape(3, 4)
        assert tail[0].tolist() == pytest.approx([0.1, 0.2, 0.3, 0.4])
        assert tail[1].tolist() == [-1.0, -2.0, -3.0, 0.0]
        assert tail[2].tolist() == [2.0, 4.0, 6.0, 0.0]

    def test_bounds_are_read_only_where_a_layer_reads_across_the_geometry(self):
        plan = webgpulayers.plan_layers(table(layer()), [True], bounds=((-1.0, -2.0, -3.0), (2.0, 4.0, 6.0)))
        tail = np.frombuffer(plan.block, np.float32, 12, 16 + 64 + 192 + 128).reshape(3, 4)
        assert tail[1].tolist() == [0.0, 0.0, 0.0, 0.0]
        assert tail[2].tolist() == [1.0, 1.0, 1.0, 0.0]

    def test_a_generator_for_the_first_coordinate_set_is_the_end_of_the_block(self):
        plan = webgpulayers.plan_layers(None, (), generator=texgen.TexGen(8, (1, 2, 3, 4, 5, 6, 0, 0)))
        assert words(plan.block, webgpulayers.LAYER_BYTES - 48, 1)[0] == 8
        parameters = np.frombuffer(plan.block, np.float32, 8, webgpulayers.LAYER_BYTES - 32)
        assert parameters.tolist() == [1, 2, 3, 4, 5, 6, 0, 0]

    def test_bounds_are_the_box_of_the_positions(self):
        low, size = webgpulayers.bounds_of([(0, 0, 0), (2, 4, 6), (1, 1, 1)])
        assert low == (0.0, 0.0, 0.0) and size == (2.0, 4.0, 6.0)

    @pytest.mark.parametrize('positions', [[], [(0, float('nan'), 0)]])
    def test_bounds_of_nothing_or_of_a_point_that_is_not_a_number_are_the_unit_cube(self, positions):
        assert webgpulayers.bounds_of(positions) == ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))


class TestTheProjectors:
    def projection(self, **named):
        from OpenGLContext.scenegraph.textureprojector import Projection

        fields = dict(matrix=np.arange(16, dtype=np.float32).reshape(4, 4), location=(1.0, 2.0, 3.0),
                      direction=(0.0, -1.0, 0.0), bounded=(True, False), perspective=True)
        fields.update(named)
        return Projection(**fields)

    class Node:
        color = (0.5, 0.25, 0.125)
        intensity = 0.75

    def test_the_block_is_the_size_the_frame_reads_and_empty_without_projectors(self):
        assert len(webgpulayers.NO_PROJECTORS) == webgpulayers.PROJECTOR_BYTES == 464
        assert webgpulayers.pack_projectors([]) == webgpulayers.NO_PROJECTORS

    def test_a_projector_is_its_matrix_colour_place_and_aim(self):
        block = webgpulayers.pack_projectors([(self.Node(), self.projection())])
        matrices = np.frombuffer(block, np.float32, 64)
        assert matrices[:16].tolist() == list(range(16))
        colours, places, aims = (np.frombuffer(block, np.float32, 16, 256 + 64 * index).reshape(4, 4) for index in range(3))
        assert colours[0].tolist() == [0.5, 0.25, 0.125, 0.75]
        assert places[0].tolist() == [1.0, 2.0, 3.0, 1.0]
        assert aims[0].tolist() == [0.0, -1.0, 0.0, 1.0]
        assert words(block, 448, 1)[0] == 1

    def test_the_bounds_are_a_bit_for_each_of_near_and_far_and_a_parallel_projector_has_no_perspective_bit(self):
        block = webgpulayers.pack_projectors([(self.Node(), self.projection(bounded=(True, True), perspective=False))])
        places = np.frombuffer(block, np.float32, 16, 256 + 64).reshape(4, 4)
        aims = np.frombuffer(block, np.float32, 16, 256 + 128).reshape(4, 4)
        assert places[0, 3] == 0.0 and aims[0, 3] == 3.0

    def test_no_more_than_the_most_projectors_cast(self):
        found = [(self.Node(), self.projection())] * (webgpulayers.MAX_PROJECTORS + 2)
        assert words(webgpulayers.pack_projectors(found), 448, 1)[0] == webgpulayers.MAX_PROJECTORS


@contextlib.contextmanager
def prepared(children, **definition):
    """A drawn context, its WebGPU pass and the pass's plan of one more frame."""
    from OpenGLContext.passes.renderpass import webgpu_pass

    with scene_context(children, size=(48, 48), api='webgpu', ibl='off', **definition) as context:
        drawn_image(context)
        pass_ = webgpu_pass(context)
        yield context, pass_, pass_.prepare(context)


def mesh_draw(planned):
    return next(each for each in planned.draws if each.kind == 'mesh')


def projectors_of(scene):
    from OpenGLContext.passes import webgpuscene

    return [node for node, _path in webgpuscene.walk(scene.renderedChildren()).projectors]


#: What follows the projectors in a ``Frame`` block: the view's area, its target and fill, the weather and the three rows of the environment's turn.
AFTER_PROJECTORS = 3 * 16 + webgpuweather.WEATHER_BYTES + 3 * 16


@pytest.mark.usefixtures('webgpu_is_available')
class TestInAFrame:
    @pytest.mark.needs_api('webgpu')
    def test_a_projector_is_walked_when_it_is_on_and_is_not_a_light(self):
        from OpenGLContext.passes import webgpuscene

        walked = webgpuscene.walk(scenes.a_projector_on_the_ground().renderedChildren())
        assert len(walked.projectors) == 1
        assert all(not hasattr(node, 'fieldOfView') for node, _path in walked.lights)

    @pytest.mark.needs_api('webgpu')
    def test_a_projector_that_is_off_is_not_walked(self):
        assert not projectors_of(scenes.a_projector_that_is_off())

    @pytest.mark.needs_api('webgpu')
    def test_the_frame_block_holds_the_projectors_that_cast(self):
        from OpenGLContext.passes import webgpuscene

        with prepared(scenes.two_projectors()) as (_context, _pass, planned):
            assert words(planned.frame_block, webgpuscene.PROJECTORS_OFFSET + webgpulayers.PROJECTOR_BYTES - 16, 1)[0] == 2

    @pytest.mark.needs_api('webgpu')
    @pytest.mark.parametrize('scene', ['a_projector_that_is_off', 'a_projector_without_a_picture'])
    def test_a_frame_with_no_projector_that_casts_has_none_in_its_block(self, scene):
        from OpenGLContext.passes import webgpuscene

        with prepared(getattr(scenes, scene)()) as (_context, _pass, planned):
            assert planned.frame_block[webgpuscene.PROJECTORS_OFFSET:][:webgpulayers.PROJECTOR_BYTES] == webgpulayers.NO_PROJECTORS

    @pytest.mark.needs_api('webgpu')
    def test_a_projector_sends_its_pictures_proportions(self):
        wide = scenes.pixels([[0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00]] * 2)
        scene = scenes.projector_ground(scenes.projector(wide))
        with prepared(scene):
            assert projectors_of(scene)[0].aspectRatio == 2.0

    @pytest.mark.needs_api('webgpu')
    def test_the_picture_is_kept_while_it_is_unchanged_and_written_again_when_it_changes(self):
        scene = scenes.a_projector_on_the_ground()
        with prepared(scene) as (context, pass_, _planned):
            held = pass_._projector_pictures[0]
            assert held is not None
            drawn_image(context)
            assert pass_._projector_pictures[0] is held
            projectors_of(scene)[0].texture.image = [1, 1, 3, 0x0000FF]
            drawn_image(context)
            assert pass_._projector_pictures[0] is not held

    @pytest.mark.needs_api('webgpu')
    def test_a_still_frame_decodes_no_projector_picture(self, monkeypatch):
        from OpenGLContext.passes import webgpuscene

        with prepared(scenes.two_projectors()) as (context, _pass, _planned):
            decoded = []
            real = webgpuscene.texture_texels
            monkeypatch.setattr(webgpuscene, 'texture_texels', lambda node: decoded.append(node) or real(node))
            drawn_image(context)
            assert not decoded

    @pytest.mark.needs_api('webgpu')
    def test_a_scoped_projector_has_scope_bits_from_the_first_projector_bit(self):
        from OpenGLContext.passes import projectorpass

        with prepared(scenes.a_projector_in_a_group()) as (_context, pass_, _planned):
            scopes = pass_.last_view.view.scopes.scoped
            assert scopes and all(slot >= projectorpass.PROJECTOR_SCOPE_BIT for slot, _ancestors in scopes)

    @pytest.mark.needs_api('webgpu')
    def test_a_layered_draw_has_its_layers_in_its_mapping_block(self):
        with prepared(scenes.modulated_layers()) as (_context, _pass, planned):
            assert words(mesh_draw(planned).mapping, 336, 1)[0] == 2

    @pytest.mark.needs_api('webgpu')
    def test_each_layers_texture_is_its_own_and_is_kept_between_frames(self):
        with prepared(scenes.modulated_layers()) as (context, pass_, planned):
            held = mesh_draw(planned).resources.layers
            assert held.textures[0] is not held.textures[2], 'layer 0 has a texture of its own, a place with none a blank'
            drawn_image(context)
            again = mesh_draw(pass_.prepare(context)).resources.layers
            assert again.textures[:2] == held.textures[:2]

    @pytest.mark.needs_api('webgpu')
    def test_a_cube_map_layer_has_a_cube(self):
        with prepared(scenes.cube_map_alone()) as (_context, pass_, planned):
            cube = mesh_draw(planned).resources.layers.cube
            assert cube is not pass_.no_layers(pass_._device).cube
            assert cube.cube and cube.layers == 6

    @pytest.mark.needs_api('webgpu')
    def test_a_3d_texture_layer_has_a_volume(self):
        with prepared(scenes.volume_across_the_bounds()) as (_context, _pass, planned):
            assert mesh_draw(planned).resources.layers.volume.depth == 2

    @pytest.mark.needs_api('webgpu')
    def test_a_changed_texture_of_a_layer_is_drawn_again(self):
        from OpenGLContext.passes import webgpuscene

        scene = scenes.modulated_layers()
        with scene_context(scene, size=(48, 48), api='webgpu', ibl='off') as context:
            before = drawn_image(context)
            shape = webgpuscene.walk(scene.renderedChildren()).shapes[0][0]
            shape.appearance.texture.texture[0].image = [1, 1, 3, 0x0000FF]
            after = drawn_image(context)
        assert np.abs(before.astype(int) - after.astype(int)).max() > 40

    @pytest.mark.needs_api('webgpu')
    def test_a_texture_layer_that_reads_the_second_coordinate_set_binds_the_extras(self):
        with prepared(scenes.two_coordinate_sets()) as (_context, _pass, planned):
            assert mesh_draw(planned).extras

    @pytest.mark.needs_api('webgpu')
    def test_a_chain_of_the_first_coordinate_set_binds_no_extras(self):
        with prepared(scenes.modulated_layers()) as (_context, _pass, planned):
            assert not mesh_draw(planned).extras

    @pytest.mark.needs_api('webgpu')
    def test_a_volume_layer_with_coordinates_binds_the_extras(self):
        with prepared(scenes.volume_coordinates()) as (_context, _pass, planned):
            assert mesh_draw(planned).extras

    @pytest.mark.needs_api('webgpu')
    def test_a_generator_for_the_first_coordinate_set_is_in_the_mapping_block(self):
        with prepared(scenes.a_generator_for_the_first_set()) as (_context, _pass, planned):
            assert words(mesh_draw(planned).mapping, 336 + webgpulayers.LAYER_BYTES - 48, 1)[0] == texgen.MODES['SPHERE']

    @pytest.mark.needs_api('webgpu')
    def test_shapes_with_stage_chains_are_drawn_apart_whatever_their_textures(self):
        from OpenGLContext.loaders.loader import Loader

        pictures = (scenes.pixels([[0xFF0000]]), scenes.STRIPES) * 2
        shapes = b''.join(
            b"<Transform translation='%d 0 0'>" % (2 * index) + scenes.shape(
                b"<Material diffuseColor='1 1 1'/>" + scenes.multitexture(texture, mode='MODULATE'), b"<Box size='1 1 1'/>")
            + b'</Transform>' for index, texture in enumerate(pictures))
        scene = Loader.loads(b"<X3D version='4.0'><Scene>" + shapes + b'</Scene></X3D>', 'chains.x3d')
        with prepared(scene) as (_context, _pass, planned):
            assert len([each for each in planned.draws if each.kind == 'mesh']) == 4


@pytest.mark.needs_api('webgpu')
def test_the_glossiness_of_a_specular_glossiness_material_changes_the_picture():
    images = []
    for scene in (scenes.specular_glossiness_sphere(), scenes.rough_specular_glossiness_sphere()):
        with scene_context(scene, size=(48, 48), api='webgpu', ibl='off') as context:
            drawn_image(context)
            images.append(drawn_image(context).astype(int))
    assert np.abs(images[0] - images[1]).max() > 40
