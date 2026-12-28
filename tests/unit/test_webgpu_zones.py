"""Zones on WebGPU: the arrays a draw is given, the layers of the probe, and what editing a zone does to the picture."""

import numpy as np
import pytest

from OpenGLContext.passes import webgpustate, webgpuzones, zonelayers
from OpenGLContext.scenegraph import basenodes, nodepath
from OpenGLContext.scenegraph.zone import placed_zones
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_zone_scenes as zone_scenes
from OpenGLContext.render.device import TextureFormat


def placed(*zones):
    """Each ``Zone`` placed at the origin."""
    return placed_zones([(zone, np.identity(4)) for zone in zones])


def box_zone(intensity=0.5, size=(4.0, 4.0, 4.0), **fields):
    return basenodes.Zone(size=size, settings=[basenodes.ZoneEnvironment(intensity=intensity, **fields)])


class TestTheStateOfAZone:
    def test_the_layers_are_the_shaders_arrays_in_one_block_of_the_size_it_reads(self):
        (zone,) = placed(basenodes.Zone(size=(4, 4, 4), blend=1.0, settings=[basenodes.ZoneEnvironment(intensity=0.25)]))
        pack = zonelayers.environment_layers([zone], (-1, -1, -1), (1, 1, 6), lambda each: zonelayers.SCENE_PROBE)
        block = np.frombuffer(webgpuzones.pack_zone_state(pack), dtype=np.float32)
        assert len(block) * 4 == webgpuzones.ZONE_BYTES
        assert block[0] == 1.0, 'a layer'
        assert block[4] == 1.0, 'a box the object crosses, kind 1'
        assert block[72:76].tolist() == [2.0, 2.0, 2.0, 0.0], 'the half extents, after the count, the kinds and four matrices'
        assert block[88:92].tolist() == [0.25, 1.0, -1.0, 0.0], 'intensity, blend and the scene probe'

    def test_an_object_wholly_inside_has_a_constant_layer(self):
        (zone,) = placed(box_zone())
        pack = zonelayers.environment_layers([zone], (-1, -1, -1), (1, 1, 1), lambda each: zonelayers.SCENE_PROBE)
        assert np.frombuffer(webgpuzones.pack_zone_state(pack), dtype=np.float32)[4] == 0.0

    def test_the_index_of_a_zone_is_the_last_float_of_the_grid_direction_and_no_zone_is_zero(self):
        block = np.frombuffer(webgpustate.pack_state(zone=7), dtype=np.float32).reshape(-1, 4)
        assert block[4, 3] == 7.0
        assert webgpustate.pack_state(zone=0) == webgpustate.NO_STATE

    def test_the_table_of_zones_holds_the_empty_state_first(self):
        table = webgpustate.StateTable(webgpuzones.ZONE_BYTES)
        assert table.data() == bytes(webgpuzones.ZONE_BYTES)
        assert len(table) == 1


