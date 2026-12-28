"""oglc-terrain viewer: CLI parsing, world resolution, and the non-GL helpers
(surface sampling, spawn search, scatter slicing, view-projection, input handlers,
the avatar's input and camera, and the ground, trunks and rocks it walks among). OnInit
drives a live window + streaming and is covered by the terrain render/subprocess tests,
not here."""
import os
import subprocess
import sys
import time
import types

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.bin import terrain_view as T
from OpenGLContext.loaders.tiles3d import procedural as P
from OpenGLContext.loaders.tiles3d.scatter import Scatter
from OpenGLContext.scenegraph.group import Group
from OpenGLContext.scenegraph.vegetation import treeart
from tests._treefixture import write_species


def _inst():
    return T.TerrainContext.__new__(T.TerrainContext)


class TestParser:
    def test_defaults(self):
        a = T.build_parser().parse_args([])
        assert a.source is None and a.dem is None
        assert a.extent == 2048.0 and a.levels == 3 and a.tile_res == 33
        assert a.height_scale == 400.0 and a.base == -40.0
        assert a.sse == 16.0 and a.memory == 256 and a.density == 1.0
        assert a.no_vegetation is False and a.fly is False and a.size is None

    def test_representative_flags(self):
        a = T.build_parser().parse_args(
            ['world.json', '--extent', '512', '--levels', '2', '--fly',
             '--no-vegetation', '--density', '0.5', '--size', '640x480'])
        assert a.source == 'world.json' and a.extent == 512.0 and a.levels == 2
        assert a.fly is True and a.no_vegetation is True and a.density == 0.5
        assert a.size == '640x480'


