"""What a WebGPU frame is made from, worked out with no device.

The scene's shapes and lights, the camera's matrices in WebGPU's clip space,
the interleaved vertices, the uniform blocks: all plain arrays and bytes.
"""

import time

import numpy as np
import pytest

from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.device import framescene as scene
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.meshdata import geometry_arrays


def perspective(fov=1.0, aspect=1.0, near=0.1, far=100.0):
    """An OpenGL projection as the engine stores it: row-vector."""
    f = 1.0 / np.tan(fov / 2.0)
    m = np.zeros((4, 4))
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = -1.0
    m[3, 2] = 2.0 * far * near / (near - far)
    return m


class TestClipSpace:
    def test_the_near_plane_maps_to_depth_zero_and_the_far_plane_to_one(self):
        clip = scene.device_clip(perspective(near=0.1, far=100.0))
        near = np.array([0.0, 0.0, -0.1, 1.0]) @ clip
        far = np.array([0.0, 0.0, -100.0, 1.0]) @ clip
        assert near[2] / near[3] == pytest.approx(0.0, abs=1e-6)
        assert far[2] / far[3] == pytest.approx(1.0, abs=1e-6)

    def test_x_and_y_are_untouched(self):
        projection = perspective()
        point = np.array([0.3, -0.2, -5.0, 1.0])
        gl = point @ projection
        wgpu = point @ scene.device_clip(projection)
        assert wgpu[0] == pytest.approx(gl[0])
        assert wgpu[1] == pytest.approx(gl[1])
        assert wgpu[3] == pytest.approx(gl[3])


class TestUploadLayout:
    def test_a_row_vector_matrix_is_uploaded_in_c_order(self):
        matrix = np.arange(16, dtype=np.float64).reshape(4, 4)
        assert scene.matrix_bytes(matrix) == matrix.astype(np.float32).tobytes()

    def test_wgsl_reads_the_upload_as_the_transpose_and_so_as_a_column_matrix(self):
        translate = np.eye(4)
        translate[3, :3] = (1.0, 2.0, 3.0)          # row-vector: p @ M moves p
        flat = np.frombuffer(scene.matrix_bytes(translate), np.float32)
        column_major = flat.reshape(4, 4).T         # what WGSL's mat4x4 holds
        moved = column_major @ np.array([0.0, 0.0, 0.0, 1.0])
        assert tuple(moved[:3]) == (1.0, 2.0, 3.0)

    def test_the_normal_matrix_keeps_normals_perpendicular_under_a_stretch(self):
        stretch = np.diag([4.0, 1.0, 1.0, 1.0])
        flat = np.frombuffer(scene.normal_matrix_bytes(stretch), np.float32).reshape(4, 4).T
        tangent = np.array([1.0, 1.0, 0.0])
        normal = np.array([1.0, -1.0, 0.0])
        assert float(tangent @ normal) == 0.0
        moved_tangent = tangent @ stretch[:3, :3]
        moved_normal = flat[:3, :3] @ normal
        assert float(moved_tangent @ moved_normal) == pytest.approx(0.0, abs=1e-6)

    def test_a_singular_matrix_has_the_engines_rule_for_its_normal_matrix(self):
        flat_model = np.diag([1.0, 0.0, 2.0, 1.0])
        flat = np.frombuffer(scene.normal_matrix_bytes(flat_model), np.float32).reshape(4, 4)
        assert flat[:3, :3].tolist() == flat_model[:3, :3].tolist()
        assert flat[3].tolist() == [0.0, 0.0, 0.0, 1.0]

    def test_the_normal_matrix_is_the_shared_draw_records(self):
        from OpenGLContext.passes.drawrecords import DrawRecords

        turned = np.eye(4)
        turned[:3, :3] = [[0.0, 2.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 0.5]]
        turned[3, :3] = (3.0, 0.0, 1.0)
        records = DrawRecords.of_stack(turned[None])
        flat = np.frombuffer(scene.normal_matrix_bytes(turned), np.float32).reshape(4, 4)
        assert flat[:3, :3].tolist() == records.normal[0].tolist()


class TestVertices:
    def arrays(self, **extra):
        found = {'POSITION': np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.float32),
                 'NORMAL': np.array([[0, 0, 1]] * 3, np.float32)}
        found.update(extra)
        from OpenGLContext.scenegraph.composedgeometry import ComposedArrays

        return ComposedArrays(attributes=found, indices=None)

    def test_a_vertex_is_position_normal_uv_and_colour(self):
        data, count, indices = scene.vertex_data(self.arrays())
        assert count == 3
        assert len(data) == 3 * scene.VERTEX_FLOATS * 4
        assert scene.VERTEX_FLOATS == 12

    def test_missing_uvs_are_zero_and_missing_colours_are_white(self):
        data, _count, _indices = scene.vertex_data(self.arrays())
        rows = np.frombuffer(data, np.float32).reshape(3, 12)
        assert (rows[:, 6:8] == 0).all()
        assert (rows[:, 8:12] == 1).all()

    def test_rgb_colours_get_an_opaque_alpha(self):
        colours = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1]], np.float32)
        data, _count, _indices = scene.vertex_data(self.arrays(COLOR_0=colours))
        rows = np.frombuffer(data, np.float32).reshape(3, 12)
        assert (rows[:, 11] == 1).all()
        assert tuple(rows[1, 8:11]) == (0.0, 1.0, 0.0)

    def test_the_corners_are_indices_or_every_three_vertices(self):
        _data, _count, indices = scene.vertex_data(self.arrays())
        assert list(indices) == [0, 1, 2]
        assert indices.dtype == np.uint32

    def test_a_box_has_thirty_six_corners(self):
        data, count, indices = scene.vertex_data(geometry_arrays(basenodes.Box(size=(1, 1, 1))))
        assert len(indices) == 36
        assert count == 36 or count == 24

    def test_the_vertex_layout_matches_the_shader_inputs(self):
        layout = scene.VERTEX_LAYOUT
        assert layout.stride == 48
        assert [(a.location, a.offset, a.format.value) for a in layout.attributes] == [
            (0, 0, 'float32x3'), (1, 12, 'float32x3'), (2, 24, 'float32x2'), (3, 32, 'float32x4')]


class TestBlocks:
    def test_an_object_block_is_two_matrices_and_five_vectors(self):
        block = scene.pack_object(
            np.eye(4), {'base_color': (0.5, 0.25, 0.125), 'metallic': 0.1, 'roughness': 0.6,
                        'emissive': (0.0, 0.0, 1.0), 'unlit': 0},
            alpha=0.5, maps=True, vertex_colours=False)
        assert len(block) == scene.OBJECT_BYTES == 208
        tail = np.frombuffer(block[128:], np.float32).reshape(5, 4)
        assert tuple(tail[0]) == (0.5, 0.25, 0.125, 0.5)
        assert tuple(tail[1][:3]) == (0.0, 0.0, 1.0)
        assert tuple(tail[2]) == pytest.approx((0.1, 0.6, 1.0, 0.0))

    def test_a_frame_block_names_the_lights_in_use(self):
        lights = [scene.LightRecord(kind=1, direction=(0, 0, -1))]
        block = scene.pack_frame(np.eye(4), lights, ambient=(0.2, 0.2, 0.2),
                                 exposure=1.5, tone_curve=1, linear=True)
        assert len(block) == scene.FRAME_BYTES
        head = np.frombuffer(block[64:96], np.float32).reshape(2, 4)
        assert tuple(head[0][:3]) == pytest.approx((0.2, 0.2, 0.2))
        assert tuple(head[1]) == (1.5, 1.0, 1.0, 1.0)

    def test_every_light_of_the_frame_is_counted(self):
        lights = [scene.LightRecord(kind=1)] * 300
        block = scene.pack_frame(np.eye(4), lights, (0, 0, 0), 1.0, 0, True)
        head = np.frombuffer(block[64:96], np.float32).reshape(2, 4)
        assert head[1][3] == 300

    def test_a_frame_block_names_no_tiles_until_it_is_told_where_its_lights_are(self):
        block = scene.pack_frame(np.eye(4), [], (0, 0, 0), 1.0, 0, True)
        info = np.frombuffer(block, np.uint32, 4, scene.LIGHT_INFO_OFFSET)
        assert info.tolist() == [0, scene.NO_TILES, 0, 0]

    def test_a_frame_block_is_told_where_its_lights_and_their_tiles_are(self):
        block = scene.pack_frame(np.eye(4), [], (0, 0, 0), 1.0, 0, True)
        told = scene.with_light_info(block, 40, 330, 20)
        assert len(told) == scene.FRAME_BYTES
        assert np.frombuffer(told, np.uint32, 4, scene.LIGHT_INFO_OFFSET).tolist() == [40, 330, 20, 0]
        assert told[:scene.LIGHT_INFO_OFFSET] == block[:scene.LIGHT_INFO_OFFSET]
        assert told[scene.LIGHT_INFO_OFFSET + 16:] == block[scene.LIGHT_INFO_OFFSET + 16:]

    def test_a_light_that_is_sampled_says_so_and_its_source_radius(self):
        row = np.frombuffer(scene.LightRecord(kind=2, sampled=True, source_radius=0.3).pack(), np.float32).reshape(6, 4)[5]
        assert row.tolist() == pytest.approx([1.57, 0.785, 1.0, 0.3])