class TestWhatReachesADraw:
    def draw(self, frame, node, world, probe=lambda zone: zonelayers.SCENE_PROBE):
        shape = basenodes.Shape(geometry=node)
        path = nodepath.NodePath([shape])
        bounds = shape.boundingVolume(None)
        return frame.answer(path, world, bounds, probe), path, bounds

    def test_a_zone_a_box_is_in_reaches_it_and_one_it_is_far_from_does_not(self):
        zone = basenodes.Zone(size=(4, 4, 4), settings=[basenodes.ZoneEnvironment(intensity=0.5)])
        frame = webgpuzones.FrameZones()
        group = nodepath.NodePath([zone])
        assert frame.place([group])
        near = self.draw(frame, basenodes.Box(size=(1, 1, 1)), np.identity(4))[0]
        far_world = np.identity(4)
        far_world[3, :3] = (50, 0, 0)
        far = self.draw(frame, basenodes.Box(size=(1, 1, 1)), far_world)[0]
        assert near.pack is not None and near.pack.count == 1
        assert far.pack is None

    def test_an_answer_is_kept_while_nothing_it_was_made_from_changes(self):
        zone = basenodes.Zone(size=(4, 4, 4), settings=[basenodes.ZoneEnvironment()])
        frame = webgpuzones.FrameZones()
        frame.place([nodepath.NodePath([zone])])
        shape = basenodes.Shape(geometry=basenodes.Box(size=(1, 1, 1)))
        path, world, bounds = nodepath.NodePath([shape]), np.identity(4), shape.boundingVolume(None)
        first = frame.answer(path, world, bounds, lambda each: zonelayers.SCENE_PROBE)
        assert frame.answer(path, world, bounds, lambda each: zonelayers.SCENE_PROBE) is first
        moved = np.identity(4)
        moved[3, :3] = (5, 0, 0)
        assert frame.answer(path, moved, bounds, lambda each: zonelayers.SCENE_PROBE) is not first

    def test_the_zones_are_placed_again_when_one_is_edited_and_the_answers_are_let_go_of(self):
        setting = basenodes.ZoneEnvironment(intensity=0.5)
        zone = basenodes.Zone(size=(4, 4, 4), settings=[setting])
        frame = webgpuzones.FrameZones()
        group = nodepath.NodePath([zone])
        frame.place([group])
        assert not frame.place([group]), 'a zone that has not changed is the same placement'
        epoch = frame.epoch
        setting.intensity = 0.25
        assert frame.place([group]) and frame.epoch == epoch + 1

    def test_the_light_a_zone_names_is_on_inside_it_and_off_outside_every_zone_that_names_it(self):
        light = basenodes.PointLight()
        zone = basenodes.Zone(size=(4, 4, 4), settings=[basenodes.ZoneLights(lights=[light])])
        frame = webgpuzones.FrameZones()
        frame.place([nodepath.NodePath([zone])])
        frame.view(np.identity(4), [light, None])
        inside = self.draw(frame, basenodes.Box(size=(1, 1, 1)), np.identity(4))[0]
        outside_world = np.identity(4)
        outside_world[3, :3] = (50, 0, 0)
        outside = self.draw(frame, basenodes.Box(size=(1, 1, 1)), outside_world)[0]
        assert inside.mask == 0 and outside.mask == 1, 'light 0 is off outside'

    def test_the_nodes_a_zone_hides_are_those_of_the_camera_it_is_inside(self):
        statue = basenodes.Transform()
        zone = basenodes.Zone(size=(4, 4, 4), settings=[basenodes.ZoneVisibility(nodes=[statue], visible=True)])
        frame = webgpuzones.FrameZones()
        frame.place([nodepath.NodePath([zone])])
        assert frame.hidden_at((0, 0, 0)) == frozenset(), 'a camera inside sees what the zone shows'
        assert frame.hidden_at((50, 0, 0)) == frozenset([statue]), 'one outside does not'
        assert frame.hidden_at(None) == frozenset()

    def test_the_hidden_nodes_are_worked_out_once_for_a_camera_that_stays_and_zones_that_stay(self, monkeypatch):
        statue = basenodes.Transform()
        zone = basenodes.Zone(size=(4, 4, 4), settings=[basenodes.ZoneVisibility(nodes=[statue], visible=True)])
        paths = [nodepath.NodePath([zone])]
        frame = webgpuzones.FrameZones()
        frame.place(paths)
        asked = []
        real = webgpuzones.zonelayers.hidden_nodes
        monkeypatch.setattr(webgpuzones.zonelayers, 'hidden_nodes', lambda *found: asked.append(1) or real(*found))
        for _frame in range(3):
            frame.place(paths)
            assert frame.hidden_at((50, 0, 0)) == frozenset([statue])
        assert len(asked) == 1, 'three frames at one point asked the zones once'
        assert frame.hidden_at((0, 0, 0)) == frozenset() and len(asked) == 2, 'another point is asked'
        zone.settings[0].visible = False
        frame.place(paths)
        assert frame.hidden_at((0, 0, 0)) == frozenset([statue]) and len(asked) == 3, 'a setting that was set is asked again'


class CountingPath(nodepath.NodePath):
    """A path that says how many times it was asked for its matrix."""

    asked = 0

    def transformMatrix(self, *args, **kwargs):
        self.asked += 1
        return super().transformMatrix(*args, **kwargs)


