"""LocalFog, ClipPlane, FogCoordinate, LightGrid and Billboard on WebGPU: the state a draw carries, and what editing each input does to the picture."""

import numpy as np
import pytest
from vrml.x3d import nodes as x3dnodes

from OpenGLContext.passes import webgpumaterial, webgpuscene, webgpustate
from OpenGLContext.render import slang
from OpenGLContext.scenegraph import basenodes, meshgeometry
from OpenGLContext.scenegraph.billboard import UNTURNED, Billboard
from OpenGLContext.scenegraph.fog import FOG_LINEAR, LocalFog
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes
from OpenGLContext.render.device import ShaderStage


class TestPackedState:
    def vectors(self, block):
        return np.frombuffer(block, dtype=np.float32).reshape(-1, 4)

    def test_a_draw_with_none_has_a_block_of_zeros_of_the_size_the_shader_reads(self):
        assert webgpustate.pack_state() == bytes(webgpustate.STATE_BYTES)
        assert webgpustate.STATE_BYTES == 18 * 16

    def test_a_local_fog_is_its_colour_density_and_its_mode_plus_one(self):
        rows = self.vectors(webgpustate.pack_state(fog=(FOG_LINEAR, 0.25, (1.0, 0.5, 0.0))))
        assert rows[0].tolist() == [1.0, 0.5, 0.0, 0.25]
        assert rows[1, 0] == FOG_LINEAR + 1, 'a mode of 0, no fog, is still a fog of the group'

    def test_the_planes_and_how_many_there_are(self):
        planes = np.array([(1, 0, 0, 0), (0, 1, 0, -2)], dtype=np.float32)
        rows = self.vectors(webgpustate.pack_state(planes=planes))
        assert rows[1, 2] == 2.0
        assert rows[5:7].tolist() == planes.tolist()
        assert not rows[7:].any()

    def test_planes_past_the_eighth_are_left_out(self):
        rows = self.vectors(webgpustate.pack_state(planes=np.ones((11, 4))))
        assert rows[1, 2] == webgpustate.MAX_PLANES == 8

    def test_the_grid_light_has_a_flag_and_three_vectors(self):
        rows = self.vectors(webgpustate.pack_state(grid=((0.1, 0.2, 0.3), (0.4, 0.5, 0.6), (0.0, 1.0, 0.0))))
        assert rows[1, 3] == 1.0
        assert rows[2, :3].tolist() == pytest.approx([0.1, 0.2, 0.3])
        assert rows[3, :3].tolist() == pytest.approx([0.4, 0.5, 0.6])
        assert rows[4, :3].tolist() == [0.0, 1.0, 0.0]

    def test_fog_depths_are_a_flag(self):
        assert self.vectors(webgpustate.pack_state(fog_depths=True))[1, 1] == 1.0

    def test_the_index_is_the_scope_rows_second_float_and_nothing_else_changes(self):
        tail = np.arange(20, dtype=np.float32).tobytes()
        found = np.frombuffer(webgpustate.state_scope(tail, 7), dtype=np.float32)
        expected = np.arange(20, dtype=np.float32)
        expected[17] = 7.0
        assert found.tolist() == expected.tolist()
        assert webgpustate.state_scope(tail, 0) == tail

    def test_the_scope_row_is_what_the_object_block_ends_with(self):
        tail = webgpuscene.object_tail({'base_color': (1, 1, 1), 'emissive': (0, 0, 0), 'metallic': 0.0, 'roughness': 1.0}, 1.0, 0, False)
        scoped = webgpustate.state_scope(webgpuscene.scoped_tail(tail, 3, True), 5)
        assert np.frombuffer(scoped[-16:], dtype=np.float32).tolist() == [3.0, 5.0, 1.0, 0.0]