class TestLights:
    def eye_matrix(self):
        return np.eye(4)

    def lamps(self, *nodes):
        from OpenGLContext.scenegraph import nodepath

        out = []
        for node in nodes:
            out.append((node, nodepath.NodePath([node]), np.eye(4)))
        return out

    def test_a_directional_light_is_a_direction_in_eye_space(self):
        light = basenodes.DirectionalLight(direction=(0, -1, 0), intensity=0.5, color=(1, 0.5, 0.25))
        (record,) = scene.light_records(self.lamps(light), headlight=False)
        assert record.kind == 1
        assert record.direction == pytest.approx((0.0, -1.0, 0.0))
        assert record.intensity == 0.5
        assert record.color == pytest.approx((1.0, 0.5, 0.25))

    def test_a_point_light_has_a_position_and_attenuation(self):
        light = basenodes.PointLight(location=(1, 2, 3), attenuation=(1, 0.5, 0.25), radius=40)
        (record,) = scene.light_records(self.lamps(light), headlight=False)
        assert record.kind == 2
        assert record.position == pytest.approx((1.0, 2.0, 3.0))
        assert record.attenuation == pytest.approx((1.0, 0.5, 0.25))
        assert record.radius == 40

    def test_a_spot_light_has_cone_angles(self):
        light = basenodes.SpotLight(location=(0, 3, 0), direction=(0, -1, 0), cutOffAngle=0.7, beamWidth=0.3)
        (record,) = scene.light_records(self.lamps(light), headlight=False)
        assert record.kind == 3
        assert (record.beam_width, record.cutoff_angle) == pytest.approx((0.3, 0.7))

    def test_a_light_that_is_off_lights_nothing(self):
        light = basenodes.DirectionalLight(on=False)
        assert scene.light_records(self.lamps(light), headlight=False) == []

    def test_the_headlight_is_a_white_directional_light_along_the_view(self):
        (record,) = scene.light_records([], headlight=True)
        assert record.kind == 1
        assert record.direction == (0.0, 0.0, -1.0)
        assert record.color == (1.0, 1.0, 1.0)

    def test_the_headlight_follows_the_scene_lights(self):
        light = basenodes.DirectionalLight()
        records = scene.light_records(self.lamps(light), headlight=True)
        assert [r.kind for r in records] == [1, 1]
        assert records[-1].direction == (0.0, 0.0, -1.0)

    def test_the_view_turns_a_lights_direction(self):
        from OpenGLContext.scenegraph import nodepath

        light = basenodes.DirectionalLight(direction=(0, 0, -1))
        turn = np.eye(4)
        turn[:3, :3] = [[0, 1, 0], [-1, 0, 0], [0, 0, 1]]      # row-vector: d @ R
        (record,) = scene.light_records([(light, nodepath.NodePath([light]), turn)], headlight=False)
        assert record.direction == pytest.approx((0.0, 0.0, -1.0))
        turned = basenodes.DirectionalLight(direction=(1, 0, 0))
        (record,) = scene.light_records([(turned, nodepath.NodePath([turned]), turn)], headlight=False)
        assert record.direction == pytest.approx((0.0, 1.0, 0.0))

    def test_the_headlight_rule_is_the_gl_passes(self):
        assert scene.has_headlight(lights=0) is True
        assert scene.has_headlight(lights=2) is False


class TestWalking:
    def test_shapes_and_lights_are_found_with_their_transforms(self):
        box = basenodes.Shape(geometry=basenodes.Box())
        light = basenodes.PointLight(location=(0, 0, 0))
        moved = basenodes.Transform(translation=(2, 0, 0), children=[box, light])
        walked = scene.walk([moved])
        shapes = [(s, path) for s, path in walked.shapes]
        lamps = [(n, path) for n, path in walked.lights]
        assert len(shapes) == 1 and len(lamps) == 1
        assert shapes[0][0] is box
        assert np.asarray(shapes[0][1].transformMatrix())[3, :3] == pytest.approx((2.0, 0.0, 0.0))

    def test_a_shape_with_no_geometry_is_not_drawn(self):
        walked = scene.walk([basenodes.Shape()])
        assert walked.shapes == []


class TestTextures:
    def test_a_pixel_texture_is_rgba_texels_with_the_first_row_first(self):
        texture = basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
        texels = scene.texture_texels(texture)
        assert texels.shape == (2, 2, 4)
        assert texels.dtype == np.uint8
        assert tuple(texels[0, 0]) == (255, 0, 0, 255)
        assert tuple(texels[1, 1]) == (255, 255, 0, 255)

    def test_a_grey_texture_is_grey_in_all_three_channels(self):
        texture = basenodes.PixelTexture(image=[1, 1, 1, 0x80])
        assert tuple(scene.texture_texels(texture)[0, 0]) == (128, 128, 128, 255)

    def test_a_grey_alpha_texture_keeps_its_alpha(self):
        texture = basenodes.PixelTexture(image=[1, 1, 2, 0x8040])
        assert tuple(scene.texture_texels(texture)[0, 0]) == (128, 128, 128, 64)

    def image_texture(self, array):
        from PIL import Image

        picture = Image.fromarray(array)
        picture.info['url'] = 'memory:test'
        node = basenodes.ImageTexture()
        node.setImage(picture)
        return node

    def test_an_image_texture_is_its_pictures_texels_bottom_row_first(self):
        top, bottom = [255, 0, 0, 255], [0, 0, 255, 255]
        array = np.array([[top, top], [bottom, bottom]], np.uint8)
        texels = scene.texture_texels(self.image_texture(array))
        assert texels.shape == (2, 2, 4)
        assert tuple(texels[0, 0]) == tuple(bottom)
        assert tuple(texels[1, 0]) == tuple(top)

    def test_a_node_that_stores_its_top_row_first_keeps_the_pictures_order(self):
        top, bottom = [255, 0, 0, 255], [0, 0, 255, 255]
        array = np.array([[top, top], [bottom, bottom]], np.uint8)
        node = self.image_texture(array)
        node.TOP_FIRST = True
        texels = scene.texture_texels(node)
        assert tuple(texels[0, 0]) == tuple(top)

    def test_an_rgb_picture_is_opaque(self):
        array = np.zeros((2, 2, 3), np.uint8)
        array[..., 1] = 200
        texels = scene.texture_texels(self.image_texture(array))
        assert (texels[..., 3] == 255).all() and (texels[..., 1] == 200).all()

    def test_a_basis_universal_image_is_read_as_its_first_level(self):
        from PIL import Image

        class BasisStandIn:
            def pil(self):
                return Image.new('RGB', (2, 2), (10, 20, 30))

        node = basenodes.ImageTexture()
        node.TOP_FIRST = True
        node.image = BasisStandIn()
        texels = scene.texture_texels(node)
        assert texels.shape == (2, 2, 4) and tuple(texels[0, 0]) == (10, 20, 30, 255)

    def test_an_image_texture_that_has_not_loaded_has_no_texels(self):
        assert scene.texture_texels(basenodes.ImageTexture()) is None

    def test_a_node_with_no_pixels_has_no_texels(self):
        assert scene.texture_texels(basenodes.PixelTexture()) is None
        assert scene.texture_texels(None) is None


