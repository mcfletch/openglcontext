"""Planar reflections on WebGPU: what a mirror is given, the atlas its views are drawn into, and what the definition changes."""

import numpy as np
import pytest

from OpenGLContext.passes import webgpumirrors, webgpuzones
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.zone import placed_zones
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_mirror_scenes as scenes
from tests.unit import webgpu_zone_scenes as zone_scenes

SIZE = (96, 96)


def lookup(**fields):
    base = dict(matrix=np.arange(16, dtype=np.float32).reshape(4, 4), transform=(0.5, 0.25, 0.125, 0.75), bounds=(0.1, 0.2, 0.3, 0.4),
                normal=(0.0, 0.0, 1.0), distortion=2.5, replace=False, reflectance=0.8)
    base.update(fields)
    return type('Found', (), base)()


class TestWhatAMirrorReads:
    def test_a_state_is_a_matrix_and_four_vectors(self):
        assert webgpumirrors.MIRROR_BYTES == 64 + 4 * 16
        assert len(webgpumirrors.pack_mirror(lookup(), 0.0)) == webgpumirrors.MIRROR_BYTES

    def test_the_vectors_follow_the_matrix_in_the_order_the_shader_reads_them(self):
        packed = np.frombuffer(webgpumirrors.pack_mirror(lookup(), 3.0), dtype=np.float32)
        assert packed[:16].tolist() == list(range(16))
        assert packed[16:20].tolist() == [0.5, 0.25, 0.125, 0.75]
        assert packed[20:24].tolist() == pytest.approx([0.1, 0.2, 0.3, 0.4])
        assert packed[24:28].tolist() == [0.0, 0.0, 1.0, 2.5]
        assert packed[28:32].tolist() == [0.0, pytest.approx(0.8), 3.0, 0.0]

    def test_a_mirror_that_replaces_its_surface_says_so(self):
        packed = np.frombuffer(webgpumirrors.pack_mirror(lookup(replace=True), 0.0), dtype=np.float32)
        assert packed[28] == 1.0

    def test_a_mirror_is_a_draw_record_the_planner_reads(self):
        shape = object()
        record = webgpumirrors.mirror_record(shape, ('path',), np.identity(4), None, np.identity(4))
        assert record[5] is shape and record[4] == ('path',) and record[2] is not None
        assert record[1].dtype == np.float32 and record[1].shape == (4, 4)


class TestTheTileASlotIs:
    class Sized:
        def __init__(self, size):
            self.size = size

        slot = webgpumirrors.Atlas.slot

    def test_a_tile_grows_by_the_gutter_each_side(self):
        found = self.Sized((80, 80)).slot((20, 20, 10, 10))
        gutter = webgpumirrors.GUTTER
        assert found == (20 - gutter, 20 - gutter, 10 + 2 * gutter, 10 + 2 * gutter)

    def test_a_tile_at_the_edge_stops_at_the_atlas(self):
        assert self.Sized((80, 80)).slot((0, 70, 10, 10)) == (0, 70 - webgpumirrors.GUTTER, 10 + webgpumirrors.GUTTER, 10 + webgpumirrors.GUTTER)


class TestZonesThatSayWhichMirrorsDraw:
    def placed(self, *zones):
        found = webgpuzones.FrameZones()
        found.zones = placed_zones([(zone, np.identity(4)) for zone in zones])
        found._all_table = webgpuzones.zonelayers.ZoneTable(found.zones)
        return found

    def record(self, node):
        return (None, None, None, None, (node,), None)

    def test_no_zone_says_nothing_about_mirrors(self):
        frame = self.placed(basenodes.Zone(size=(4, 4, 4), settings=[basenodes.ZoneEnvironment(intensity=0.5)]))
        assert not frame.mirrors_zoned()
        assert not webgpuzones.FrameZones().mirrors_zoned()

    def test_a_zone_that_switches_mirrors_off_stops_them_for_a_camera_inside_it(self):
        mirror = basenodes.Shape()
        frame = self.placed(basenodes.Zone(size=(4, 4, 4), settings=[basenodes.ZoneMirrors(enabled=False)]))
        assert frame.mirrors_zoned()
        assert not frame.mirror_allowed(self.record(mirror), (0, 0, 0))
        assert frame.mirror_allowed(self.record(mirror), (40, 0, 0))

    def test_a_mirror_a_zone_names_draws_only_for_a_camera_inside_it(self):
        named, other = basenodes.Shape(), basenodes.Shape()
        frame = self.placed(basenodes.Zone(size=(4, 4, 4), settings=[basenodes.ZoneMirrors(nodes=[named])]))
        assert frame.mirror_allowed(self.record(named), (0, 0, 0))
        assert not frame.mirror_allowed(self.record(named), (40, 0, 0))
        assert frame.mirror_allowed(self.record(other), (40, 0, 0))