class TestTheTable:
    def test_the_empty_state_is_index_zero_and_equal_states_are_one_entry(self):
        table = webgpustate.StateTable()
        planes = webgpustate.pack_state(planes=[(1, 0, 0, 0)])
        assert table.add(webgpustate.NO_STATE) == 0
        assert table.add(planes) == 1
        assert table.add(planes) == 1
        assert table.add(webgpustate.pack_state(fog_depths=True)) == 2
        assert len(table) == 3 and len(table.data()) == 3 * webgpustate.STATE_BYTES

    def test_a_frame_begins_with_the_empty_state_alone(self):
        table = webgpustate.StateTable()
        table.add(webgpustate.pack_state(fog_depths=True))
        table.reset()
        assert len(table) == 1 and table.data() == webgpustate.NO_STATE


class TestWhatTheGeometryOffers:
    def test_a_fog_coordinate_is_a_depth_for_each_vertex(self):
        quad = meshgeometry.IndexedTriangleSet(
            index=[0, 1, 2, 0, 2, 3], coord=x3dnodes.Coordinate(point=[(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)]),
            fogCoord=x3dnodes.FogCoordinate(depth=[0.0, 0.1, 0.2, 0.3]))
        assert webgpustate.fog_depths_of(quad).tolist() == pytest.approx([0.0, 0.1, 0.2, 0.3])

    def test_a_geometry_with_none_has_none(self):
        assert webgpustate.fog_depths_of(basenodes.Box()) is None
        quad = meshgeometry.IndexedTriangleSet(index=[0, 1, 2], coord=x3dnodes.Coordinate(point=[(0, 0, 0), (1, 0, 0), (1, 1, 0)]))
        assert webgpustate.fog_depths_of(quad) is None

    def test_the_second_vertex_buffer_ends_with_the_depth(self):
        from OpenGLContext.scenegraph.meshdata import geometry_arrays

        box = basenodes.Box()
        arrays = geometry_arrays(box)
        count = len(arrays.attributes['POSITION'])
        rows = np.frombuffer(webgpuscene.vertex_extras(arrays, np.linspace(0, 1, count)), dtype=np.float32).reshape(count, 11)
        assert rows[:, 10].tolist() == pytest.approx(np.linspace(0, 1, count).tolist())
        assert webgpuscene.EXTRAS_LAYOUT.stride == 44
        assert not np.frombuffer(webgpuscene.vertex_extras(arrays), dtype=np.float32).reshape(count, 11)[:, 10].any()

    def test_a_shape_with_a_lightmap_has_baked_light_of_its_own(self):
        shape = scenes.physical_ball((0, 0, 0)).children[0]
        assert not webgpustate.carries_lightmap(shape)
        shape.appearance.material.lightmapTexture = basenodes.ImageTexture()
        assert webgpustate.carries_lightmap(shape)

    def test_the_grid_is_sampled_at_the_middle_of_the_bounds_in_the_world(self):
        asked = []

        class Grid:
            def sample(self, point):
                asked.append(tuple(point))
                return point, point, point

        class Bounds:
            center = (1.0, 2.0, 3.0)

        moved = np.identity(4)
        moved[3, :3] = (10.0, 0.0, 0.0)
        webgpustate.grid_light(Grid(), moved, Bounds())
        webgpustate.grid_light(Grid(), moved, None)
        assert asked == [(11.0, 2.0, 3.0), (10.0, 0.0, 0.0)]


class TestTheWalk:
    def test_the_nodes_the_frame_reads_are_found_with_their_paths(self):
        from OpenGLContext.scenegraph.lightgrid import LightGrid

        fog, plane, grid, turned = LocalFog(), x3dnodes.ClipPlane(), LightGrid(), Billboard()
        found = webgpuscene.walk([basenodes.Group(children=[fog, plane]), grid, turned])
        assert [path[-1] for path in found.local_fogs] == [fog]
        assert [path[-1] for path in found.clip_planes] == [plane]
        assert [path[-1] for path in found.light_grids] == [grid]
        assert [path[-1] for path in found.billboards] == [turned]


SIZE = (48, 48)