class TestMaterialMaps:
    """What a draw says about the maps its material has: bits, coordinates, extra vertices, mips, samplers."""

    def test_each_core_map_has_the_bit_the_gl_pass_uses(self):
        from OpenGLContext.passes import pbrpass

        for channel in scene.MAP_CHANNELS:
            assert scene.MAP_BITS[channel] == pbrpass.PBR_TEXTURE_BITS[channel]

    def test_a_set_of_channels_is_a_mask_of_their_bits(self):
        assert scene.map_bits(['baseColor', 'normal', 'emissive']) == 1 | 4 | 16
        assert scene.map_bits(['clearcoat']) == 0, 'a channel this pass has no sampler for is not a bit'

    def test_the_mask_and_the_strengths_are_in_the_object_tail(self):
        factors = {'base_color': (1, 1, 1), 'emissive': (0, 0, 0), 'metallic': 0.2, 'roughness': 0.4,
                   'occlusion': 0.75, 'normal_scale': 1.5, 'unlit': 0}
        tail = np.frombuffer(scene.object_tail(factors, 1.0, 1 | 8, True, lightmap_strength=2.0),
                             np.float32).reshape(5, 4)
        assert tail[2].tolist() == pytest.approx([0.2, 0.4, 9.0, 1.0])
        assert tail[3].tolist() == pytest.approx([0.0, 0.75, 1.5, 0.0])
        assert tail[1][3] == 2.0

    def test_the_alpha_cutoff_is_in_the_object_tail_and_is_zero_for_none(self):
        factors = {'base_color': (1, 1, 1), 'emissive': (0, 0, 0), 'metallic': 0.0, 'roughness': 1.0}
        masked = np.frombuffer(scene.object_tail(factors, 1.0, 1, False, alpha_cutoff=0.4), np.float32)
        assert masked.reshape(5, 4)[3, 3] == pytest.approx(0.4)
        assert np.frombuffer(scene.object_tail(factors, 1.0, 1, False), np.float32).reshape(5, 4)[3, 3] == 0.0

    def test_a_draw_outside_a_lights_scope_has_its_bit_in_the_scope_row(self):
        factors = {'base_color': (1, 1, 1), 'emissive': (0, 0, 0), 'metallic': 0.0, 'roughness': 1.0}
        tail = scene.object_tail(factors, 1.0, 0, False)
        assert scene.scoped_tail(tail, 0) == tail
        scoped = np.frombuffer(scene.scoped_tail(tail, 0b101), np.float32).reshape(5, 4)
        assert scoped[4].tolist() == [5.0, 0.0, 0.0, 0.0]
        assert scoped[:4].tolist() == np.frombuffer(tail, np.float32).reshape(5, 4)[:4].tolist()

    def test_a_factor_set_with_no_strengths_has_the_default_of_one(self):
        factors = {'base_color': (1, 1, 1), 'emissive': (0, 0, 0), 'metallic': 0.0, 'roughness': 1.0}
        tail = np.frombuffer(scene.object_tail(factors, 1.0, 0, False), np.float32).reshape(5, 4)
        assert tail[3].tolist() == [0.0, 1.0, 1.0, 0.0]

    def test_the_mapping_block_is_the_codes_and_the_transform_rows(self):
        from OpenGLContext.scenegraph import texturemapping

        block = scene.mapping_bytes(texturemapping.IDENTITY)
        assert len(block) == scene.MAPPING_BYTES == 336 + 496 + 32
        assert np.frombuffer(block[:4], np.uint32)[0] == 0
        rows = np.frombuffer(block[16:144], np.float32).reshape(8, 4)
        assert rows[0].tolist() == [1.0, 0.0, 0.0, 0.0]
        assert rows[1].tolist() == [0.0, 1.0, 0.0, 0.0]

    def test_the_mapping_block_ends_in_the_point_size_which_a_draw_of_points_sets(self):
        from OpenGLContext.scenegraph import drawproperties, texturemapping

        block = scene.mapping_bytes(texturemapping.IDENTITY)
        assert block[-32:] == bytes(32)
        sized = scene.with_point_size(block, drawproperties.PointSize(8.0, 2.0, 12.0, (0.0, 1.0, 0.0)))
        assert len(sized) == len(block) and sized[:-32] == block[:-32]
        assert np.frombuffer(sized[-32:], np.float32).tolist() == [8.0, 2.0, 12.0, 0.0, 0.0, 1.0, 0.0, 0.0]

    @pytest.mark.parametrize('mode, kind, drawn', [
        ('POINTS', 'point', [0, 1, 2]), ('LINES', 'line', [0, 1]), ('LINE_STRIP', 'line', [0, 1, 1, 2]),
        ('LINE_LOOP', 'line', [0, 1, 1, 2, 2, 0])])
    def test_the_lines_or_points_of_a_mesh_are_a_vertex_for_each_end_drawn_with_all_its_attributes(self, mode, kind, drawn):
        from OpenGLContext.scenegraph import pbrmesh

        positions = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0)], np.float32)
        uv = np.array([(0, 0), (0.5, 0), (1, 1)], np.float32)
        colours = np.array([(1, 0, 0), (0, 1, 0), (0, 0, 1)], np.float32)
        mesh = pbrmesh.PBRMesh(positions=positions, texcoords=uv, texcoords1=uv[::-1], colors=colours, draw_mode=getattr(pbrmesh, mode))
        found, arrays = scene.mesh_stream_arrays(mesh)
        assert found == kind
        assert arrays.indices.tolist() == list(range(len(drawn)))
        np.testing.assert_array_equal(arrays.attributes['POSITION'], positions[drawn])
        np.testing.assert_array_equal(arrays.attributes['NORMAL'], [(0, 0, 1)] * len(drawn))
        np.testing.assert_array_equal(arrays.attributes['TEXCOORD_0'], uv[drawn])
        np.testing.assert_array_equal(arrays.attributes['TEXCOORD_1'], uv[::-1][drawn])
        np.testing.assert_array_equal(arrays.attributes['COLOR_0'][:, :3], colours[drawn])
        assert 'TANGENT' not in arrays.attributes

    def test_a_mesh_of_points_with_normals_for_some_of_them_faces_every_point_to_z(self):
        from OpenGLContext.scenegraph import pbrmesh

        mesh = pbrmesh.PBRMesh(positions=np.zeros((2, 3), np.float32), normals=np.array([(1, 0, 0)], np.float32), draw_mode=pbrmesh.POINTS)
        _kind, arrays = scene.mesh_stream_arrays(mesh)
        np.testing.assert_array_equal(arrays.attributes['NORMAL'], [(0, 0, 1)] * 2)

    def test_a_mesh_of_triangles_has_no_lines_or_points(self):
        from OpenGLContext.scenegraph import pbrmesh

        assert scene.mesh_stream_arrays(pbrmesh.PBRMesh(positions=np.zeros((3, 3), np.float32))) is None

    def test_the_mapping_block_ends_in_the_glass_which_is_none_by_default(self):
        from OpenGLContext.scenegraph import texturemapping

        glass = np.frombuffer(scene.mapping_bytes(texturemapping.IDENTITY)[144:176], np.float32).reshape(2, 4)
        assert glass.tolist() == [[0.0, 1.5, 0.0, 0.0], [1.0, 1.0, 1.0, 0.0]]

    def test_the_glass_is_the_factors_in_the_order_the_shader_reads_them(self):
        from OpenGLContext.scenegraph import texturemapping

        packed = scene.pack_glass(0.75, 1.33, 0.5, 2.0, (0.1, 0.2, 0.3), 4.0)
        glass = np.frombuffer(scene.mapping_bytes(texturemapping.IDENTITY, packed)[144:176], np.float32).reshape(2, 4)
        assert glass[0].tolist() == pytest.approx([0.75, 1.33, 0.5, 2.0])
        assert glass[1].tolist() == pytest.approx([0.1, 0.2, 0.3, 4.0])

    def test_a_second_coordinate_set_is_in_the_codes(self):
        from OpenGLContext.scenegraph import texturemapping

        mapping = texturemapping.TextureMapping.of((1 << 5,) + (0,) * 3, texturemapping.IDENTITY.transforms)
        assert np.frombuffer(scene.mapping_bytes(mapping)[:4], np.uint32)[0] == 32

    def test_a_normal_map_needs_the_extra_vertex_buffer(self):
        from OpenGLContext.scenegraph import texturemapping

        assert scene.wants_extras(scene.MAP_BITS['normal'], texturemapping.IDENTITY)
        assert not scene.wants_extras(scene.MAP_BITS['baseColor'], texturemapping.IDENTITY)

    def test_a_channel_on_the_second_coordinate_set_needs_it_too(self):
        from OpenGLContext.scenegraph import texturemapping

        mapping = texturemapping.TextureMapping.of((1 << 10,) + (0,) * 3, texturemapping.IDENTITY.transforms)
        assert scene.wants_extras(scene.MAP_BITS['occlusion'], mapping)

    def test_an_extension_map_on_the_second_coordinate_set_needs_it_too(self):
        from OpenGLContext.scenegraph import texturemapping

        mapping = texturemapping.TextureMapping.of((0, 0, 1 << 10, 0), texturemapping.IDENTITY.transforms)
        assert scene.wants_extras(0, mapping)

    def test_the_tangents_a_material_asks_for_need_the_extra_vertex_buffer(self):
        from OpenGLContext.scenegraph import texturemapping

        assert scene.wants_extras(0, texturemapping.IDENTITY, tangents=True)

    def test_all_four_code_words_are_in_the_mapping_block(self):
        from OpenGLContext.scenegraph import texturemapping

        mapping = texturemapping.TextureMapping.of((1, 2, 3, 4), texturemapping.IDENTITY.transforms)
        assert np.frombuffer(scene.mapping_bytes(mapping)[:16], np.uint32).tolist() == [1, 2, 3, 4]

    def test_the_mapping_block_ends_in_the_extensions_which_are_none_by_default(self):
        from OpenGLContext.scenegraph import texturemapping

        block = scene.mapping_bytes(texturemapping.IDENTITY)[176:336]
        assert len(block) == 160
        assert np.frombuffer(block[:16], np.uint32).tolist() == [0, 0, 0, 0]
        rows = np.frombuffer(block[16:], np.float32).reshape(9, 4)
        assert rows[0].tolist() == [0.0, 0.0, 1.0, 0.0]       # no coat, no retroreflection
        assert rows[1].tolist() == [0.0, 0.0, 0.0, 0.0]       # no sheen
        assert rows[2].tolist() == [1.0, 1.0, 1.0, 1.0]       # an untinted specular of full weight

    def quad_arrays(self, **extra):
        from OpenGLContext.scenegraph.composedgeometry import ComposedArrays

        found = {'POSITION': np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], np.float32),
                 'NORMAL': np.array([(0, 0, 1)] * 4, np.float32),
                 'TEXCOORD_0': np.array([(0, 0), (1, 0), (1, 1), (0, 1)], np.float32)}
        found.update(extra)
        return ComposedArrays(attributes=found, indices=np.array([0, 1, 2, 0, 2, 3], np.uint32))

    def test_the_extras_hold_an_estimated_tangent_along_the_first_coordinate_set(self):
        rows = np.frombuffer(scene.vertex_extras(self.quad_arrays()), np.float32).reshape(4, 11)
        assert rows[:, :3].tolist() == [[1.0, 0.0, 0.0]] * 4
        assert (np.abs(rows[:, 3]) == 1.0).all()

    def test_the_extras_hold_the_geometrys_own_tangent_where_it_has_one(self):
        own = np.array([(0, 1, 0, -1)] * 4, np.float32)
        rows = np.frombuffer(scene.vertex_extras(self.quad_arrays(TANGENT=own)), np.float32).reshape(4, 11)
        assert rows[:, :4].tolist() == own.tolist()

    def test_the_extras_hold_the_second_coordinate_set(self):
        second = np.array([(1, 0), (0, 0), (0, 1), (1, 1)], np.float32)
        rows = np.frombuffer(scene.vertex_extras(self.quad_arrays(TEXCOORD_1=second)), np.float32).reshape(4, 11)
        assert rows[:, 4:6].tolist() == second.tolist()
        assert not rows[:, 6:].any(), 'no volume coordinates and no fog depth'

    def test_the_extras_hold_a_3d_texture_s_coordinates(self):
        volume = np.array([(0, 0, 0, 1), (1, 0, 0.5, 1), (1, 1, 1, 1), (0, 1, 0.5, 1)], np.float32)
        rows = np.frombuffer(scene.vertex_extras(self.quad_arrays(TEXCOORD_3D=volume)), np.float32).reshape(4, 11)
        assert rows[:, 6:10].tolist() == volume.tolist()
        assert not rows[:, 10].any()

    def test_with_no_coordinates_the_tangent_is_zero_so_normal_mapping_is_off(self):
        arrays = self.quad_arrays()
        del arrays.attributes['TEXCOORD_0']
        rows = np.frombuffer(scene.vertex_extras(arrays), np.float32).reshape(4, 11)
        assert not rows.any()

    def test_the_extras_layout_reads_what_the_extras_hold(self):
        layout = scene.EXTRAS_LAYOUT
        assert layout.stride == 44
        assert [(a.location, a.offset, a.format.value) for a in layout.attributes] == [
            (4, 0, 'float32x4'), (5, 16, 'float32x2'), (6, 24, 'float32x4'), (9, 40, 'float32')]

    def test_a_texture_layer_that_reads_more_coordinates_wants_the_extras(self):
        from OpenGLContext.scenegraph import texturemapping

        assert not scene.wants_extras(0, texturemapping.IDENTITY)
        assert scene.wants_extras(0, texturemapping.IDENTITY, layers=True)

    def test_rgba_of_reads_channels_as_gl_does(self):
        grey = scene.rgba_of(np.array([[[7], [9]]], np.uint8))
        assert grey.tolist() == [[[7, 7, 7, 255], [9, 9, 9, 255]]]
        luminance_alpha = scene.rgba_of(np.array([[[7, 100]]], np.uint8))
        assert luminance_alpha.tolist() == [[[7, 7, 7, 100]]]
        assert scene.rgba_of(np.array([[[1, 2, 3]]], np.uint8)).tolist() == [[[1, 2, 3, 255]]]
        assert scene.rgba_of(np.array([[[1, 2, 3, 4]]], np.uint8)).tolist() == [[[1, 2, 3, 4]]]

    def test_blit_linear_reads_each_texel_bilinearly_at_its_centre_and_repeats_the_edge(self):
        texels = np.array([[[0, 0, 0, 0], [200, 100, 50, 255]]], np.uint8)
        stretched = scene.blit_linear(texels, 4)
        assert stretched.shape == (4, 4, 4)
        # Four texels across two: centres at -0.25, 0.25, 0.75, 1.25 in source texels.
        assert stretched[0, :, 0].tolist() == [0, 50, 150, 200]
        assert stretched[0, :, 3].tolist() == [0, 64, 191, 255]
        assert (stretched[1:] == stretched[0]).all()