class TestPlacingByTheStamp:
    """A frame in which no node on the zones' paths was touched asks the paths nothing."""

    def scene(self):
        from OpenGLContext.passes import webgpuwatch

        zone = box_zone()
        place = basenodes.Transform(translation=(0.0, 0.0, 0.0), children=[zone])
        path = CountingPath([place, zone])
        changes = webgpuwatch.Changes()
        return zone, place, path, changes, changes.stamp(), webgpuzones.FrameZones()

    def test_the_first_frame_places_the_zones_and_the_next_asks_no_path_for_its_matrix(self):
        _zone, _place, path, _changes, stamp, frame = self.scene()
        assert frame.place([path], stamp) is True
        asked = path.asked
        assert frame.place([path], stamp) is False
        assert path.asked == asked

    def test_a_transform_above_a_zone_that_moved_places_the_zone_again(self):
        zone, place, path, _changes, stamp, frame = self.scene()
        frame.place([path], stamp)
        place.translation = (10.0, 0.0, 0.0)
        assert frame.place([path], stamp) is True
        assert frame.zones[0].zone is zone
        assert frame.zones[0].matrix[3][0] == 10.0

    def test_a_field_of_a_zone_that_was_set_places_the_zone_again(self):
        zone, _place, path, _changes, stamp, frame = self.scene()
        frame.place([path], stamp)
        zone.size = (8.0, 8.0, 8.0)
        assert frame.place([path], stamp) is True

    def test_a_setting_of_a_zone_that_was_set_places_the_zone_again(self):
        zone, _place, path, _changes, stamp, frame = self.scene()
        frame.place([path], stamp)
        zone.settings[0].intensity = 1.0
        assert frame.place([path], stamp) is True
        assert frame.zones[0].zone is zone

    def test_a_setting_added_to_a_zone_is_watched_from_then_on(self):
        zone, _place, path, _changes, stamp, frame = self.scene()
        frame.place([path], stamp)
        added = basenodes.ZoneEnvironment(intensity=0.1)
        zone.settings = [*zone.settings, added]
        assert frame.place([path], stamp) is True
        added.intensity = 0.9
        assert frame.place([path], stamp) is True

    def test_other_paths_are_placed_again_with_the_same_stamp(self):
        _zone, _place, path, _changes, stamp, frame = self.scene()
        frame.place([path], stamp)
        other = CountingPath(list(path))
        frame.place([other], stamp)
        assert other.asked

    def test_without_a_stamp_every_frame_asks_the_paths(self):
        _zone, _place, path, _changes, _stamp, frame = self.scene()
        frame.place([path])
        asked = path.asked
        frame.place([path])
        assert path.asked > asked