def pixel(image, x=24, y=24):
    return image[y, x].astype(int)


def frames(children, count=3, **definition):
    """The context and the last of ``count`` frames of a scene, as ints."""
    with scene_context(children, size=SIZE, api='webgpu', ibl='off', **definition) as context:
        for _ in range(count):
            image = drawn_image(context)
        return context, image.astype(int)


def edited(children, edit, **definition):
    """The centre pixel before and after ``edit`` is made to the scene of ``children``."""
    with scene_context(children, size=SIZE, api='webgpu', ibl='off', **definition) as context:
        for _ in range(3):
            before = drawn_image(context).astype(int)
        edit()
        for _ in range(3):
            after = drawn_image(context).astype(int)
    return before, after


def emissive_ball(radius=1.5):
    return basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0, 0, 0), emissiveColor=(1, 1, 1))),
                           geometry=basenodes.Sphere(radius=radius))


def seen_from_six():
    return basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=0.8)

def entry_of(description, stage):
    """The entry point of ``stage`` in the program of a pipeline description, or None where it has no such stage."""
    found = description.program.description.stage(stage)
    return None if found is None else found.entry


@pytest.mark.usefixtures('webgpu_is_available')
class TestWhatTheDrawsCarry:
    def draws_of(self, children, **definition):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(children, size=SIZE, api='webgpu', ibl='off', **definition) as context:
            drawn_image(context)
            pass_ = webgpu_pass(context)
            planned = pass_.prepare(context)
            return planned, pass_

    def index_of(self, draw):
        return int(np.frombuffer(draw.block[-12:-8], dtype=np.float32)[0])

    @pytest.mark.needs_api('webgpu')
    def test_the_draws_in_a_local_fog_share_a_state_and_the_others_have_none(self):
        fog = LocalFog(color=(1, 0, 0), visibilityRange=9.0)
        inside = [emissive_ball(), emissive_ball()]
        outside = emissive_ball()
        planned, pass_ = self.draws_of([seen_from_six(), basenodes.Group(children=[fog, *inside]), outside])
        by_shape = {id(d.model_view): d for d in planned.draws_of_shapes}
        indices = [self.index_of(d) for d in by_shape.values()]
        assert sorted(indices) == [0, 1, 1]
        assert pass_.report().states == 2

    @pytest.mark.needs_api('webgpu')
    def test_a_scene_with_none_of_them_has_the_empty_table_and_no_sources(self):
        planned, pass_ = self.draws_of([seen_from_six(), emissive_ball()])
        assert pass_.report().states == 1 and pass_.last_view.view.sources is None
        assert all(self.index_of(d) == 0 for d in planned.draws_of_shapes)

    @pytest.mark.needs_api('webgpu')
    def test_a_disabled_fog_and_a_disabled_plane_give_a_draw_nothing(self):
        group = basenodes.Group(children=[LocalFog(enabled=False), x3dnodes.ClipPlane(enabled=False), emissive_ball()])
        planned, pass_ = self.draws_of([seen_from_six(), group])
        assert pass_.report().states == 1
        assert not any(d.clipped for d in planned.draws_of_shapes)

    @pytest.mark.needs_api('webgpu')
    def test_a_clipped_caster_is_drawn_alone_by_its_own_pipeline_in_every_map(self):
        planned, _pass = self.draws_of(scenes.a_clipped_shadow(), shadowCascades=2)
        clipped = [d for layer in planned.map_draws() for d in layer if d.clipped]
        assert clipped and len(clipped) == len(planned.layer_draws)
        assert all(d.kind == 'shadow' and not d.instanced for d in clipped)
        assert all(self.index_of(d) == 1 for d in clipped), 'each map reads the planes of the ball'

    @pytest.mark.needs_api('webgpu')
    def test_a_shape_of_no_state_is_still_drawn_instanced_beside_ones_that_have_it(self):
        group = basenodes.Group(children=[x3dnodes.ClipPlane(plane=(1, 0, 0, 5)), *[emissive_ball(0.2) for _ in range(5)]])
        outside = [emissive_ball(0.2) for _ in range(5)]
        planned, _pass = self.draws_of([seen_from_six(), group, *outside])
        assert sum(1 for d in planned.draws if d.instanced) >= 1