class TestMipChains:
    def test_a_chain_halves_down_to_one_texel(self):
        levels = scene.mip_chain(np.zeros((8, 4, 4), np.uint8))
        assert [level.shape[:2] for level in levels] == [(8, 4), (4, 2), (2, 1), (1, 1)]

    def test_a_level_is_the_two_by_two_average(self):
        texels = np.zeros((2, 2, 4), np.uint8)
        texels[..., 3] = 255
        texels[0, 0, 0] = 100
        texels[1, 1, 0] = 200
        levels = scene.mip_chain(texels)
        assert tuple(levels[1][0, 0]) == (75, 0, 0, 255)

    def test_the_average_rounds_to_the_nearest_value(self):
        texels = np.array([[[1, 0, 0, 0], [0, 0, 0, 0]], [[0, 0, 0, 0], [0, 0, 0, 0]]], np.uint8)
        assert scene.mip_chain(texels)[1][0, 0, 0] == 0
        texels[0, 1, 0] = 1
        assert scene.mip_chain(texels)[1][0, 0, 0] == 1

    def test_an_srgb_texture_is_averaged_as_light(self):
        texels = np.zeros((2, 2, 4), np.uint8)
        texels[0, :] = 255
        # Half the light of white is 188 as stored; the alpha is coverage and is averaged as it is.
        assert tuple(scene.mip_chain(texels, srgb=True)[1][0, 0]) == (188, 188, 188, 128)

    def test_an_srgb_texture_of_one_colour_keeps_it_at_every_level(self):
        texels = np.full((5, 4, 4), 37, np.uint8)
        assert all((level == 37).all() for level in scene.mip_chain(texels, srgb=True))

    def test_a_one_texel_texture_has_no_more_levels(self):
        assert len(scene.mip_chain(np.zeros((1, 1, 4), np.uint8))) == 1

    def test_a_side_that_is_odd_gives_its_last_texel_the_extra_row(self):
        texels = np.zeros((3, 3, 4), np.uint8)
        texels[2, :] = 150
        levels = scene.mip_chain(texels)
        assert [level.shape[:2] for level in levels] == [(3, 3), (1, 1)]
        assert levels[1][0, 0, 0] == 50

    def test_the_levels_are_the_count_a_device_texture_of_that_size_takes(self):
        for size in ((16, 16), (5, 3), (1, 9), (64, 2)):
            assert len(scene.mip_chain(np.zeros(size + (4,), np.uint8))) == max(size).bit_length()


@pytest.mark.serial
@pytest.mark.performance
def test_the_levels_of_a_large_srgb_picture_are_made_in_seconds():
    """A 2048 square picture is what a game's material brings, and a scene has many."""
    texels = np.random.default_rng(1).integers(0, 256, (2048, 2048, 4), np.uint8)
    started = time.perf_counter()
    scene.mip_chain(texels, srgb=True)
    assert time.perf_counter() - started < 3.0


class TestSamplerState:
    def test_no_texture_is_a_repeating_trilinear_sampler(self):
        assert scene.sampler_state(None) == scene.SamplerState(
            'linear', 'linear', 'linear', 'repeat', 'repeat', True)

    def test_an_engine_texture_is_filtered_trilinearly(self):
        state = scene.sampler_state(basenodes.PixelTexture(image=[2, 2, 3, 0, 0, 0, 0]), (2, 2))
        assert (state.filter, state.min_filter, state.mipmap, state.mips) == ('linear', 'linear', 'linear', True)

    def test_a_texture_that_does_not_repeat_clamps_along_that_axis(self):
        state = scene.sampler_state(basenodes.PixelTexture(repeatS=False, repeatT=True))
        assert (state.wrap_s, state.wrap_t) == ('clamp', 'repeat')

    def test_a_texture_properties_node_says_the_filters_and_the_boundary_modes(self):
        from OpenGLContext.scenegraph import sampler

        properties = sampler.texture_properties(
            wrap_s='MIRRORED_REPEAT', wrap_t='CLAMP_TO_EDGE', minification='NEAREST_PIXEL',
            magnification='NEAREST_PIXEL')
        node = basenodes.PixelTexture(textureProperties=properties)
        state = scene.sampler_state(node)
        assert state == scene.SamplerState('nearest', 'nearest', 'linear', 'mirror', 'clamp', False)

    def test_a_nearest_mipmap_filter_picks_a_level_and_does_not_blend(self):
        from OpenGLContext.scenegraph import sampler

        node = basenodes.PixelTexture(textureProperties=sampler.texture_properties(
            minification='AVG_PIXEL_NEAREST_MIPMAP'))
        state = scene.sampler_state(node)
        assert (state.min_filter, state.mipmap, state.mips) == ('linear', 'nearest', True)