class TestObjectsThatMove:
    """A moved object keeps its answer while it is within its slack, and the objects that are stale are classified together."""

    PROBE = staticmethod(lambda each: zonelayers.SCENE_PROBE)

    def scene(self, count=1, size=(4, 4, 4)):
        frame = webgpuzones.FrameZones()
        frame.place([nodepath.NodePath([box_zone(size=size)])])
        shapes = [basenodes.Shape(geometry=basenodes.Box(size=(1, 1, 1))) for _ in range(count)]
        paths = [nodepath.NodePath([shape]) for shape in shapes]
        bounds = [shape.boundingVolume(None) for shape in shapes]
        return frame, paths, bounds

    @staticmethod
    def at(x, y=0.0, z=0.0, scale=1.0):
        world = np.identity(4)
        world[3, :3] = (x, y, z)
        world[0, 0] = world[1, 1] = world[2, 2] = scale
        return world

    @pytest.fixture
    def calls(self, monkeypatch):
        counted = {'one': 0, 'many': 0}
        one, many = zonelayers.ZoneTable.classify, zonelayers.ZoneTable.classify_many

        def counting_one(table, *arguments):
            counted['one'] += 1
            return one(table, *arguments)

        def counting_many(table, *arguments):
            counted['many'] += 1
            return many(table, *arguments)

        monkeypatch.setattr(zonelayers.ZoneTable, 'classify', counting_one)
        monkeypatch.setattr(zonelayers.ZoneTable, 'classify_many', counting_many)
        return counted

    def test_an_object_far_from_the_zone_keeps_its_answer_as_it_moves_a_little(self, calls):
        frame, (path,), (bounds,) = self.scene()
        first = frame.answer(path, self.at(60.0), bounds, self.PROBE)
        for step in range(1, 6):
            assert frame.answer(path, self.at(60.0 + step), bounds, self.PROBE) is first
        assert first.pack is None and calls['one'] + calls['many'] == 1

    def test_an_object_that_moves_past_its_slack_is_classified_again(self):
        frame, (path,), (bounds,) = self.scene()
        first = frame.answer(path, self.at(60.0), bounds, self.PROBE)
        assert first.slack > 50.0
        into = frame.answer(path, self.at(0.0), bounds, self.PROBE)
        assert into is not first and into.pack is not None

    def test_an_object_next_to_the_zone_has_little_room_and_is_classified_again_at_a_small_move(self):
        frame, (path,), (bounds,) = self.scene()
        near = frame.answer(path, self.at(3.5), bounds, self.PROBE)
        assert near.slack == pytest.approx(1.5 - 3 ** 0.5 / 2, abs=1e-6), "the distance to the zone, less the radius of the box"
        assert frame.answer(path, self.at(2.0), bounds, self.PROBE) is not near

    def test_an_object_that_is_scaled_up_is_classified_again(self):
        frame, (path,), (bounds,) = self.scene()
        first = frame.answer(path, self.at(60.0), bounds, self.PROBE)
        assert frame.answer(path, self.at(60.0, scale=3.0), bounds, self.PROBE) is not first

    def test_an_object_that_turns_in_place_keeps_its_answer(self):
        frame, (path,), (bounds,) = self.scene()
        first = frame.answer(path, self.at(60.0), bounds, self.PROBE)
        turned = self.at(60.0)
        turned[:2, :2] = [[0.0, 1.0], [-1.0, 0.0]]
        assert frame.answer(path, turned, bounds, self.PROBE) is first

    def test_an_object_with_no_bounds_is_classified_again_each_time_it_moves(self):
        frame, (path,), _bounds = self.scene()
        first = frame.answer(path, self.at(60.0), None, self.PROBE)
        assert first.slack == 0.0
        assert frame.answer(path, self.at(61.0), None, self.PROBE) is not first

    def test_a_zone_that_changes_lets_go_of_every_answer(self):
        frame, (path,), (bounds,) = self.scene()
        first = frame.answer(path, self.at(60.0), bounds, self.PROBE)
        frame.place([nodepath.NodePath([box_zone(size=(200, 4, 4))])])
        assert frame.answer(path, self.at(60.0), bounds, self.PROBE) is not first

    def test_the_objects_that_moved_are_classified_in_one_call(self, calls):
        frame, paths, bounds = self.scene(count=40)
        frame.refresh([(path, self.at(float(index)), box) for index, (path, box) in enumerate(zip(paths, bounds))])
        assert calls['many'] == 1 and calls['one'] == 0
        moved = [(path, self.at(float(index) + 0.25), box) for index, (path, box) in enumerate(zip(paths, bounds))]
        calls['many'] = 0
        frame.refresh(moved)
        assert calls['many'] == 1, 'the objects next to the zone, which have no room, are classified together again'
        calls['many'] = 0
        frame.refresh([(path, world, box) for (path, world, box) in moved])
        assert calls['many'] == 0 and calls['one'] == 0, 'objects that have not moved are not asked about'

    def test_an_answer_after_a_refresh_is_the_one_a_single_classification_gives(self):
        frame, paths, bounds = self.scene(count=3)
        worlds = [self.at(0.0), self.at(3.5), self.at(60.0)]
        frame.refresh(list(zip(paths, worlds, bounds)))
        alone = webgpuzones.FrameZones()
        alone.place([nodepath.NodePath([box_zone()])])
        for path, world, box in zip(paths, worlds, bounds):
            batched = frame.answer(path, world, box, self.PROBE)
            single = alone.answer(path, world, box, self.PROBE)
            assert (batched.pack is None) == (single.pack is None)
            if batched.pack is not None:
                assert np.allclose(batched.pack.to_local, single.pack.to_local) and batched.pack.count == single.pack.count
            assert batched.slack == pytest.approx(single.slack)

    @pytest.mark.needs_api('webgpu')
    def test_a_scene_of_a_moving_crowd_asks_the_table_once_a_frame(self, calls):
        scene = zone_scenes.SCENES['a zone dims the environment']()
        with scene_context(scene, size=(48, 48), api='webgpu', ibl='off') as context:
            for _ in range(3):
                drawn_image(context)
        assert calls['one'] == 0