@pytest.fixture
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def drawn(children, count=3, **definition):
    """The pass and the last picture of ``count`` frames of ``children``, the context still open to ``read``."""
    from OpenGLContext.passes.renderpass import webgpu_pass

    definition = {'ibl': 'full', 'reflectionViews': 4, **definition}
    with scene_context(children, size=SIZE, api='webgpu', **definition) as context:
        image = None
        for _ in range(count):
            image = drawn_image(context)
        pass_ = webgpu_pass(context)
        atlas = None if pass_._mirrors.atlas is None else pass_.frame_state.device.read_texture(pass_._mirrors.atlas.color)
        return pass_, image.astype(int), atlas, len(pass_._mirrors.lookups)


@pytest.mark.usefixtures('webgpu_is_available')
class TestWhatAMirrorViewDraws:
    """A surface reads the environment probe where its mirror view covers nothing."""

    class Draw:
        def __init__(self, background=False, blended=False, glass=False):
            self.background, self.blended, self.glass = background, blended, glass

    def test_the_background_is_left_to_the_probe_where_the_probe_is_the_sky(self):
        sky, wall, pane = self.Draw(background=True), self.Draw(), self.Draw(glass=True)
        assert webgpumirrors.view_draws([sky, wall, pane, self.Draw(blended=True)], own_probes=False) == [wall]

    def test_the_background_is_drawn_where_a_zone_lights_from_a_probe_of_its_own(self):
        """Indoors the probe is the room's, and a view out of a door shows the sky."""
        sky, wall = self.Draw(background=True), self.Draw()
        assert webgpumirrors.view_draws([sky, wall, self.Draw(glass=True)], own_probes=True) == [sky, wall]

    @pytest.mark.parametrize('setting, own', [({'intensity': 0.2}, False), ({'capture': True}, True),
                                              ({'light': basenodes.ImageBasedLight()}, True)])
    def test_a_zone_that_captures_or_ships_a_probe_has_one_of_its_own(self, setting, own):
        frame = webgpuzones.FrameZones()
        frame.environment = placed_zones([(basenodes.Zone(size=(4, 4, 4), settings=[basenodes.ZoneEnvironment(**setting)]), np.identity(4))])
        assert frame.own_probes is own