class TestInstanceRecords:
    """What instanced draws are made from: which geometries share a mesh, and the records of each instance."""

    def arrays_of(self, geometry):
        return geometry_arrays(geometry)

    def test_geometries_that_say_they_are_alike_share_a_content_key(self):
        first, second = basenodes.Sphere(radius=1.0), basenodes.Sphere(radius=1.0)
        assert scene.content_key(first, self.arrays_of(first)) == scene.content_key(second, self.arrays_of(second))

    def test_a_different_radius_is_a_different_key(self):
        first, second = basenodes.Sphere(radius=1.0), basenodes.Sphere(radius=2.0)
        assert scene.content_key(first, self.arrays_of(first)) != scene.content_key(second, self.arrays_of(second))

    def test_a_mesh_that_says_it_is_unique_has_no_key_and_its_arrays_are_not_digested(self, monkeypatch):
        import hashlib

        mesh = PBRMesh(positions=np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], np.float32), unique=True)
        arrays = geometry_arrays(mesh)
        monkeypatch.setattr(hashlib, 'blake2b', lambda *args, **named: pytest.fail('a unique mesh was digested'))
        assert scene.content_key(mesh, arrays) is None

    def test_a_geometry_with_no_key_of_its_own_is_named_by_its_arrays(self):
        class Bare:
            """A geometry that answers no content key."""

        def face(height):
            return geometry_arrays(basenodes.IndexedFaceSet(
                coord=basenodes.Coordinate(point=[(0, 0, 0), (1, 0, 0), (1, height, 0)]), coordIndex=[0, 1, 2, -1]))

        keys = [scene.content_key(Bare(), face(height)) for height in (1.0, 1.0, 2.0)]
        assert keys[0] == keys[1] != keys[2]
        assert keys[0][0] == 'arrays'

    def test_the_blocks_of_many_shapes_are_made_in_one_piece_of_arithmetic(self, monkeypatch):
        rng = np.random.default_rng(5)
        views = [rng.uniform(-2, 2, (4, 4)) for _ in range(4)]
        placements = [rng.uniform(-2, 2, (count, 4, 4)) for count in (3, 1, 0, 6)]
        tails = [bytes([number]) * (scene.OBJECT_BYTES - 128) for number in range(4)]
        apart = [scene.placed_blocks(*one) for one in zip(views, placements, tails, strict=True)]
        made = []
        heads = scene.object_head_rows
        monkeypatch.setattr(scene, 'object_head_rows', lambda stack: made.append(len(stack)) or heads(stack))
        assert scene.placed_block_runs(views, placements, tails) == apart
        assert made == [10]
        assert [len(one) for one in apart] == [count * scene.OBJECT_BYTES for count in (3, 1, 0, 6)]
        assert scene.placed_block_runs([], [], []) == []

    def test_a_placement_is_applied_before_the_shapes_own_matrix(self):
        shift = np.eye(4)
        shift[3, :3] = (1.0, 0.0, 0.0)
        view = np.eye(4)
        view[3, :3] = (0.0, 5.0, 0.0)
        tail = bytes(range(80))
        blocks = scene.placed_blocks(view, np.stack([shift, np.eye(4)]), tail)
        assert len(blocks) == 2 * scene.OBJECT_BYTES
        first = np.frombuffer(blocks[:64], np.float32).reshape(4, 4)
        assert first[3, :3].tolist() == [1.0, 5.0, 0.0]
        assert blocks[scene.OBJECT_BYTES - 80:scene.OBJECT_BYTES] == tail

    def test_a_casters_matrix_in_the_lights_view_is_its_world_times_the_view(self):
        world = np.eye(4)
        world[3, :3] = (2.0, 0.0, 0.0)
        view = np.eye(4)
        view[3, :3] = (0.0, 0.0, -3.0)
        records = np.frombuffer(scene.caster_views([world, np.eye(4)], view), np.float32).reshape(2, 20)
        assert scene.CASTER_BYTES == 80
        assert records[0][12:15].tolist() == [2.0, 0.0, -3.0]
        assert records[1][12:15].tolist() == [0.0, 0.0, -3.0]
        assert records[:, 16].tolist() == [0.0, 0.0], 'no joint for a caster that is not posed'

    def test_a_posed_casters_record_names_the_first_joint_of_its_range_plus_one(self):
        records = np.frombuffer(scene.caster_views([np.eye(4)] * 3, np.eye(4), joints=[0.0, 5.0, 12.0]), np.float32).reshape(3, 20)
        assert records[:, 16].tolist() == [0.0, 5.0, 12.0]

    class Caster:
        def __init__(self, mesh, placements=None):
            self.mesh, self.placements = mesh, placements

    def test_casters_of_one_mesh_are_a_group_when_there_are_enough(self):
        casters = [self.Caster('a') for _ in range(4)] + [self.Caster('b'), self.Caster('b')]
        groups, singles = scene.caster_groups(casters, 4)
        assert [(mesh, len(members)) for mesh, members in groups] == [('a', 4)]
        assert singles == casters[4:]

    def test_a_caster_of_placements_counts_them_all(self):
        placed = self.Caster('a', np.zeros((5, 4, 4)))
        groups, singles = scene.caster_groups([placed], 4)
        assert groups == [('a', [placed])] and singles == []

    def test_a_caster_of_placements_is_a_group_below_the_minimum_too(self):
        placed = self.Caster('a', np.zeros((2, 4, 4)))
        groups, singles = scene.caster_groups([placed], 4)
        assert groups == [('a', [placed])] and singles == []

    def test_the_singles_keep_the_order_of_the_casters(self):
        casters = [self.Caster('x'), self.Caster('a'), self.Caster('y'), self.Caster('a')]
        _groups, singles = scene.caster_groups(casters, 4)
        assert singles == casters

    def test_a_matrix_that_mirrors_is_found_by_its_determinant(self):
        stack = np.stack([np.eye(4), np.diag([-1.0, 1.0, 1.0, 1.0]), np.diag([-1.0, -1.0, 1.0, 1.0])])
        assert scene.mirrored(stack).tolist() == [False, True, False]

    def test_a_stack_of_random_matrices_is_told_as_numpys_determinant_tells_it(self):
        generator = np.random.default_rng(11)
        stack = generator.normal(size=(500, 4, 4))
        assert scene.mirrored(stack).tolist() == (np.linalg.det(stack[:, :3, :3]) < 0.0).tolist()

    def test_a_matrix_with_no_volume_is_not_a_mirror(self):
        flat = np.eye(4)
        flat[1, 1] = 0.0
        assert scene.mirrored(flat).tolist() == [False]

    def test_a_mirror_reverses_the_winding_and_nothing_else_does(self):
        assert scene.turned_front_face('ccw', True) == 'cw'
        assert scene.turned_front_face('cw', True) == 'ccw'
        assert scene.turned_front_face('ccw', False) == 'ccw'


class TestBackgroundParts:
    def test_a_side_is_four_vertices_of_a_corner_and_an_image_corner(self):
        from OpenGLContext.scenegraph.cubebackground import face_quad

        rows = np.frombuffer(scene.face_vertices('front'), np.float32).reshape(4, 5)
        positions, texcoords = face_quad('front')
        assert rows[:, :3].tolist() == np.asarray(positions, np.float32).tolist()
        assert rows[:, 3:].tolist() == np.asarray(texcoords, np.float32).tolist()
        assert scene.FACE_LAYOUT.stride == 20 and len(scene.FACE_INDICES) == 6

    def test_a_cube_map_layout_mirrors_the_image_coordinates(self):
        x3d = np.frombuffer(scene.face_vertices('front', 'X3D'), np.float32).reshape(4, 5)
        mirrored = np.frombuffer(scene.face_vertices('front', 'CUBEMAP'), np.float32).reshape(4, 5)
        assert mirrored[:, 3].tolist() == (1.0 - x3d[:, 3]).tolist()
        assert mirrored[:, 4].tolist() == x3d[:, 4].tolist()

    def test_a_layout_that_is_neither_is_refused_by_name(self):
        with pytest.raises(ValueError, match="'SIDEWAYS'"):
            scene.face_vertices('front', 'SIDEWAYS')

    def test_a_panorama_is_opaque_half_floats_that_keep_what_is_brighter_than_one(self):
        radiance = np.zeros((2, 4, 3), np.float32)
        radiance[0, 0] = (30.0, 0.5, 0.0)
        half = scene.half_panorama(radiance)
        assert half.dtype == np.float16 and half.shape == (2, 4, 4)
        assert half[0, 0].tolist() == [30.0, 0.5, 0.0, 1.0]
        assert (half[..., 3] == 1.0).all()

    def test_a_radiance_past_a_halfs_range_is_held_at_its_largest_value(self):
        half = scene.half_panorama(np.full((1, 1, 3), 1e9, np.float32))
        assert half[0, 0, 0] == np.finfo(np.float16).max

    def test_the_exposure_is_where_the_shader_reads_it(self):
        tail = np.frombuffer(scene.panorama_tail(2.5), np.float32).reshape(5, 4)
        assert tail[2, 0] == 2.5 and tail.sum() == 2.5

    def test_the_skybox_is_a_cube_of_twelve_triangles_on_eight_corners(self):
        assert scene.SKYBOX_POSITIONS.shape == (8, 3) and len(scene.SKYBOX_INDICES) == 36
        assert set(scene.SKYBOX_INDICES.tolist()) == set(range(8))
        assert scene.SKYBOX_LAYOUT.stride == 12


class TestCasterBoxes:
    def test_the_corners_of_a_box_hold_the_points(self):
        corners = scene.box_corners(np.array([(0, 0, 0), (1, 2, 3), (0.5, 1, 1)]))
        assert corners.shape == (8, 3)
        assert corners.min(axis=0).tolist() == [0, 0, 0] and corners.max(axis=0).tolist() == [1, 2, 3]
        assert len({tuple(row) for row in corners.tolist()}) == 8

    def test_a_world_places_every_corner(self):
        world = np.eye(4)
        world[3, :3] = (10, 0, 0)
        placed = scene.world_corners(scene.box_corners(np.array([(0, 0, 0), (1, 1, 1)])), [world, np.eye(4)])
        assert placed.shape == (2, 8, 3)
        assert placed[0, :, 0].min() == 10 and placed[1, :, 0].min() == 0

    def test_a_box_each_places_each_by_its_own_world(self):
        boxes = np.stack([scene.box_corners(np.array([(0, 0, 0), (1, 1, 1)])),
                          scene.box_corners(np.array([(0, 0, 0), (5, 5, 5)]))])
        placed = scene.world_corners(boxes, [np.eye(4), np.eye(4)])
        assert placed[0].max() == 1 and placed[1].max() == 5

    def test_the_boxes_of_several_groups_are_placed_in_one_stack_as_each_is_placed_alone(self):
        rng = np.random.default_rng(5)
        parts = []
        for count in (1, 3, 1, 2):
            local = rng.uniform(-2.0, 2.0, (count, 8, 3)) if count > 1 else scene.box_corners(rng.uniform(-1.0, 1.0, (4, 3)))
            worlds = np.tile(np.eye(4), (count, 1, 1))
            worlds[:, 3, :3] = rng.uniform(-9.0, 9.0, (count, 3))
            parts.append((local, worlds))
        together = scene.world_corners_of(parts)
        assert [len(each) for each in together] == [1, 3, 1, 2]
        for placed, (local, worlds) in zip(together, parts, strict=True):
            assert np.array_equal(placed, scene.world_corners(local, worlds))
        assert scene.world_corners_of([]) == []

    def test_a_cube_face_is_turned_over_in_y_as_well_as_taken_to_the_depth_range(self):
        projection = np.asarray(shadowmath.cube_projection(0.5, 20.0), dtype=np.float64)
        flat, turned = scene.device_clip(projection), scene.cube_face_clip(projection)
        point = np.array([0.3, 0.4, -3.0, 1.0])
        assert (point @ turned)[0] == pytest.approx((point @ flat)[0])
        assert (point @ turned)[1] == pytest.approx(-(point @ flat)[1])
        assert (point @ turned)[2:].tolist() == pytest.approx((point @ flat)[2:].tolist())