class TestTheLayersOfTheProbe:
    def test_the_arrays_are_made_for_the_next_power_of_two_cubes(self):
        assert [webgpuzones.capacity_for(count) for count in (1, 2, 3, 4, 5, 9)] == [1, 2, 4, 4, 8, 16]

    def test_a_layer_is_held_for_a_zone_and_freed_with_it(self):
        layers = webgpuzones.ProbeLayers()
        zone_a, zone_b = box_zone(), box_zone()
        both = placed(zone_a, zone_b)
        for each in both:
            layers.schedule.request(each.zone)
        layers.sources[layers.schedule.layer_of(both[1].zone)] = ('capture', object())
        layers.keep(both[:1])
        assert layers.schedule.layer_of(both[0].zone) == 1 and layers.schedule.layer_of(both[1].zone) is None
        assert layers.sources == {}, 'what the layer was filled from goes with it'

    def test_the_keys_of_the_layers_are_the_zones_and_the_lights_they_name(self):
        from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight

        light = ImageBasedLight()
        zone = basenodes.Zone(size=(2, 2, 2), settings=[basenodes.ZoneEnvironment(light=light)])
        layers = webgpuzones.ProbeLayers()
        assert layers.keys_of(placed(zone)) == {zone, light}


SIZE = (64, 64)


def frames(children, count=3, **definition):
    with scene_context(children, size=SIZE, api='webgpu', ibl='full', **definition) as context:
        for _ in range(count):
            image = drawn_image(context)
        return context, image.astype(int)