@pytest.mark.usefixtures('webgpu_is_available')
class TestEditingAnInput:
    """Each field a draw's state is made from, set, changes the next frame."""

    def fogged_ball(self):
        fog = LocalFog(color=(1, 0, 0), visibilityRange=9.0)
        return fog, [seen_from_six(), basenodes.Group(children=[fog, emissive_ball()])]

    @pytest.mark.needs_api('webgpu')
    def test_a_local_fogs_colour(self):
        fog, scene = self.fogged_ball()
        before, after = edited(scene, lambda: setattr(fog, 'color', (0, 0, 1)))
        assert pixel(before)[0] > pixel(before)[2] and pixel(after)[2] > pixel(after)[0]

    @pytest.mark.needs_api('webgpu')
    def test_a_local_fogs_range(self):
        fog, scene = self.fogged_ball()
        before, after = edited(scene, lambda: setattr(fog, 'visibilityRange', 1.0))
        assert pixel(after).tolist() == [255, 0, 0], 'fogged to its colour'
        assert pixel(before)[1] > 100, 'a range of 9 leaves the ball most of its colour'

    @pytest.mark.needs_api('webgpu')
    def test_a_local_fogs_type(self):
        fog, scene = self.fogged_ball()
        before, after = edited(scene, lambda: setattr(fog, 'fogType', 'EXPONENTIAL'))
        assert np.abs(before - after).max() > 20

    @pytest.mark.needs_api('webgpu')
    def test_a_local_fog_that_is_switched_off(self):
        fog, scene = self.fogged_ball()
        before, after = edited(scene, lambda: setattr(fog, 'enabled', False))
        assert pixel(before)[1] < 150 and pixel(after).min() > 200, 'the fog is gone'

    @pytest.mark.needs_api('webgpu')
    def test_a_clip_planes_plane_and_whether_it_is_enabled(self):
        plane = x3dnodes.ClipPlane(plane=(1, 0, 0, 0))
        scene = [seen_from_six(), basenodes.Group(children=[plane, emissive_ball()])]
        with scene_context(scene, size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(3):
                half = drawn_image(context).astype(int)
            plane.plane = (-1, 0, 0, 0)
            for _ in range(3):
                other = drawn_image(context).astype(int)
            plane.enabled = False
            for _ in range(3):
                whole = drawn_image(context).astype(int)
        assert pixel(half, 10).max() < 5 and pixel(half, 38).min() > 200
        assert pixel(other, 10).min() > 200 and pixel(other, 38).max() < 5
        assert pixel(whole, 10).min() > 200 and pixel(whole, 38).min() > 200

    @pytest.mark.needs_api('webgpu')
    def test_a_fog_coordinates_depths(self):
        depths = x3dnodes.FogCoordinate(depth=[0.0, 0.0, 0.0, 0.0])
        sheet = meshgeometry.IndexedTriangleSet(
            index=[0, 1, 2, 0, 2, 3], solid=False, coord=x3dnodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
            fogCoord=depths)
        shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0, 0, 0), emissiveColor=(1, 0, 0))),
                                geometry=sheet)
        scene = [seen_from_six(), basenodes.Fog(color=(0, 0, 1), visibilityRange=1000.0), shape]
        before, after = edited(scene, lambda: setattr(depths, 'depth', [1.0, 1.0, 1.0, 1.0]))
        assert pixel(before)[0] > 200 and pixel(after)[2] > 200 and pixel(after)[0] < 50

    @pytest.mark.needs_api('webgpu')
    def test_the_grids_intensity(self):
        grid = scenes.baked_grid()
        scene = [scenes.no_headlight(), grid, scenes.physical_ball((0, 0, 0))]
        before, after = edited(scene, lambda: setattr(grid, 'intensity', 3.0))
        assert pixel(after).sum() > pixel(before).sum() + 30

    @pytest.mark.needs_api('webgpu')
    def test_a_billboards_axis(self):
        card = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0, 0, 0), emissiveColor=(1, 1, 1))),
                               geometry=meshgeometry.IndexedTriangleSet(
                                   index=[0, 1, 2, 0, 2, 3], solid=False,
                                   coord=x3dnodes.Coordinate(point=[(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)])))
        turned = Billboard(axisOfRotation=(0, 1, 0), children=[card])
        scene = [basenodes.Viewpoint(position=(6, 0, 0), orientation=(0, 1, 0, 1.5708), fieldOfView=0.8), turned]
        with scene_context(scene, size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(3):
                faced = drawn_image(context).astype(int)
            assert tuple(turned.facing) != UNTURNED, 'the pass turned it toward the camera'
            turned.axisOfRotation = (1, 0, 0)
            for _ in range(3):
                other = drawn_image(context).astype(int)
        assert pixel(faced).min() > 200, 'the card faces the viewer'
        assert np.abs(faced - other).max() > 100, 'about the x axis the card cannot turn to face a viewer on the x axis'


class TestShaderFeatures:
    """The parts of a draw's state its fragment stage reads, given to the pipeline as the shader's ``FEATURES`` constant."""

    def test_a_draw_with_no_state_reads_none(self):
        assert webgpustate.shader_features(0, clipped=False, zoned=False, mirrored=False) == 0

    def test_a_draw_with_a_state_reads_the_table_and_what_else_it_names(self):
        assert webgpustate.shader_features(3, clipped=False, zoned=False, mirrored=False) == webgpustate.READS_STATE
        everything = webgpustate.shader_features(3, clipped=True, zoned=True, mirrored=True)
        assert everything == (webgpustate.READS_STATE | webgpustate.CLIPS | webgpustate.ZONES | webgpustate.MIRRORS)

    def test_the_bits_are_the_ones_the_shader_declares(self):
        source = (slang.SLANG_DIR / '_lit_frame.slang').read_text(encoding='utf-8')
        for name, bit in (('FEATURE_STATE', webgpustate.READS_STATE), ('FEATURE_PLANES', webgpustate.CLIPS),
                          ('FEATURE_ZONES', webgpustate.ZONES), ('FEATURE_MIRRORS', webgpustate.MIRRORS)):
            assert 'static const uint %s = %du;' % (name, bit) in source


@pytest.mark.usefixtures('webgpu_is_available')
class TestPipelinesAreMadeForWhatTheirDrawsRead:
    """A lit pipeline compiles out the state reads, the planes, the zones and the mirror that none of its draws has."""

    def lit_features(self, children, **definition):
        return {each & webgpustate.STATE_FEATURES for each in self.lit_constants(children, **definition)}

    def lit_omissions(self, children, **definition):
        """The parts of the lit surface each lit pipeline of the scene keeps, as sets of the names in ``webgpumaterial.OMISSIONS``."""
        return {frozenset(name for name, bit in webgpumaterial.OMISSIONS.items() if not each & bit)
                for each in self.lit_constants(children, **definition)}

    def lit_constants(self, children, **definition):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(children, size=SIZE, api='webgpu', ibl='off', **definition) as context:
            drawn_image(context)
            device = context.windowsystem.device
            made = []
            real = device.create_pipeline

            def record(description):
                made.append(description)
                return real(description)

            device.create_pipeline = record
            webgpu_pass(context).recorder.made.clear()
            drawn_image(context)
        return [int(description.constants['FEATURES']) for description in made
                if entry_of(description, ShaderStage.FRAGMENT) in ('fragment_main', 'fragment_instanced')]

    @pytest.mark.needs_api('webgpu')
    def test_a_plain_scene_is_drawn_with_none(self):
        assert self.lit_features([seen_from_six(), emissive_ball()]) == {0}

    @pytest.mark.needs_api('webgpu')
    def test_a_clipped_shape_reads_the_state_and_its_planes_and_a_plain_one_beside_it_none(self):
        group = basenodes.Group(children=[x3dnodes.ClipPlane(plane=(1, 0, 0, 0)), emissive_ball()])
        found = self.lit_features([seen_from_six(), group, basenodes.Transform(translation=(0, 3, 0), children=[emissive_ball(0.2)])])
        assert found == {0, webgpustate.READS_STATE | webgpustate.CLIPS}

    @pytest.mark.needs_api('webgpu')
    def test_a_local_fog_reads_the_state_alone(self):
        group = basenodes.Group(children=[LocalFog(color=(1, 0, 0), visibilityRange=9.0), emissive_ball()])
        assert self.lit_features([seen_from_six(), group]) == {webgpustate.READS_STATE}

    @pytest.mark.needs_api('webgpu')
    def test_a_pbr_material_without_extensions_is_drawn_with_every_part_left_out(self):
        ball = basenodes.Shape(appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.5, 0.2, 0.1))), geometry=basenodes.Sphere())
        assert self.lit_omissions([seen_from_six(), ball]) == {frozenset()}

    @pytest.mark.needs_api('webgpu')
    def test_a_clearcoat_keeps_its_part_and_a_plain_material_beside_it_does_not(self):
        def ball(**fields):
            return basenodes.Shape(appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.5, 0.2, 0.1), **fields)),
                                   geometry=basenodes.Sphere())

        found = self.lit_omissions([seen_from_six(), ball(), basenodes.Transform(translation=(0, 3, 0), children=[ball(clearcoat=0.6)])])
        assert found == {frozenset(), frozenset({'coat'})}

    @pytest.mark.needs_api('webgpu')
    def test_a_material_lit_by_x3ds_rules_keeps_the_documents_part(self):
        assert self.lit_omissions([seen_from_six(), emissive_ball()], lighting='x3d') == {frozenset({'document'})}

    @pytest.mark.needs_api('webgpu')
    def test_leaving_the_unused_parts_out_changes_no_pixel(self, monkeypatch):
        def ball(x, **fields):
            return basenodes.Transform(translation=(x, 0, 0), children=[basenodes.Shape(
                appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.6, 0.3, 0.2), roughness=0.4, **fields)),
                geometry=basenodes.Sphere(radius=0.8))])

        def scene():
            return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=0.8), basenodes.DirectionalLight(direction=(-1, -1, -1), intensity=1.5),
                    basenodes.PointLight(location=(1, 2, 3), intensity=2.0, color=(0.4, 0.5, 1.0)),
                    ball(-1.8), ball(0.0, clearcoat=0.8), ball(1.8, sheenColor=(0.5, 0.2, 0.2), sheenRoughness=0.5)]

        with scene_context(scene(), size=(96, 96), api='webgpu', ibl='off') as context:
            lean = drawn_image(context).astype(int)
        monkeypatch.setattr(webgpumaterial, 'omissions', lambda mapping: 0)
        with scene_context(scene(), size=(96, 96), api='webgpu', ibl='off') as context:
            full = drawn_image(context).astype(int)
        assert lean.std() > 10, 'the balls are in the picture'
        assert np.abs(lean - full).max() <= 1

    @pytest.mark.needs_api('webgpu')
    def test_an_instanced_draw_reads_what_any_of_its_shapes_does(self):
        clipped = basenodes.Group(children=[x3dnodes.ClipPlane(plane=(1, 0, 0, 5)), emissive_ball(0.2)])
        balls = [emissive_ball(0.2) for _ in range(5)]
        found = self.lit_features([seen_from_six(), clipped, *balls])
        assert webgpustate.READS_STATE | webgpustate.CLIPS in found