class TestAmbient:
    class Context:
        def __init__(self, **named):
            self.__dict__.update(named)

    def test_the_pbr_passs_fill_is_none_unless_the_context_names_one(self):
        assert scene.scene_ambient(self.Context(), document=False) == (0.0, 0.0, 0.0)

    def test_a_grey_level_fills_all_three_channels(self):
        assert scene.scene_ambient(self.Context(gltf_scene_ambient=0.3), document=False) == (0.3, 0.3, 0.3)

    def test_an_rgb_colour_is_used_as_it_is(self):
        context = self.Context(gltf_scene_ambient=(0.1, 0.2, 0.3, 0.9))
        assert scene.scene_ambient(context, document=False) == pytest.approx((0.1, 0.2, 0.3))

    def test_a_document_has_no_fill_whatever_the_context_says(self):
        assert scene.scene_ambient(self.Context(gltf_scene_ambient=0.5), document=True) == (0.0, 0.0, 0.0)

    @pytest.mark.parametrize('value', ['bright', (1.0, 2.0), float('nan'), None])
    def test_a_value_that_is_not_a_level_or_a_colour_leaves_the_default(self, value):
        assert scene.scene_ambient(self.Context(gltf_scene_ambient=value), document=False) == (0.0, 0.0, 0.0)


class TestBackgrounds:
    def sky(self):
        return basenodes.Background(
            skyColor=[(0.1, 0.2, 0.7), (0.8, 0.9, 1.0)], skyAngle=[1.4],
            groundColor=[(0.3, 0.2, 0.1), (0.1, 0.1, 0.1)], groundAngle=[1.4])

    def test_a_triangle_strip_becomes_alternating_triangles(self):
        assert scene.strip_triangles(4).tolist() == [0, 1, 2, 2, 1, 3]

    def test_a_strip_too_short_for_a_triangle_has_none(self):
        assert len(scene.strip_triangles(2)) == 0

    def test_a_sky_is_a_ring_of_strips_around_the_vertical(self):
        mesh = scene.background_mesh(self.sky())
        assert mesh is not None
        positions, colours, indices = mesh
        assert positions.shape[1] == 3 and colours.shape == positions.shape
        assert len(indices) % 3 == 0 and int(indices.max()) < len(positions)
        assert float(np.abs(positions[:, 1]).max()) <= 1.0 + 1e-6
        assert 0.0 <= float(colours.min()) and float(colours.max()) <= 1.0

    def test_the_sky_runs_from_the_first_sky_colour_at_the_top_to_the_first_ground_colour_at_the_bottom(self):
        positions, colours, _indices = scene.background_mesh(self.sky())
        top = colours[np.argmax(positions[:, 1])]
        bottom = colours[np.argmin(positions[:, 1])]
        assert tuple(np.round(top, 3)) == (0.1, 0.2, 0.7)
        assert tuple(np.round(bottom, 3)) == (0.3, 0.2, 0.1)

    def test_a_node_with_only_the_default_colours_still_has_a_mesh(self):
        assert scene.background_mesh(basenodes.Background()) is not None

    def test_the_view_that_places_a_background_keeps_the_rotation_and_drops_the_move(self):
        view = np.eye(4)
        view[:3, :3] = [[0, 1, 0], [-1, 0, 0], [0, 0, 1]]
        view[3, :3] = (4.0, 5.0, 6.0)
        stripped = scene.without_translation(view)
        assert (stripped[3, :3] == 0).all() and (stripped[:3, :3] == view[:3, :3]).all()
        assert view[3, 2] == 6.0

    def test_walking_finds_backgrounds_and_fogs(self):
        sky, fog = self.sky(), basenodes.Fog(visibilityRange=10)
        walked = scene.walk([sky, fog])
        assert [n for n, _p in walked.backgrounds] == [sky]
        assert [n for n, _p in walked.fogs] == [fog]
        assert walked.shapes == [] and walked.lights == []


class TestFog:
    def test_a_fog_node_gives_its_mode_density_and_colour(self):
        from OpenGLContext.scenegraph import nodepath

        fog = basenodes.Fog(color=(0.5, 0.6, 0.7), fogType='LINEAR', visibilityRange=20)
        mode, density, colour = scene.fog_parameters(nodepath.NodePath([fog]))
        assert mode == 2 and density == pytest.approx(0.05)
        assert colour == pytest.approx((0.5, 0.6, 0.7))

    def test_no_fog_node_is_no_fog(self):
        mode, density, _colour = scene.fog_parameters(None)
        assert mode == 0 and density == 0.0

    def test_a_range_of_zero_is_no_fog(self):
        from OpenGLContext.scenegraph import nodepath

        mode, _density, _colour = scene.fog_parameters(
            nodepath.NodePath([basenodes.Fog(visibilityRange=0)]))
        assert mode == 0

    def test_the_frame_block_carries_the_fog_and_the_document_flag(self):
        block = scene.pack_frame(np.eye(4), [], (0, 0, 0), 1.0, 0, True,
                                 document=True, fog=(3, 0.25, (0.1, 0.2, 0.3)))
        assert len(block) == scene.FRAME_BYTES
        head = np.frombuffer(block[64:128], np.float32).reshape(4, 4)
        assert head[0][3] == 1.0
        assert tuple(head[2]) == pytest.approx((0.1, 0.2, 0.3, 0.25))
        assert head[3][0] == 3.0


class TestWalkFindsTheCameras:
    def test_viewpoints_and_navigation_infos_are_found_with_their_paths(self):
        view = basenodes.Viewpoint(position=(0, 1, 5))
        nav = basenodes.NavigationInfo(headlight=False)
        moved = basenodes.Transform(translation=(1, 0, 0), children=[basenodes.Viewpoint()])
        walked = scene.walk([view, nav, moved])
        assert [path[-1] for path in walked.viewpoints][0] is view
        assert len(walked.viewpoints) == 2
        assert [path[-1] for path in walked.navigations] == [nav]


class TestLinesAndPoints:
    def lines(self, **named):
        return basenodes.IndexedLineSet(
            coord=basenodes.Coordinate(point=[(0, 0, 0), (1, 0, 0), (1, 1, 0)]),
            coordIndex=[0, 1, 2, -1], **named)

    def test_a_polyline_is_a_pair_of_vertices_for_each_segment(self):
        data, count = scene.line_vertices(self.lines(), (1.0, 1.0, 1.0))
        assert count == 4
        rows = np.frombuffer(data, np.float32).reshape(4, 6)
        assert rows[0, :3].tolist() == [0, 0, 0] and rows[1, :3].tolist() == [1, 0, 0]
        assert rows[2, :3].tolist() == [1, 0, 0] and rows[3, :3].tolist() == [1, 1, 0]

    def test_lines_with_no_colours_take_the_solid_colour(self):
        data, _count = scene.line_vertices(self.lines(), (0.2, 0.4, 0.6))
        rows = np.frombuffer(data, np.float32).reshape(-1, 6)
        assert (rows[:, 3:6] == np.float32([0.2, 0.4, 0.6])).all()

    def test_lines_with_colours_keep_them(self):
        node = self.lines(color=basenodes.Color(color=[(1, 0, 0), (0, 1, 0), (0, 0, 1)]),
                          colorPerVertex=True)
        data, _count = scene.line_vertices(node, (0.2, 0.4, 0.6))
        rows = np.frombuffer(data, np.float32).reshape(-1, 6)
        assert rows[0, 3:6].tolist() == [1, 0, 0] and rows[3, 3:6].tolist() == [0, 0, 1]

    def test_a_line_set_with_no_coordinates_has_no_vertices(self):
        assert scene.line_vertices(basenodes.IndexedLineSet(), (1, 1, 1)) is None

    def points(self, **named):
        return basenodes.PointSet(
            coord=basenodes.Coordinate(point=[(0, 0, 0), (1, 0, 0), (0, 1, 0)]), **named)

    def test_a_point_is_a_position_and_a_colour(self):
        data, count = scene.point_vertices(self.points(), (0.3, 0.3, 0.3))
        assert count == 3
        rows = np.frombuffer(data, np.float32).reshape(3, 6)
        assert rows[1, :3].tolist() == [1, 0, 0]
        assert (rows[:, 3:6] == np.float32([0.3, 0.3, 0.3])).all()

    def test_points_with_a_colour_each_keep_them(self):
        node = self.points(color=basenodes.Color(color=[(1, 0, 0), (0, 1, 0), (0, 0, 1)]))
        data, _count = scene.point_vertices(node, (0.3, 0.3, 0.3))
        rows = np.frombuffer(data, np.float32).reshape(3, 6)
        assert rows[2, 3:6].tolist() == [0, 0, 1]

    def test_fewer_colours_than_points_leave_the_solid_colour(self):
        node = self.points(color=basenodes.Color(color=[(1, 0, 0)]))
        data, _count = scene.point_vertices(node, (0.3, 0.3, 0.3))
        rows = np.frombuffer(data, np.float32).reshape(3, 6)
        assert (rows[:, 3:6] == np.float32([0.3, 0.3, 0.3])).all()

    def test_a_point_sets_size_is_its_own_unless_the_appearance_has_properties(self):
        size = scene.point_size_of(self.points(size=5.0), None)
        assert (size.scale, size.minimum, size.maximum) == (5.0, 5.0, 5.0)

    def test_the_point_size_block_is_scale_limits_attenuation_and_the_viewport(self):
        from OpenGLContext.scenegraph.drawproperties import PointSize

        rows = np.frombuffer(scene.point_block(PointSize(8.0, 2.0, 12.0, (1.0, 0.5, 0.0))),
                             np.float32).reshape(2, 4)
        assert rows[0].tolist() == [8.0, 2.0, 12.0, 0.0]
        assert rows[1].tolist() == [1.0, 0.5, 0.0, 0.0]

    def test_the_viewport_is_in_the_frame_block(self):
        block = scene.pack_frame(np.eye(4), [], (0, 0, 0), 1.0, 0, True, viewport=(96, 48))
        head = np.frombuffer(block[64:128], np.float32).reshape(4, 4)
        assert head[3][1:3].tolist() == [96.0, 48.0]

    def test_a_shapes_solid_colour_is_the_gl_passes(self):
        appearance = basenodes.Appearance(material=basenodes.Material(
            diffuseColor=(0.1, 0.2, 0.3), emissiveColor=(0.9, 0.8, 0.7)))
        shape = basenodes.Shape(appearance=appearance, geometry=self.lines())
        assert scene.solid_colour(shape) == pytest.approx((0.9, 0.8, 0.7))
        assert scene.solid_colour(basenodes.Shape(geometry=self.lines())) == (1.0, 1.0, 1.0)