@pytest.mark.usefixtures('webgpu_is_available')
class TestOnTheDevice:
    @pytest.mark.needs_api('webgpu')
    def test_a_scene_with_no_zones_has_no_table_of_zones_and_carries_no_index(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(zone_scenes.courtyard(), size=SIZE, api='webgpu', ibl='full') as context:
            drawn_image(context)
            pass_ = webgpu_pass(context)
            planned = pass_.prepare(context)
        assert pass_.report().zone_states == 1 and pass_.last_view.view.sources is None
        assert not any(np.frombuffer(d.block[-12:-8], dtype=np.float32)[0] for d in planned.draws_of_shapes)

    @pytest.mark.needs_api('webgpu')
    def test_the_draws_a_zone_reaches_carry_the_index_of_its_layers(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(zone_scenes.a_zone_dims_the_environment(), size=SIZE, api='webgpu', ibl='full') as context:
            drawn_image(context)
            pass_ = webgpu_pass(context)
            planned = pass_.prepare(context)
        indices = [int(np.frombuffer(d.block[-12:-8], dtype=np.float32)[0]) for d in planned.draws_of_shapes]
        assert 0 in indices and max(indices) >= 1, 'the sphere outside has none and the ones the zone reaches have'
        assert pass_.report().zone_states >= 2

    @pytest.mark.needs_api('webgpu')
    def test_a_zone_is_edited_and_the_picture_follows(self):
        scene = zone_scenes.a_zone_dims_the_environment()
        setting = next(child for child in scene if isinstance(child, basenodes.Transform)
                       and getattr(child.children[0], 'settings', None)).children[0].settings[0]
        with scene_context(scene, size=SIZE, api='webgpu', ibl='full') as context:
            for _ in range(3):
                dim = drawn_image(context).astype(int)
            setting.intensity = 1.0
            for _ in range(3):
                full = drawn_image(context).astype(int)
        assert full[44, 12].sum() > dim[44, 12].sum() + 60, 'the sphere in the zone is brighter'
        assert abs(full[44, 52].sum() - dim[44, 52].sum()) < 10, 'the sphere outside is as it was'

    @pytest.mark.needs_api('webgpu')
    def test_a_zone_that_hides_a_node_from_outside_leaves_it_out_of_the_draws(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(zone_scenes.a_zone_that_shows_a_shape_from_inside(), size=SIZE, api='webgpu', ibl='full') as context:
            drawn_image(context)
            drawn_count = len(webgpu_pass(context).prepare(context).draws_of_shapes)
        with scene_context(zone_scenes.a_zone_that_hides_a_shape_from_inside(), size=SIZE, api='webgpu', ibl='full') as context:
            drawn_image(context)
            shown_count = len(webgpu_pass(context).prepare(context).draws_of_shapes)
        assert shown_count == drawn_count + 1

    @pytest.mark.needs_api('webgpu')
    def test_a_capturing_zone_takes_a_layer_a_cube_of_its_own_and_a_probe_of_two_cubes(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(zone_scenes.a_zone_that_captures_its_probe(), size=SIZE, api='webgpu', ibl='full') as context:
            for _ in range(6):
                drawn_image(context)
            pass_ = webgpu_pass(context)
            layers = pass_._zone_layers
            assert layers is not None and layers.schedule.layers == 2 and pass_._probe.layers == 2
            (layer, (kind, held)) = next(iter(layers.sources.items()))
            assert layer == 1 and kind == 'capture'
            assert held.color.format == TextureFormat.RGBA16_FLOAT and held.color.mip_levels == 8
            assert layers.schedule.captured(next(iter(pass_._zone_cubes))) == 2, 'two captures when it is first lit'

    @pytest.mark.needs_api('webgpu')
    def test_a_captures_shadows_do_not_follow_the_camera(self):
        """A zone's cube holds the same light where the camera looks at the whole courtyard and where it looks down at the sphere outside the zone."""
        from OpenGLContext.passes.renderpass import webgpu_pass

        def captured(**view):
            scene = zone_scenes.a_zone_that_captures_its_probe_in_the_shade()
            viewpoint = next(child for child in scene if isinstance(child, basenodes.Viewpoint))
            for name, value in view.items():
                setattr(viewpoint, name, value)
            with scene_context(scene, size=SIZE, api='webgpu', ibl='full') as context:
                for _ in range(8):
                    drawn_image(context)
                cube = next(iter(webgpu_pass(context)._zone_cubes.values()))
                return np.stack([context.windowsystem.device.read_texture(cube.color, layer=face) for face in range(6)])[..., :3].astype(float)

        wide = captured()
        aside = captured(position=(2.5, 6.0, 0.01), orientation=(1.0, 0.0, 0.0, -1.5707), fieldOfView=0.2)
        assert np.abs(wide - aside).mean() < 0.05 * wide.mean(), (wide.mean(), aside.mean())

    @pytest.mark.needs_api('webgpu')
    def test_a_capture_holds_a_colour_background_where_the_zone_is_open_to_it(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        scene = [*zone_scenes.a_zone_that_captures_its_probe(), basenodes.SimpleBackground(color=(0.8, 0.1, 0.1))]
        with scene_context(scene, size=SIZE, api='webgpu', ibl='full') as context:
            for _ in range(6):
                drawn_image(context)
            cube = next(iter(webgpu_pass(context)._zone_cubes.values()))
            # The room has no roof: the middle of the +y face is the background.
            above = context.windowsystem.device.read_texture(cube.color, layer=2)
        red, green, blue = (float(v) for v in above[above.shape[0] // 2, above.shape[1] // 2, :3])
        assert red > 0.4 and green < 0.1 * red and blue < 0.1 * red, (red, green, blue)

    @pytest.mark.needs_api('webgpu')
    def test_a_zone_lit_by_an_image_light_has_it_in_a_layer(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(zone_scenes.a_zone_lit_by_an_image_light(), size=SIZE, api='webgpu', ibl='full') as context:
            for _ in range(5):
                drawn_image(context)
            pass_ = webgpu_pass(context)
            layers = pass_._zone_layers
            assert layers is not None and [kind for kind, _light in layers.sources.values()] == ['light']
            assert pass_._probe.layers == 2

    @pytest.mark.needs_api('webgpu')
    def test_a_probe_made_again_is_filled_again_from_what_its_layers_were_made_from(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(zone_scenes.a_zone_lit_by_an_image_light(), size=SIZE, api='webgpu', ibl='full') as context:
            for _ in range(5):
                before = drawn_image(context).astype(int)
            pass_ = webgpu_pass(context)
            pass_.grow_probe(5)
            assert pass_._probe.layers == 8
            for _ in range(2):
                after = drawn_image(context).astype(int)
        assert np.abs(before - after).max() <= 1, 'the layer was filled again from the light'