class TestOnTheDevice:
    def test_a_scene_with_no_mirror_has_no_atlas_and_no_state_of_a_mirror(self):
        pass_, _image, atlas, found = drawn(scenes.room())
        assert atlas is None and pass_._mirrors.atlas is None and found == 0
        assert pass_.report().mirror_states == 1

    def test_a_mirror_is_given_an_atlas_the_size_the_definition_asks_for(self):
        pass_, _image, atlas, found = drawn(scenes.a_mirror_on_the_wall())
        assert found == 1
        assert pass_._mirrors.atlas.size == (80, 80) and atlas.shape == (80, 80, 4)
        assert pass_.report().mirror_states >= 2

    def test_the_atlas_share_is_the_definition_s(self):
        pass_, *_ = drawn(scenes.a_mirror_on_the_wall(), reflectionAtlas=0.25)
        assert pass_._mirrors.atlas.size[0] < 80

    def test_what_the_mirror_view_drew_is_opaque_in_the_atlas_and_the_rest_is_nothing(self):
        _pass, _image, atlas, _found = drawn(scenes.a_mirror_on_the_wall())
        alpha = atlas[..., 3]
        assert 0.005 < float((alpha == 1.0).mean()) < 0.5
        assert set(np.unique(alpha)) <= {0.0, 1.0}
        assert float(atlas[..., :3][alpha == 0.0].max()) == 0.0

    def test_the_reflection_is_in_the_picture(self):
        _pass, with_mirror, _atlas, _found = drawn(scenes.a_mirror_on_the_wall())
        _pass, without, _atlas, _found = drawn(scenes.a_mirror_on_the_wall(), planarReflections=False)
        assert np.abs(with_mirror - without).max() > 40

    def test_a_mirror_that_is_a_closed_slab_reflects_as_a_sheet_does(self):
        _pass, sheet, _atlas, _found = drawn(scenes.a_mirror_on_the_wall())
        _pass, slab, _atlas, found = drawn(scenes.a_slab_mirror_on_the_wall())
        _pass, without, _atlas, _found = drawn(scenes.a_slab_mirror_on_the_wall(), planarReflections=False)
        assert found == 1
        assert np.abs(slab - without).max() > 40
        assert np.abs(slab - sheet).mean() < 0.25 * np.abs(sheet - without).mean()

    def test_a_material_made_a_mirror_after_its_first_frames_reflects(self):
        from OpenGLContext.scenegraph.reflector import PlanarReflector

        _pass, mirrored, _atlas, _found = drawn(scenes.a_mirror_on_the_wall())
        children = scenes.a_mirror_on_the_wall()
        material = children[-1].children[0].appearance.material
        material.reflector = None
        with scene_context(children, size=SIZE, api='webgpu', ibl='full', reflectionViews=4) as context:
            for _ in range(2):
                drawn_image(context)
            material.reflector = PlanarReflector(interval=1)
            for _ in range(3):
                image = drawn_image(context).astype(int)
        assert np.abs(image - mirrored).max() <= 8

    def test_with_image_based_light_off_the_reflection_is_in_the_picture(self):
        _pass, with_mirror, _atlas, _found = drawn(scenes.a_mirror_on_the_wall(), ibl='off')
        _pass, without, _atlas, _found = drawn(scenes.a_mirror_on_the_wall(), ibl='off', planarReflections=False)
        assert np.abs(with_mirror - without).max() > 40

    def test_with_planar_reflections_off_no_view_is_drawn(self):
        pass_, _image, atlas, found = drawn(scenes.a_mirror_on_the_wall(), planarReflections=False)
        assert atlas is None and found == 0

    def test_a_mirror_a_zone_switches_off_has_no_reflection(self):
        _pass, _image, _atlas, found = drawn(scenes.a_mirror_a_zone_switches_off())
        assert found == 0

    def test_a_mirror_a_zone_names_has_one_for_a_camera_in_the_zone(self):
        _pass, _image, _atlas, found = drawn(scenes.a_mirror_a_zone_names())
        assert found == 1

    def test_two_mirrors_in_one_plane_share_one_view(self):
        pass_, *_ = drawn(scenes.two_mirrors_in_one_plane())
        assert len({lookup_.bounds for lookup_ in pass_._mirrors.lookups.values()}) == 1

    def test_each_mirror_in_the_view_of_another_has_a_view_for_the_bounce(self):
        _pass, _image, _atlas, found = drawn(scenes.two_mirrors_in_a_corner())
        assert found == 4

    def test_the_budget_of_views_a_frame_is_the_definition_s(self):
        _pass, _image, _atlas, found = drawn(scenes.two_mirrors_in_a_corner(), count=1, reflectionViews=1)
        assert found <= 2, 'one view a frame draws one mirror, and the planner says the rest are unfinished'

    def test_a_bounce_limit_of_one_draws_no_view_inside_a_view(self):
        _pass, _image, _atlas, found = drawn(scenes.two_mirrors_in_a_corner(), reflectionBounces=1)
        assert found == 2

    def test_a_rough_mirror_has_blurred_levels_and_a_smooth_one_has_none(self):
        rough, *_ = drawn(scenes.a_rough_mirror())
        smooth, *_ = drawn(scenes.a_mirror_on_the_wall())
        assert rough._mirrors.atlas.levels > 0 and smooth._mirrors.atlas.levels == 0

    def test_a_mirror_view_reads_the_shadow_maps_the_frame_drew(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.a_mirror_showing_shadows(), size=SIZE, api='webgpu', ibl='full', reflectionViews=4) as context:
            for _ in range(3):
                drawn_image(context)
            planned = webgpu_pass(context).prepare(context)
        views = [plan for plan in planned.generated_plans if plan.tile is not None]
        assert views and planned.shadows is not None
        assert all(view.reads_shadows and any(view.shadow_block) for view in views)

    def test_a_mirror_view_of_a_scene_with_no_shadows_reads_none(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.a_mirror_on_the_wall(), size=SIZE, api='webgpu', ibl='full', reflectionViews=4, shadows=False) as context:
            for _ in range(3):
                drawn_image(context)
            planned = webgpu_pass(context).prepare(context)
        views = [plan for plan in planned.generated_plans if plan.tile is not None]
        assert views and not any(view.reads_shadows for view in views)

    def test_a_mirror_in_a_capture_reflects_the_probe_and_one_in_the_frame_reads_its_view(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        children = [*zone_scenes.a_zone_that_captures_its_probe(), scenes.mirror((-2.5, 0.3, -1.9), size=(3.0, 2.0))]
        with scene_context(children, size=SIZE, api='webgpu', ibl='full', reflectionViews=4) as context:
            pass_ = webgpu_pass(context)
            made = []
            prepare = pass_.prepare
            pass_.prepare = lambda *args: made.append(prepare(*args)) or made[-1]
            for _ in range(4):
                drawn_image(context)
        captures = [plan for planned in made for plan in planned.generated_plans if plan.tile is None]
        assert captures and any(plan.draws for plan in captures)
        assert not any(draw.mirror for plan in captures for draw in plan.draws)
        assert any(draw.mirror for planned in made for draw in planned.draws)


@pytest.mark.usefixtures('webgpu_is_available')
class TestAMirrorWithAProbe:
    """A WebGPU frame does not read a mirror's probe: the mirror is drawn a view of the scene, and the pass says so once."""

    @pytest.fixture(autouse=True)
    def _probes(self):
        from OpenGLContext.passes import mirrorprobe

        mirrorprobe.PROBES.clear()
        yield
        mirrorprobe.PROBES.clear()

    def probed(self):
        from OpenGLContext.passes import mirrorprobe
        from OpenGLContext.scenegraph.reflector import PlanarReflector

        key = mirrorprobe.register(np.zeros((6, 4, 4, 3), np.float32))
        return [*scenes.room(), scenes.mirror((0, 0.3, -1.0), reflector=PlanarReflector(interval=1, probe=key))]

    def test_it_is_drawn_a_view_of_the_scene(self):
        pass_, _image, atlas, found = drawn(self.probed())
        assert found == 1 and atlas is not None

    def test_the_pass_says_once_that_the_probe_is_not_read(self, caplog):
        with caplog.at_level('WARNING', logger='OpenGLContext.passes.webgpupass'):
            drawn(self.probed(), count=4)
        said = [record for record in caplog.records if 'probe' in record.getMessage()]
        assert len(said) == 1


@pytest.mark.usefixtures('webgpu_is_available')
class TestTheMillisecondBudget:
    """``reflectionMilliseconds`` moves the time scale of the planner by what the mirror views cost on the GPU."""

    def run(self, **definition):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.a_mirror_on_the_wall(), size=SIZE, api='webgpu', ibl='full', reflectionViews=4, **definition) as context:
            for _ in range(12):
                drawn_image(context)
            pass_ = webgpu_pass(context)
            if pass_.frame_state.device.create_timer() is None:
                pytest.skip('this adapter has no timestamp queries')
            if pass_._mirrors.timer is not None:
                pass_._mirrors.timer.wait()
                drawn_image(context)
            return pass_

    def test_no_target_measures_nothing_and_leaves_the_scale_alone(self):
        pass_ = self.run()
        assert pass_._mirrors.timer is None
        assert pass_._mirrors.planner.schedule.time_scale == 1.0

    def test_a_target_the_views_cannot_meet_lowers_the_scale(self):
        pass_ = self.run(reflectionMilliseconds=0.0001)
        assert pass_._mirrors.timer.reading >= 1
        assert pass_._mirrors.planner.schedule.time_scale < 1.0
        assert pass_.stats.mirrorMilliseconds is not None

    def test_a_target_the_views_meet_leaves_it_at_one(self):
        pass_ = self.run(reflectionMilliseconds=10000.0)
        assert pass_._mirrors.timer.reading >= 1
        assert pass_._mirrors.planner.schedule.time_scale == 1.0


def test_the_mirrors_of_an_upscaled_frame_are_drawn_at_the_size_it_is_rendered_at():
    from OpenGLContext.passes.reflectionatlas import atlas_size

    with scene_context(scenes.a_mirror_on_the_wall(), size=(256, 256), api='webgpu', quality={'temporalAA': 'taau', 'renderScale': 0.5}) as context:
        for _ in range(3):
            drawn_image(context)
        atlas = context._webgpuPass._mirrors.atlas
        assert atlas is not None and atlas.size == atlas_size(128, 128, 0.5)