@pytest.mark.usefixtures('api_unnamed')
class TestMain:
    @pytest.fixture(autouse=True)
    def offered(self, monkeypatch):
        """Stand in for the content store: no test of the command line fetches."""
        asked = []
        monkeypatch.setattr(T.treeart, 'offer_conifers',
                            lambda consent=None: asked.append(True) or ['trees'])
        return asked

    def test_the_trees_are_offered_before_the_window(self, monkeypatch, offered):
        monkeypatch.setattr(T.TerrainContext, 'ContextMainLoop', classmethod(lambda _cls: None))
        T.main([])
        assert offered == [True] and T.TerrainContext.tree_species == ['trees']

    @pytest.mark.parametrize('argv', [['--no-vegetation'], ['world.json']])
    def test_no_trees_are_offered_for_a_world_without_them(self, monkeypatch, offered, argv):
        monkeypatch.setattr(T.TerrainContext, 'ContextMainLoop', classmethod(lambda _cls: None))
        T.main(argv)
        assert offered == []

    def test_tileset_and_dem_are_mutually_exclusive(self):
        with pytest.raises(SystemExit):
            T.main(['world.json', '--dem', 'height.png'])

    def test_runs_loop_and_publishes_config(self, monkeypatch):
        ran = {}
        monkeypatch.setattr(T.TerrainContext, 'ContextMainLoop',
                            classmethod(lambda _cls: ran.setdefault('size', 'default')))
        T.main([])
        assert ran.get('size') == 'default'
        assert T.TerrainContext.config.source is None

    def test_the_renderer_is_settled_when_the_viewer_starts(self, monkeypatch):
        for name in ('OPENGLCONTEXT_RENDERER', 'OPENGLCONTEXT_IBL',
                     'OPENGLCONTEXT_SHADOWS', 'OPENGLCONTEXT_SHADOW_CASCADES'):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv('OPENGLCONTEXT_IBL', 'full')
        monkeypatch.setattr(T.TerrainContext, 'ContextMainLoop',
                            classmethod(lambda _cls: None))
        T.main([])
        assert os.environ['OPENGLCONTEXT_RENDERER'] == 'pbr'
        assert os.environ['OPENGLCONTEXT_SHADOWS'] == '1'
        assert os.environ['OPENGLCONTEXT_SHADOW_CASCADES'] == '3'
        assert os.environ['OPENGLCONTEXT_IBL'] == 'full', 'a choice made is kept'

    def test_importing_the_viewer_configures_nothing(self):
        """A test or an application importing it for a helper gets no renderer."""
        program = (
            'import os, sys\n'
            'before = {k: v for k, v in os.environ.items() if k.startswith("OPENGLCONTEXT_")}\n'
            'import OpenGLContext.bin.terrain_view\n'
            'after = {k: v for k, v in os.environ.items() if k.startswith("OPENGLCONTEXT_")}\n'
            'sys.stdout.write(repr(sorted(set(after.items()) ^ set(before.items()))))\n'
        )
        environ = {k: v for k, v in os.environ.items()
                   if not k.startswith('OPENGLCONTEXT_')}
        done = subprocess.run([sys.executable, '-c', program], env=environ,
                              capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stderr
        assert done.stdout == '[]'

    def test_the_context_class_is_built_once_and_nothing_else_is_made_up(self):
        assert T.TerrainContext is T.terrain_context()
        assert issubclass(T.TerrainContext, T.TerrainViewer)
        assert not hasattr(T, 'NoSuchContext')

    def test_size_flag_is_parsed_into_the_loop(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(T.TerrainContext, 'ContextMainLoop',
                            classmethod(lambda _cls, size=None: seen.setdefault('size', size)))
        T.main(['--size', '800x600'])
        assert seen['size'] == (800, 600)


class TestResolveWorld:
    def test_existing_tileset_json_is_used_as_is_without_a_height_field(self):
        cfg = T.build_parser().parse_args(['world.json'])
        path, height_fn = T._resolve_world(cfg)
        assert path == 'world.json' and height_fn is None

    def test_procedural_world_bakes_a_tileset_and_returns_a_height_fn(self):
        cfg = T.build_parser().parse_args(['--extent', '256', '--levels', '1',
                                           '--tile-res', '9'])
        path, height_fn = T._resolve_world(cfg)
        assert os.path.exists(path) and path.endswith('.json')
        assert height_fn is P.terrain_height

    def test_dem_world_bakes_from_a_heightmap_image(self, tmp_path):
        dem = tmp_path / 'height.png'
        Image.fromarray((np.random.default_rng(0).random((16, 16)) * 255)
                        .astype('uint8'), 'L').save(dem)
        cfg = T.build_parser().parse_args(['--dem', str(dem), '--extent', '256',
                                           '--levels', '1', '--tile-res', '9'])
        path, height_fn = T._resolve_world(cfg)
        assert os.path.exists(path)
        # a DEM world drives collision from its own height function, not the noise one
        assert height_fn is not None and height_fn is not P.terrain_height


class TestSurfaceAndSpawn:
    def test_surface_never_returns_below_the_water_level(self):
        # a point the procedural height field pushes below water clamps to WATER_LEVEL
        vals = [T._surface(P.terrain_height, x, z)
                for x in (-50, 0, 50) for z in (-50, 0, 50)]
        assert all(v >= P.WATER_LEVEL for v in vals)

    def test_walkable_spawn_lands_on_a_gentle_dry_slope(self):
        x, y, z = T._walkable_spawn(P.terrain_height)
        assert y == pytest.approx(T._surface(P.terrain_height, x, z))
        assert y >= P.WATER_LEVEL


class TestWaterAndScatter:
    def test_water_surface_scales_with_extent(self):
        shape = T._water(200.0)
        assert shape.geometry.size[0] == pytest.approx(200.0 * 1.2)
        assert shape.appearance.material.transparency == pytest.approx(0.35)

    def test_slice_scatter_takes_every_nth_placement(self):
        pos = np.arange(30, dtype='d').reshape(10, 3)
        s = Scatter(pos, np.zeros(10), np.ones(10))
        part = T._slice_scatter(s, 1, 3)             # rows 1,4,7
        assert len(part) == 3
        assert np.allclose(part.positions[:, 0], [3.0, 12.0, 21.0])


class TestViewProjection:
    def test_falls_back_to_a_default_heading_without_an_avatar(self):
        inst = _inst()
        inst.avatar = None
        m = inst._view_projection((0.0, 100.0, 0.0))
        assert np.asarray(m).shape == (4, 4)

    def test_uses_the_avatar_heading_when_present(self):
        inst = _inst()
        inst.avatar = types.SimpleNamespace(yaw=1.2, pitch=-0.2)
        m = inst._view_projection((0.0, 50.0, 0.0))
        assert np.asarray(m).shape == (4, 4)
        assert np.isfinite(np.asarray(m)).all()


class TestInputHandlers:
    def test_key_down_records_time_and_key_up_clears_it(self):
        inst = _inst()
        inst._keys = {}
        inst._on_key(types.SimpleNamespace(name='w'))
        assert 'w' in inst._keys
        inst._on_key_up(types.SimpleNamespace(name='w'))
        assert 'w' not in inst._keys

    def test_shift_toggles_sprint(self):
        inst = _inst()
        inst._shift_on(None)
        assert inst._sprint is True
        inst._shift_off(None)
        assert inst._sprint is False

    def test_jump_delegates_to_the_avatar(self):
        inst = _inst()
        jumped = {}
        inst.avatar = types.SimpleNamespace(jump=lambda: jumped.setdefault('j', True))
        inst._on_jump(None)
        assert jumped['j'] is True

    def test_toggle_fly_flips_state_and_updates_the_avatar(self):
        inst = _inst()
        inst._flying = False
        seen = {}
        inst.avatar = types.SimpleNamespace(set_fly=lambda v: seen.setdefault('fly', v))
        inst._toggle_fly(None)
        assert inst._flying is True and seen['fly'] is True

    def test_speed_multiplier_ramps_and_clamps(self):
        inst = _inst()
        inst._mult = 1.0
        for _ in range(10):
            inst._faster(None)
        assert inst._mult == pytest.approx(8.0)        # clamped high
        for _ in range(20):
            inst._slower(None)
        assert inst._mult == pytest.approx(0.25)       # clamped low

    def test_the_multiplier_scales_the_speed_of_each_tier(self):
        inst = _inst()
        inst._speeds = dict(walk=16.0, sprint=90.0, fly=90.0)
        inst._mult = 2.0
        assert inst._moveSpeed('walk') == pytest.approx(32.0)
        assert inst._moveSpeed('fly') == pytest.approx(180.0)

    def test_the_multiplier_does_not_compound_frame_on_frame(self):
        """Scaled from what the avatar was built with, not from what it is
        moving at: the body holds whatever was last asked for, so scaling that
        would double the speed every frame the key stayed as it was."""
        inst = _inst()
        inst._speeds = dict(walk=16.0, sprint=90.0, fly=90.0)
        inst._mult = 2.0
        first = inst._moveSpeed('walk')
        for _ in range(10):
            inst._moveSpeed('walk')
        assert inst._moveSpeed('walk') == pytest.approx(first)


class TestSceneMutation:
    def test_swap_child_replaces_the_existing_node(self):
        inst = _inst()
        old, new = object(), object()
        inst.sg = types.SimpleNamespace(children=[old, 'keep'])
        inst._swap_child(old, new)
        assert new in inst.sg.children and old not in inst.sg.children
        assert 'keep' in inst.sg.children

    def test_swap_child_appends_when_there_is_no_old_node(self):
        inst = _inst()
        inst.sg = types.SimpleNamespace(children=['keep'])
        new = object()
        inst._swap_child(None, new)
        assert inst.sg.children == ['keep', new]

    def test_maybe_refresh_is_a_noop_when_vegetation_is_disabled(self):
        inst = _inst()
        inst._veg = True
        called = {}
        for name in ('_refresh_grass', '_refresh_detail', '_refresh_trees',
                     '_refresh_ground'):
            setattr(inst, name, lambda *_args, n=name: called.setdefault(n, True))
        # No layer centres are set: reading one would raise AttributeError.
        inst._maybe_refresh_vegetation((1000.0, 0.0, 1000.0))
        assert called == {}

    def test_maybe_refresh_leaves_layers_alone_when_the_camera_barely_moved(self):
        inst = _inst()
        inst._veg = False
        here = np.array([1.0, 1.0])
        inst._grass_center = here
        inst._detail_center = here
        inst._trees_center = here
        inst._ground_center = here
        called = {}
        for name in ('_refresh_grass', '_refresh_detail', '_refresh_trees',
                     '_refresh_ground'):
            setattr(inst, name, lambda *_args, n=name: called.setdefault(n, True))
        inst._maybe_refresh_vegetation((1.0, 5.0, 1.0))     # within every threshold
        assert called == {}

    def test_maybe_refresh_restreams_every_layer_after_a_long_walk(self):
        inst = _inst()
        inst._veg = False
        far = np.array([1000.0, 1000.0])            # last refresh was far away
        inst._grass_center = far
        inst._detail_center = far
        inst._trees_center = far
        inst._ground_center = far
        called = {}
        for name in ('_refresh_grass', '_refresh_detail', '_refresh_trees',
                     '_refresh_ground'):
            setattr(inst, name, lambda *_args, n=name: called.setdefault(n, True))
        inst._maybe_refresh_vegetation((0.0, 5.0, 0.0))     # exceeds every threshold
        assert called == {'_refresh_grass': True, '_refresh_detail': True,
                          '_refresh_trees': True, '_refresh_ground': True}


def _group():
    return Group()


class TestVegetationRefresh:
    """The camera-following layers restream real Scatter placements into scene
    Groups; drive them with lightweight prototype nodes over the procedural height
    field (no GL upload happens at build time)."""

    def _base(self):
        inst = _inst()
        inst.config = types.SimpleNamespace(density=1.0)
        inst.height_fn = P.terrain_height
        inst.sg = types.SimpleNamespace(children=[])
        inst._spawn_xz = np.array([0.0, 0.0])
        return inst

    def test_refresh_grass_swaps_in_a_new_node_and_records_the_centre(self):
        inst = self._base()
        inst._grass_near = _group()
        inst._grass_far = _group()
        inst._grass_node = None
        inst._refresh_grass((10.0, 0.0, -10.0))
        assert inst._grass_node in inst.sg.children
        assert np.allclose(inst._grass_center, [10.0, -10.0])

    def test_refresh_trees_records_collider_positions(self, tmp_path):
        inst = self._base()
        inst.tree_species = treeart.conifer_species(write_species(str(tmp_path)))
        inst.avatar = None
        inst._tree_keep = lambda p: np.ones(len(p), dtype=bool)
        inst._refresh_trees((0.0, 0.0, 0.0))
        forest = inst._forest
        assert forest in inst.sg.children and forest.tree_count > 0
        inst._refresh_trees((300.0, 0.0, 0.0))
        assert inst._forest is forest and len(inst.sg.children) == 1
        assert inst._tree_pos.shape[1] == 2         # (x,z) collider footprints

    def test_refresh_detail_without_rock_prototypes_still_places_flora(self):
        inst = self._base()
        inst._rock_protos = []                      # offline -> no CC0 rock material
        inst._flower_proto = _group()
        inst._branch_proto = _group()
        inst._detail_node = None
        inst._refresh_detail((0.0, 0.0, 0.0))
        assert inst._detail_node in inst.sg.children


class TestStream:
    def test_stream_is_skipped_without_a_streamed_tileset(self):
        inst = _inst()
        inst.terrain = None
        asked = []
        inst.getViewPort = lambda: asked.append(True) or (800, 600)
        assert inst._stream((0.0, 0.0, 0.0)) is None
        assert asked == []                          # no viewport, no projection

    def test_stream_forwards_the_viewport_height_and_view_projection(self):
        inst = _inst()
        inst.avatar = types.SimpleNamespace(yaw=0.6, pitch=-0.1)
        inst.getViewPort = lambda: (800, 600)
        seen = {}
        inst.terrain = types.SimpleNamespace(
            update_for_camera=lambda _eye, h, view_projection=None: seen.update(
                height=h, vp=view_projection))
        inst._stream((0.0, 100.0, 0.0))
        assert seen['height'] == 600
        assert np.asarray(seen['vp']).shape == (4, 4)


class TestTheAvatarsFrame:
    """The input before the world is stepped, and the camera after it."""

    def _viewer(self, flying=False, avatar=None):
        inst = _inst()
        inst._keys = {}
        inst._flying = flying
        inst._sprint = False
        inst._mult = 1.0
        inst._speeds = dict(walk=16.0, sprint=90.0, fly=90.0)
        inst._turning = False
        inst.avatar = avatar
        return inst

    class Avatar:
        """What the viewer asks of the platform it drives."""

        def __init__(self):
            self.calls = []
            self.applied = []

        def set_move(self, forward, strafe, mode='walk', speed=None):
            self.calls.append(('move', forward, strafe, mode, speed))

        def set_fly_move(self, forward, strafe, up, speed=None):
            self.calls.append(('fly', forward, strafe, up, speed))

        def turn(self, amount):
            self.calls.append(('turn', amount))

        def apply(self, context):
            self.applied.append(context)

        def camera_position(self):
            return (1.0, 2.0, 3.0)

    def test_a_held_key_walks_the_avatar_at_the_speed_of_the_tier(self):
        avatar = self.Avatar()
        inst = self._viewer(avatar=avatar)
        inst._keys = {'w': 100.0, 'd': 100.0}
        inst._steer(100.1, 0.016)
        assert avatar.calls == [('move', 1.0, 1.0, 'walk', 16.0)]

    def test_sprint_walks_at_the_sprint_speed_and_a_stale_key_is_let_go(self):
        avatar = self.Avatar()
        inst = self._viewer(avatar=avatar)
        inst._sprint = True
        inst._keys = {'w': 100.0, 's': 90.0}
        inst._steer(100.1, 0.016)
        assert avatar.calls == [('move', 1.0, 0.0, 'sprint', 90.0)]

    def test_the_turn_keys_turn_the_avatar_and_ask_for_frames(self):
        avatar = self.Avatar()
        inst = self._viewer(avatar=avatar)
        inst._keys = {'q': 100.0}
        inst._steer(100.1, 0.1)
        assert avatar.calls[0] == ('turn', pytest.approx(-0.18))
        assert inst._turning is True
        inst._keys = {}
        inst._steer(100.2, 0.1)
        assert inst._turning is False

    def test_a_flier_is_moved_in_three_dimensions(self):
        avatar = self.Avatar()
        inst = self._viewer(flying=True, avatar=avatar)
        inst._keys = {'w': 100.0, 'r': 100.0}
        inst._steer(100.1, 0.016)
        assert avatar.calls == [('fly', 1.0, 0.0, 1.0, 90.0)]

    def test_the_input_waits_for_the_avatar(self):
        inst = self._viewer()
        inst._last = 0.0
        inst._drive_avatar()
        inst._follow_avatar()
        assert inst.avatar is None

    def test_the_input_step_is_the_time_since_the_last_but_never_more_than_a_twentieth(self):
        avatar = self.Avatar()
        inst = self._viewer(avatar=avatar)
        inst._keys = {'q': time.time()}
        inst._last = time.time() - 5.0
        inst._drive_avatar()
        assert avatar.calls[0] == ('turn', pytest.approx(-1.8 * 0.05))

    def test_the_camera_follows_the_avatar_and_streams_to_its_eye(self):
        avatar = self.Avatar()
        inst = self._viewer(avatar=avatar)
        inst.height_fn = None
        inst.terrain = None
        inst._veg = True
        redraws = []
        inst.triggerRedraw = lambda force=0: redraws.append(force)
        inst._follow_avatar()
        assert avatar.applied == [inst]
        assert redraws == []
        inst._turning = True
        inst._follow_avatar()
        assert redraws == [1]


class TestWhatTheAvatarStandsOn:
    def surface(self):
        return T.Surface(P.terrain_height)

    def test_the_surface_is_the_height_function_floored_at_the_water(self):
        surface = self.surface()
        x, z = np.meshgrid(np.linspace(-300, 300, 7), np.linspace(-300, 300, 5))
        heights = surface.sample(x, z)
        assert heights.shape == x.shape
        assert heights.min() >= P.WATER_LEVEL
        assert heights[2, 3] == pytest.approx(T._surface(P.terrain_height, x[2, 3], z[2, 3]))

    def test_the_surface_answers_no_points_with_no_heights(self):
        assert self.surface().sample(np.zeros(0), np.zeros(0)).shape == (0,)

    def test_trunks_near_a_point_stand_on_the_surface(self):
        surface = self.surface()
        trees = np.array([[10.0, 12.0], [14.0, -30.0], [500.0, 500.0]])
        positions, radii = T.trunks_near(trees, surface, 8.0, 8.0, 20.0)
        assert positions.shape == (1, 3)
        assert positions[0, 0] == 10.0 and positions[0, 2] == 12.0
        assert positions[0, 1] == pytest.approx(surface.sample(10.0, 12.0))
        assert radii.tolist() == [T.TRUNK_RADIUS]

    def test_rocks_near_a_point_are_domes_a_walker_can_climb(self):
        surface = self.surface()
        rocks = np.array([[10.0, 12.0], [500.0, 500.0]])
        positions, radii, rims, tops = T.rocks_near(rocks, np.array([1.0, 2.0]), surface,
                                                    8.0, 8.0, 20.0)
        assert positions.shape == (1, 3) and radii.tolist() == [1.0]
        assert 0.0 < rims[0] < tops[0] < radii[0]


class TestMakeAvatar:
    """The avatar is a character in a physics world, on the ground the viewer draws."""

    def physics(self):
        from OpenGLContext.physics.service import Physics
        from OpenGLContext.physics.settings import PhysicsDefinition

        return Physics(PhysicsDefinition(mode='inline', maxCatchUp=2.0))

    def capabilities(self):
        from OpenGLContext.physics.types import CharacterCapabilities

        return CharacterCapabilities(eyeHeight=1.7, stepHeight=0.7, maxSlope=75.0)

    def hill(self):
        return T.Surface(lambda x, z: 5.0 + 0.0 * x)

    def settle(self, physics, seconds=3.0):
        for _ in range(int(seconds * 60)):
            physics.frame(1 / 60)

    def test_the_avatar_drops_onto_the_ground_and_stands_on_it(self):
        physics = self.physics()
        avatar, landscape = T.make_avatar(physics, self.hill(), 400.0, self.capabilities(),
                                          (0.0, 5.0, 0.0), 0.6)
        self.settle(physics)
        assert avatar.feet_position()[1] == pytest.approx(5.0, abs=0.01)
        assert avatar.managed.grounded
        assert avatar.yaw == 0.6
        assert landscape is not None
        physics.close()

    def test_the_ground_about_the_avatar_is_read_ahead_of_it(self):
        physics = self.physics()
        _, landscape = T.make_avatar(physics, self.hill(), 400.0, self.capabilities(),
                                     (0.0, 5.0, 0.0), 0.6)
        self.settle(physics, 0.2)
        assert landscape.surface.wait(30.0)
        assert landscape.surface.tile_count >= 9
        physics.close()

    def test_the_scenes_shapes_are_not_made_into_bodies(self):
        physics = self.physics()
        T.make_avatar(physics, self.hill(), 400.0, self.capabilities(), (0.0, 5.0, 0.0), 0.6)
        assert physics.definition.colliders == 'explicit'
        physics.close()

    def test_a_trunk_stops_the_avatar(self):
        physics = self.physics()
        surface = self.hill()
        trees = np.array([[0.0, -6.0]])
        avatar, _ = T.make_avatar(
            physics, surface, 400.0, self.capabilities(), (0.0, 5.0, 0.0), 0.0,
            trunks=lambda x, z, reach: T.trunks_near(trees, surface, x, z, reach))
        self.settle(physics, 1.0)
        for _ in range(60 * 2):
            avatar.set_move(1.0, 0.0, speed=4.0)
            physics.frame(1 / 60)
        x, _, z = avatar.feet_position()
        assert np.hypot(x, z + 6.0) == pytest.approx(T.TRUNK_RADIUS + 0.3, abs=0.05)

    def test_a_rock_that_can_be_stepped_onto_is_climbed(self):
        physics = self.physics()
        surface = self.hill()
        rocks = np.array([[0.0, -6.0]])
        avatar, _ = T.make_avatar(
            physics, surface, 400.0, self.capabilities(), (0.0, 5.0, 0.0), 0.0,
            rocks=lambda x, z, reach: T.rocks_near(rocks, np.array([0.8]), surface, x, z, reach))
        self.settle(physics, 1.0)
        highest = 0.0
        for _ in range(60 * 5):
            avatar.set_move(1.0, 0.0, speed=4.0)
            physics.frame(1 / 60)
            highest = max(highest, avatar.feet_position()[1] - 5.0)
        assert highest > 0.5
        assert avatar.feet_position()[2] < -8.0

    def test_a_world_whose_physics_is_switched_off_is_switched_on(self):
        from OpenGLContext.physics.service import Physics
        from OpenGLContext.physics.settings import PhysicsDefinition

        physics = Physics(PhysicsDefinition(mode='inline', maxCatchUp=2.0, enabled=False))
        avatar, _ = T.make_avatar(physics, self.hill(), 400.0, self.capabilities(),
                                  (0.0, 5.0, 0.0), 0.6)
        self.settle(physics)
        assert physics.definition.enabled
        assert avatar.feet_position()[1] == pytest.approx(5.0, abs=0.01)
        physics.close()

    def test_a_tileset_with_no_ground_makes_the_avatar_alone(self):
        physics = self.physics()
        avatar, landscape = T.make_avatar(physics, None, 400.0, self.capabilities(),
                                          (0.0, 200.0, 0.0), 0.6)
        assert landscape is None
        assert physics.definition.colliders == 'scene'
        assert physics.characters == (avatar.managed,)
        physics.close()


class TestFlierFloor:
    def test_the_floor_is_skipped_for_a_raw_tileset(self):
        inst = _inst()
        inst.height_fn = None
        inst._flying = True
        ch = types.SimpleNamespace(position=np.array([0.0, -50.0, 0.0], 'd'),
                                   height=2.0, vy=-3.0, grounded=False)
        inst.avatar = types.SimpleNamespace(character=ch)
        inst._floor_flier()
        assert ch.position.tolist() == [0.0, -50.0, 0.0]     # left below any surface
        assert ch.vy == -3.0 and ch.grounded is False

    def test_a_flier_is_lifted_onto_the_surface(self):
        inst = _inst()
        inst.height_fn = P.terrain_height
        inst._flying = True
        surf = T._surface(P.terrain_height, 0.0, 0.0)
        ch = types.SimpleNamespace(position=np.array([0.0, surf - 5.0, 0.0], 'd'),
                                   height=2.0, vy=-3.0, grounded=False)
        inst.avatar = types.SimpleNamespace(character=ch)
        inst._floor_flier()
        assert ch.position[1] == pytest.approx(surf + 1.0)   # base sits on the surface
        assert ch.vy == 0.0

    def test_a_walker_is_left_to_the_ground_body(self):
        inst = _inst()
        inst.height_fn = P.terrain_height
        inst._flying = False
        ch = types.SimpleNamespace(position=np.array([0.0, -50.0, 0.0], 'd'),
                                   height=2.0, vy=-3.0, grounded=False)
        inst.avatar = types.SimpleNamespace(character=ch)
        inst._floor_flier()
        assert ch.position.tolist() == [0.0, -50.0, 0.0]


if __name__ == '__main__':
    import sys
    sys.exit(pytest.main([__file__, '-v']))