class TestObjectHeads:
    def matrices(self):
        rng = np.random.default_rng(3)
        found = []
        for _ in range(5):
            moved = np.eye(4)
            moved[:3, :3] = rng.normal(size=(3, 3)) + 2 * np.eye(3)
            moved[3, :3] = rng.normal(size=3)
            found.append(moved)
        return np.array(found)

    def test_each_head_is_the_matrix_and_its_normal_matrix_made_one_at_a_time(self):
        stack = self.matrices()
        heads = scene.object_heads(stack)
        assert len(heads) == 5
        for head, each in zip(heads, stack):
            assert head == scene.matrix_bytes(each) + scene.normal_matrix_bytes(each)

    def test_a_singular_matrix_in_the_stack_has_the_identity_for_a_normal_matrix(self):
        stack = self.matrices()
        stack[2, :3, :3] = 0.0
        heads = scene.object_heads(stack)
        assert heads[2] == scene.matrix_bytes(stack[2]) + scene.normal_matrix_bytes(stack[2])
        assert heads[1] == scene.matrix_bytes(stack[1]) + scene.normal_matrix_bytes(stack[1])

    def test_the_emissive_colour_is_scaled_by_its_strength(self):
        factors = {'base_color': (1, 1, 1), 'emissive': (0.5, 0.25, 0.0), 'emissive_strength': 4.0,
                   'metallic': 0.0, 'roughness': 1.0}
        tail = np.frombuffer(scene.object_tail(factors, 1.0, False, False), np.float32).reshape(5, 4)
        assert tail[1].tolist() == [2.0, 1.0, 0.0, 0.0]

    def test_a_head_and_a_tail_are_an_object_block(self):
        factors = {'base_color': (0.5, 0.25, 1.0), 'emissive': (0.0, 0.5, 0.0), 'metallic': 0.3, 'roughness': 0.6}
        moved = self.matrices()[0]
        block = scene.object_heads(moved[None])[0] + scene.object_tail(factors, 0.8, True, False)
        assert block == scene.pack_object(moved, factors, 0.8, True, False)


class TestDocumentLighting:
    def test_each_shading_sets_the_flat_and_gouraud_words(self):
        assert scene.x3d_shading('phong', 'srgb') == (0.0, 0.0, 0.0, 0.0)
        assert scene.x3d_shading('gouraud', 'srgb') == (0.0, 0.0, 1.0, 0.0)
        assert scene.x3d_shading('flat', 'srgb') == (1.0, 0.0, 1.0, 0.0)
        assert scene.x3d_shading('wireframe', 'srgb')[2] == 1.0

    def test_only_the_linear_colour_space_lights_displayed_colours_in_linear_light(self):
        assert [scene.x3d_shading('phong', space)[1] for space in ('srgb', 'linear_when_physical_material', 'linear')] == [0.0, 0.0, 1.0]

    def test_the_frame_block_holds_the_words_after_the_eye_to_world_matrix(self):
        block = scene.pack_frame(np.eye(4), [], (0, 0, 0), 1.0, 0, True, x3d=(1.0, 0.0, 1.0, 0.0))
        assert len(block) == scene.FRAME_BYTES
        assert np.frombuffer(block[64 + 80 + 64:64 + 80 + 64 + 16], np.float32).tolist() == [1.0, 0.0, 1.0, 0.0]

    def test_a_lights_ambient_intensity_is_the_fourth_word_of_its_colour(self):
        record = scene.LightRecord(kind=2, color=(0.1, 0.2, 0.3), ambient=0.4)
        assert np.frombuffer(record.pack(), np.float32).reshape(6, 4)[1].tolist() == pytest.approx([0.1, 0.2, 0.3, 0.4])

    def test_the_records_of_the_lights_are_found_by_the_slot_of_each(self):
        from OpenGLContext.scenegraph import basenodes

        lamps = [(basenodes.PointLight(on=False), None, np.eye(4)), (basenodes.PointLight(ambientIntensity=0.7), None, np.eye(4)),
                 (basenodes.DirectionalLight(), None, np.eye(4))]
        slots = {}
        records = scene.light_records(lamps, True, slots)
        assert slots == {1: 0, 2: 1}
        assert len(records) == 3
        assert records[0].ambient == pytest.approx(0.7)


class TestLampTable:
    """The table's rows are those ``light_records`` makes of each lamp's model-view."""

    @staticmethod
    def lamps():
        from OpenGLContext.scenegraph import nodepath

        spot = basenodes.SpotLight(location=(0.0, 4.0, 0.0), direction=(0.2, -1.0, 0.1), radius=30.0, cutOffAngle=0.7, beamWidth=0.4)
        point = basenodes.PointLight(location=(2.0, 1.0, 1.0), color=(0.3, 0.6, 1.0), intensity=4.0, radius=6.0, attenuation=(0.1, 0.0, 1.0))
        sun = basenodes.DirectionalLight(direction=(-0.3, -1.0, -0.2), intensity=0.4, ambientIntensity=0.2)
        off = basenodes.PointLight(on=False)
        free = basenodes.PointLight(location=(-3.0, 2.0, -1.0), radius=float('inf'))
        turned = basenodes.Transform(rotation=(0, 1, 0, 0.6), scale=(1.5, 1.5, 1.5), translation=(0.5, 0, 0), children=[spot, point, sun])
        return [(node, nodepath.NodePath([turned, node])) for node in (spot, point, sun)] + [
            (off, nodepath.NodePath([off])), (free, nodepath.NodePath([free]))]

    @staticmethod
    def view():
        turn = np.array([[np.cos(0.4), 0, -np.sin(0.4), 0], [0, 1, 0, 0], [np.sin(0.4), 0, np.cos(0.4), 0], [0, 0, 0, 1]])
        return turn @ np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [1.0, -2.0, -5.0, 1]])

    def reference(self, lamps, view, headlight):
        slots = {}
        records = scene.light_records([(node, path, np.dot(np.asarray(path.transformMatrix()), view)) for node, path in lamps], headlight, slots)
        return np.frombuffer(b''.join(each.pack() for each in records), np.float32).reshape(-1, 24), slots

    @pytest.mark.parametrize('headlight', [False, True])
    def test_the_rows_are_the_records_of_each_lamps_model_view(self, headlight):
        lamps, view = self.lamps(), self.view()
        rows, slots = scene.LampTable(lambda node: node).rows(lamps, headlight, view)
        expected, expected_slots = self.reference(lamps, view, headlight)
        assert slots == expected_slots == {0: 0, 1: 1, 2: 2, 4: 3}
        assert rows.shape == expected.shape == (5 if headlight else 4, 24)
        assert np.allclose(rows, expected, rtol=1e-6, atol=1e-6)

    def test_a_lamp_that_moved_is_carried_to_where_it_is_with_no_new_template(self):
        lamps = self.lamps()
        made = []
        table = scene.LampTable(lambda node: made.append(node) or node)
        view = self.view()
        before, _slots = table.rows(lamps, False, view)
        lamps[0][1][0].translation = (5.0, 0.0, 0.0)
        after, _slots = table.rows(lamps, False, view)
        expected, _slots = self.reference(lamps, view, False)
        assert np.allclose(after, expected, rtol=1e-6, atol=1e-6)
        assert not np.allclose(after[0, 8:11], before[0, 8:11])

    def test_a_field_set_makes_the_lamps_row_again(self):
        from OpenGLContext.passes.device import shadowlayers

        lamps, view = self.lamps(), self.view()
        table = scene.LampTable(shadowlayers.light_token)
        table.rows(lamps, False, view)
        lamps[1][0].intensity = 9.0
        rows, _slots = table.rows(lamps, False, view)
        assert rows[1, 1] == pytest.approx(9.0)

    def test_a_field_set_on_one_lamp_leaves_the_others_templates(self):
        from OpenGLContext.passes.device import shadowlayers

        lamps, view = self.lamps(), self.view()
        tokens = []
        table = scene.LampTable(lambda node: tokens.append(node) or shadowlayers.light_token(node))
        table.rows(lamps, False, view)
        first = shadowlayers.light_token(lamps[0][0]), shadowlayers.light_token(lamps[2][0])
        lamps[1][0].intensity = 9.0
        assert (shadowlayers.light_token(lamps[0][0]), shadowlayers.light_token(lamps[2][0])) == first

    def test_a_frame_in_which_no_lamp_was_set_or_moved_asks_no_lamp_for_its_place(self, monkeypatch):
        from OpenGLContext.passes.device import shadowlayers, changewatch

        lamps, view = self.lamps(), self.view()
        table = scene.LampTable(shadowlayers.light_token, changewatch.Changes())
        first, _slots = table.rows(lamps, False, view)
        asked = []
        original = type(lamps[0][1]).transformMatrix
        monkeypatch.setattr(type(lamps[0][1]), 'transformMatrix', lambda path, *given, **named: asked.append(path) or original(path, *given, **named))
        again, _slots = table.rows(lamps, False, view)
        assert asked == [] and np.array_equal(first, again)
        carried, _slots = table.rows(lamps, True, self.view() @ np.eye(4))
        assert asked == [] and carried.shape[0] == again.shape[0] + 1

    def test_a_lamp_moved_or_set_or_swapped_gives_the_rows_a_scene_of_it_would(self):
        from OpenGLContext.passes.device import shadowlayers, changewatch

        lamps, view = self.lamps(), self.view()
        table = scene.LampTable(shadowlayers.light_token, changewatch.Changes())
        table.rows(lamps, False, view)
        lamps[0][1][0].translation = (5.0, 0.0, 0.0)
        moved, _slots = table.rows(lamps, False, view)
        assert np.allclose(moved, self.reference(lamps, view, False)[0], rtol=1e-6, atol=1e-6)
        lamps[1][0].intensity = 9.0
        set_, _slots = table.rows(lamps, False, view)
        assert set_[1, 1] == pytest.approx(9.0)
        fewer, slots = table.rows(lamps[:3], False, view)
        assert fewer.shape[0] == 3 and slots == {0: 0, 1: 1, 2: 2}

    def test_the_lamps_under_a_transform_that_moves_are_the_only_ones_asked_for_their_places(self, monkeypatch):
        from OpenGLContext.passes.device import shadowlayers, changewatch

        lamps, view = self.lamps(), self.view()
        table = scene.LampTable(shadowlayers.light_token, changewatch.Changes())
        table.rows(lamps, False, view)
        asked = []
        original = type(lamps[0][1]).transformMatrix
        monkeypatch.setattr(type(lamps[0][1]), 'transformMatrix', lambda path, *given, **named: asked.append(path) or original(path, *given, **named))
        lamps[0][1][0].translation = (5.0, 0.0, 0.0)
        moved, _slots = table.rows(lamps, False, view)
        assert len(asked) == 3 and all(each[0] is lamps[0][1][0] for each in asked)
        asked.clear()
        monkeypatch.undo()
        assert np.allclose(moved, self.reference(lamps, view, False)[0], rtol=1e-6, atol=1e-6)

    def test_a_move_after_the_lamps_were_swapped_places_the_lamps_there_are(self):
        from OpenGLContext.passes.device import shadowlayers, changewatch

        lamps, view = self.lamps(), self.view()
        table = scene.LampTable(shadowlayers.light_token, changewatch.Changes())
        table.rows(lamps, False, view)
        lamps[0][1][0].translation = (5.0, 0.0, 0.0)
        table.rows(lamps, False, view)
        fewer = lamps[2:]
        table.rows(fewer, False, view)
        fewer[0][1][0].translation = (-4.0, 1.0, 0.0)
        moved, _slots = table.rows(fewer, False, view)
        assert np.allclose(moved, self.reference(fewer, view, False)[0], rtol=1e-6, atol=1e-6)

    def test_no_lamps_make_no_rows(self):
        rows, slots = scene.LampTable(lambda node: node).rows([], True, np.eye(4))
        assert rows.shape == (1, 24) and not slots

    def test_a_record_is_made_from_its_row(self):
        record = scene.LightRecord(kind=3, intensity=2.0, color=(0.1, 0.2, 0.3), position=(1.0, 2.0, 3.0), direction=(0.0, -1.0, 0.0),
                                   attenuation=(1.0, 0.5, 0.25), radius=7.0, attenuation_floor=0.5, light_range=9.0, beam_width=0.4,
                                   cutoff_angle=0.7, ambient=0.2, sampled=True, source_radius=0.3)
        again = scene.LightRecord.from_row(np.frombuffer(record.pack(), np.float32))
        assert np.allclose(np.frombuffer(again.pack(), np.float32), np.frombuffer(record.pack(), np.float32))
        assert again.sampled and again.kind == 3

    @pytest.mark.parametrize('facing', [False, True])
    @pytest.mark.parametrize('glowing', [False, True])
    def test_a_records_flags_are_the_fourth_float_of_its_position(self, facing, glowing):
        from OpenGLContext.passes.device import lighttiles

        record = scene.LightRecord(kind=2, facing=facing, glowing=glowing)
        row = np.frombuffer(record.pack(), np.float32)
        assert row[lighttiles.FLAGS] == lighttiles.FACES * facing + lighttiles.GLOWS * glowing
        again = scene.LightRecord.from_row(row)
        assert (again.facing, again.glowing) == (facing, glowing)


class TestInverseOf:
    @staticmethod
    def camera(x=1.0, dtype=np.float64):
        matrix = np.array([[0.0, 1.0, 0.0, 0.0], [-1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 2.0, 0.0], [x, 2.0, 3.0, 1.0]], dtype)
        return matrix

    @pytest.mark.parametrize('dtype', [np.float64, np.float32])
    def test_it_is_numpys_inverse_in_the_type_asked(self, dtype):
        matrix = self.camera(dtype=dtype)
        made = scene.inverse_of(matrix)
        assert made.dtype == dtype
        assert np.array_equal(made, np.linalg.inv(matrix))

    def test_an_equal_matrix_is_inverted_once(self):
        assert scene.inverse_of(self.camera(5.0)) is scene.inverse_of(self.camera(5.0))

    def test_a_matrix_changed_in_place_has_its_new_inverse(self):
        matrix = self.camera(6.0)
        scene.inverse_of(matrix)
        matrix[3, 0] = 7.0
        assert np.array_equal(scene.inverse_of(matrix), np.linalg.inv(matrix))

    def test_the_answer_cannot_be_written_to(self):
        with pytest.raises(ValueError):
            scene.inverse_of(self.camera(8.0))[0, 0] = 1.0

    def test_a_matrix_with_no_inverse_raises_each_time(self):
        for _ in range(2):
            with pytest.raises(np.linalg.LinAlgError):
                scene.inverse_of(np.zeros((4, 4)))

    def test_no_more_than_the_kept_number_are_held(self):
        for step in range(3 * scene.KEPT_INVERSES):
            scene.inverse_of(self.camera(100.0 + step))
        assert len(scene._INVERSES) <= scene.KEPT_INVERSES


class TestIndirectRecords:
    """The indirect draw records of a frame's multi-draws: each draw's, then the same in the reverse order."""

    @staticmethod
    def made(sizes, firsts, seed=3):
        generator = np.random.default_rng(seed)
        return [generator.integers(0, 1000, size=(size, 5), dtype=np.uint32) for size in sizes], firsts

    @staticmethod
    def reference(parts, firsts):
        packed, at, offsets = [], 0, []
        for records, first in zip(parts, firsts, strict=True):
            records = records.copy()
            records[:, 4] += first
            offsets.append(at)
            at += 2 * records.nbytes
            packed.append(records.tobytes())
            packed.append(records[::-1].tobytes())
        return b''.join(packed), offsets

    def test_they_are_each_draws_records_then_the_same_reversed_with_their_first_instance_added(self):
        parts, firsts = self.made([3, 1, 4, 2], [0, 3, 4, 8])
        data, offsets = scene.indirect_records(parts, firsts)
        expected, expected_offsets = self.reference(parts, firsts)
        assert data == expected
        assert offsets == expected_offsets

    def test_no_draws_are_no_records(self):
        assert scene.indirect_records([], []) == (b'', [])

    def test_a_second_frame_of_the_same_sizes_is_made_from_its_own_records_and_firsts(self):
        for seed, firsts in ((3, [0, 3, 4, 8]), (7, [2, 9, 10, 40])):
            parts, firsts = self.made([3, 1, 4, 2], firsts, seed=seed)
            data, offsets = scene.indirect_records(parts, firsts)
            expected, expected_offsets = self.reference(parts, firsts)
            assert (data, offsets) == (expected, expected_offsets)

    def test_the_offsets_answered_are_the_callers_to_change(self):
        parts, firsts = self.made([2, 3], [0, 2])
        scene.indirect_records(parts, firsts)[1].append(99)
        assert scene.indirect_records(parts, firsts)[1] == [0, 2 * 2 * scene.RECORD_BYTES]

    def test_the_arrays_it_is_given_are_not_changed(self):
        parts, firsts = self.made([2, 2], [5, 9])
        before = [each.copy() for each in parts]
        scene.indirect_records(parts, firsts)
        assert all(np.array_equal(one, two) for one, two in zip(parts, before, strict=True))


def test_a_node_that_holds_a_list_of_geometries_is_not_walked_as_a_shape():
    """A ``NurbsSet`` has a ``geometry`` list and is not drawn; the shapes that hold its geometries are."""
    from OpenGLContext.scenegraph.basenodes import Box, Shape, Transform
    from OpenGLContext.scenegraph.nurbsx3d import NurbsPatchSurface, NurbsSet

    holder = NurbsSet(geometry=[NurbsPatchSurface()])
    shape = Shape(geometry=Box())
    found = scene.walk([Transform(children=[holder, shape])])
    assert [node for node, _path in found.shapes] == [shape]


def test_the_device_pass_places_what_is_pinned_to_the_view_before_it_walks_the_scene():
    """``Context.placeViewAttachments`` poses a first-person weapon for the frame being drawn, as the GL pass has it."""
    from OpenGLContext.testing.glcontext import vulkan_unavailable
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)
    held = basenodes.Transform(translation=(100, 0, 0), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(4, 4, 1)),
        appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 0, 0))))])
    with scene_context([held], size=(32, 32), api='vulkan') as context:
        context.placeViewAttachments = lambda frame: setattr(held, 'translation', (0, 0, 0))
        found = drawn_image(context)
    assert found[16, 16, 0] > 100
