"""Static pooled shapes held as columns, a view's draws of them made over the whole column at once (``passes/webgpustore.py``)."""
import gc

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.devicestored import DeviceStored  # noqa: E402 after the skip
from OpenGLContext.passes import devicedraw  # noqa: E402 after the skip
from OpenGLContext import renderoptions  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip
from tests.unit.test_webgpu_mesh_pool import triangle  # noqa: E402 after the skip
from tests.unit.requirednative import native_core, use_core

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def colour(n):
    return basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.1 * n, 0.6, 1.0 - 0.1 * n), roughness=0.9, metallic=0.0))


def field():
    """Nine static triangles in two materials, each under a transform of its own, one of them mirrored."""
    shared = [colour(2), colour(8)]
    found = []
    for n in range(9):
        shape = basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=shared[n % 2])
        place = basenodes.Transform(translation=(-3.0 + 2.0 * (n % 3), -3.0 + 2.0 * (n // 3), 0.0), children=[shape])
        if n == 4:
            place.scale = (-1.0, 1.0, 1.0)
            shape.geometry.solid = False
        found.append(place)
    return [scenes.sun(), *found]


def drawn(context, frames=2):
    for _ in range(frames):
        picture = drawn_image(context)
    assert not context.windowsystem.device.messages
    return picture.astype(int)


def stored(context):
    planned = webgpu_pass(context).prepare(context)
    return len(planned.stored)


def compare(monkeypatch, change=None, **definition):
    """The picture with the store and without it, after ``change`` of the scene's children where one is given."""
    pictures = []
    for held in (True, False):
        if not held:
            monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
        children = field()
        with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
            drawn(context)
            if change is not None:
                change(context, children)
            pictures.append(drawn(context))
            if held:
                assert stored(context) == 9
    return pictures


def test_the_store_draws_what_the_shapes_draw_one_at_a_time(monkeypatch):
    with_store, without = compare(monkeypatch)
    assert np.abs(with_store - without).max() <= 1
    assert with_store.max() > 60


def test_a_shape_moved_is_drawn_where_it_went(monkeypatch):
    def move(context, children):
        children[1].translation = (-1.0, 2.5, 0.0)

    with_store, without = compare(monkeypatch, move)
    assert np.abs(with_store - without).max() <= 1


def test_a_material_changed_is_drawn_changed(monkeypatch):
    def recolour(context, children):
        children[1].children[0].appearance.material.baseColor = (1.0, 0.0, 0.0)

    with_store, without = compare(monkeypatch, recolour)
    assert np.abs(with_store - without).max() <= 1


def test_the_store_draws_the_shadows_of_what_it_holds(monkeypatch):
    with_store, without = compare(monkeypatch, shadows=True)
    assert np.abs(with_store - without).max() <= 1


def test_a_shape_removed_gives_its_place_back():
    children = field()
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn(context)
        store = webgpu_pass(context)._store
        assert len(store) == 9
        context.getSceneGraph().children = children[:5]
        del children[5:]
        drawn(context, 3)
        gc.collect()
        assert len(store) == 4 and stored(context) == 4


def test_traced_shadows_and_reflections_of_stored_shapes_match(monkeypatch):
    with_store, without = compare(monkeypatch, reflections={'method': 'rays'}, occlusion={'method': 'rays'}, shadowing={'method': 'rays'})
    assert np.abs(with_store - without).mean() < 1.0


def test_the_native_recorder_draws_what_the_python_recorder_draws(monkeypatch):
    from OpenGLContext.backends.vulkan import device as vulkan_device
    pictures = []
    for native in (native_core(), None):
        use_core(monkeypatch, native)
        with scene_context(field(), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True) as context:
            drawn(context)
            pictures.append(drawn(context))
    assert pictures[0].max() > 60
    assert np.array_equal(*pictures)


TEXTURES = (0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00, 0x00FFFF, 0xFF00FF)


def textured_field():
    """Six static triangles, each with a texture of its own and one material otherwise."""
    found = []
    for n, colour in enumerate(TEXTURES):
        appearance = basenodes.Appearance(
            material=PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.9, metallic=0.0),
            texture=basenodes.PixelTexture(image=[1, 1, 3, colour]))
        shape = basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=appearance)
        found.append(basenodes.Transform(translation=(-3.0 + 2.0 * (n % 3), -2.0 + 2.5 * (n // 3), 0.0), children=[shape]))
    return [scenes.sun(), *found]


def textured(monkeypatch, table, **definition):
    """The picture of the textured field with the table of textures on or off, and the runs of the last frame's store draws."""
    monkeypatch.setenv('OPENGLCONTEXT_MAP_TABLE', '1' if table else '0')
    renderoptions.reset_env_cache()
    with scene_context(textured_field(), size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        drawn(context)
        picture = drawn(context)
        pool = webgpu_pass(context)
        held = None if pool.statics.map_table is None else (pool.statics.map_table.places_used, pool.statics.map_table.rows_used)
        return picture, len(pool.last_view.stored_runs), held


def test_textured_shapes_are_one_run_through_the_table_and_draw_alike(monkeypatch):
    with_table, runs, table = textured(monkeypatch, True)
    without, separate, absent = textured(monkeypatch, False)
    assert runs == 1 and separate == len(TEXTURES) and absent is None
    assert table == (len(TEXTURES), len(TEXTURES))
    assert np.abs(with_table - without).max() <= 1
    assert with_table[..., 0].max() > 100 and with_table[..., 2].max() > 100


def test_textured_shapes_in_a_traced_frame_draw_alike_through_the_table(monkeypatch):
    with_table, _runs, _table = textured(monkeypatch, True, reflections={'method': 'rays'}, shadowing={'method': 'rays'})
    without, _separate, _absent = textured(monkeypatch, False, reflections={'method': 'rays'}, shadowing={'method': 'rays'})
    assert np.abs(with_table - without).mean() < 1.0


def test_a_shape_removed_gives_back_the_place_of_its_texture(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_MAP_TABLE', '1')
    renderoptions.reset_env_cache()
    children = textured_field()
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn(context)
        table = webgpu_pass(context).statics.map_table
        assert table.places_used == len(TEXTURES)
        context.getSceneGraph().children = children[:4]
        del children[4:]
        drawn(context, 3)
        gc.collect()
        assert table.places_used == 3 and table.rows_used == 3


@pytest.mark.parametrize('traced', [False, True])
def test_a_run_with_maps_of_its_own_beside_tabled_runs_binds_its_own_groups(monkeypatch, traced):
    """A clearcoat map keeps a shape out of the table, so its run reads one bind group fewer than a tabled run."""
    monkeypatch.setenv('OPENGLCONTEXT_MAP_TABLE', '1')
    renderoptions.reset_env_cache()
    coated = basenodes.Appearance(material=PhysicalMaterial(
        baseColor=(1.0, 1.0, 1.0), roughness=0.4, metallic=0.0, clearcoat=1.0,
        clearcoatTexture=basenodes.PixelTexture(image=[1, 1, 3, 0xFFFFFF])),
        texture=basenodes.PixelTexture(image=[1, 1, 3, 0x808080]))
    own = basenodes.Transform(translation=(3.0, 2.0, 0.0), children=[basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=coated)])
    traces = dict(reflections={'method': 'rays'}, shadowing={'method': 'rays'}) if traced else {}
    with scene_context([*textured_field(), own], size=SIZE, api='vulkan', software=True, ibl='off', **traces) as context:
        drawn(context)
        picture = drawn(context)
        pool = webgpu_pass(context)
        assert len(pool.last_view.stored_runs) == 2
        assert sorted(run.tabled for run in pool.last_view.stored_runs) == [False, True]
    assert picture.max() > 60


def test_a_shape_outside_the_view_is_held_and_not_drawn():
    children = field()
    far = basenodes.Transform(translation=(4000.0, 0.0, 0.0),
                              children=[basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=colour(5))])
    with scene_context([*children, far], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn(context)
        pool = webgpu_pass(context)
        assert len(pool.last_view.stored) == 10
        assert sum(len(run.parts) for run in pool.last_view.stored_runs) == 9
        far.translation = (1.0, 0.0, 0.0)
        drawn(context)
        assert sum(len(run.parts) for run in pool.last_view.stored_runs) == 10


def test_the_shapes_of_an_arriving_tile_are_made_over_the_frames_that_follow(monkeypatch):

    monkeypatch.setattr(devicedraw, 'STATIC_FREE', 10)
    monkeypatch.setattr(devicedraw, 'STATIC_FREE_SECONDS', 1e9)
    monkeypatch.setattr(devicedraw, 'LOADING_FREE', 10)
    monkeypatch.setattr(devicedraw, 'HOLD_EVERY', 1)
    monkeypatch.setattr(devicedraw, 'STATIC_SECONDS', 0.0)
    monkeypatch.setattr(devicedraw, 'LOADING_SECONDS', 0.0)
    shapes = [basenodes.Shape(geometry=triangle(0.05 * n, 0.0, 0.04), appearance=colour(n % 9)) for n in range(40)]
    with scene_context([scenes.sun(), *shapes], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        counts = []
        for _ in range(5):
            drawn(context, 1)
            counts.append(len(webgpu_pass(context).last_view.stored))
        assert counts == [10, 20, 30, 40, 40]


def test_a_traced_frame_gathers_the_rays_of_the_shapes_that_arrived_and_no_others(monkeypatch):
    from OpenGLContext.passes import webgpurays

    monkeypatch.setattr(devicedraw, 'STATIC_FREE', 10)
    monkeypatch.setattr(devicedraw, 'STATIC_FREE_SECONDS', 1e9)
    monkeypatch.setattr(devicedraw, 'LOADING_FREE', 10)
    monkeypatch.setattr(devicedraw, 'HOLD_EVERY', 1)
    monkeypatch.setattr(devicedraw, 'STATIC_SECONDS', 0.0)
    monkeypatch.setattr(devicedraw, 'LOADING_SECONDS', 0.0)
    gathered = [0]
    inner = webgpurays.FrameRays._gather

    def counted(self, casters, seen, placed, wanted):
        casters = list(casters)
        gathered[-1] += len(casters)
        return inner(self, casters, seen, placed, wanted)

    monkeypatch.setattr(webgpurays.FrameRays, '_gather', counted)
    shapes = [basenodes.Shape(geometry=triangle(0.05 * n, 0.0, 0.04), appearance=colour(n % 9)) for n in range(40)]
    with scene_context([scenes.sun(), *shapes], size=SIZE, api='vulkan', software=True, ibl='off', reflections={'method': 'rays'}, shadowing={'method': 'rays'}) as context:
        for _ in range(5):
            gathered.append(0)
            drawn(context, 1)
        assert len(webgpu_pass(context).last_view.stored) == 40
    assert gathered[1:] == [10, 10, 10, 10, 0]


def asks(context, store, frames=1):
    """How many times the store was asked for a shape's entry over ``frames`` frames."""
    asked = []
    find = store.find
    store.find = lambda shape, at=None: asked.append(shape) or find(shape, at)
    try:
        for _ in range(frames):
            drawn(context, 1)
    finally:
        del store.find
    return len(asked)


def test_a_frame_in_which_nothing_changed_asks_the_store_nothing():
    children = field()
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn(context, 3)
        store = webgpu_pass(context)._store
        assert asks(context, store, 5) == 0
        assert len(webgpu_pass(context).last_view.stored) == 9


def test_a_shape_moved_is_placed_from_its_transform_and_one_changed_is_asked_for_again(built_at_once):
    children = field()
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn(context, 3)
        store = webgpu_pass(context)._store
        children[2].translation = (5.0, 1.0, 0.0)
        assert asks(context, store) == 0
        assert asks(context, store, 3) == 0
        entry = store.find(children[2].children[0])
        assert np.allclose(entry.world[3, :3], (5.0, 1.0, 0.0))
        children[3].children[0].appearance.material.baseColor = (1.0, 0.0, 0.0)
        assert asks(context, store) >= 9
        assert asks(context, store, 4) <= 9


def test_a_picture_that_arrives_in_a_texture_is_drawn_by_the_next_frame():
    from PIL import Image

    texture = basenodes.ImageTexture()
    appearance = basenodes.Appearance(material=PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.9, metallic=0.0), texture=texture)
    shape = basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=appearance)
    with scene_context([scenes.sun(), shape], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn(context, 3)
        store = webgpu_pass(context)._store
        picture = Image.new('RGB', (2, 2), (255, 0, 0))
        picture.info['url'] = 'memory:arriving-picture'
        # a loader thread leaves the picture in the node and sends no signal
        texture.__dict__[' image'] = picture
        shown = drawn(context, 1)
        assert shown[..., 0].max() > 100 and shown[..., 2].max() < 60
        assert store.find(shape) is not None


@pytest.mark.parametrize('definition', [{}, {'reflections': {'method': 'rays'}}], ids=['plain', 'traced'])
def test_a_tabled_shape_drawn_one_at_a_time_has_no_row_in_its_state_slot(monkeypatch, definition):
    """The row of the table a stored draw reads its maps from is the store's: a frame that draws the shape without the store reads its state slot as 0."""
    monkeypatch.setenv('OPENGLCONTEXT_MAP_TABLE', '1')
    renderoptions.reset_env_cache()
    with scene_context(textured_field(), size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        held = drawn(context)
        assert len(webgpu_pass(context).last_view.stored_runs) == 1
        monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
        context.getSceneGraph().children = context.getSceneGraph().children[:]
        single = drawn(context, 3)
        assert len(webgpu_pass(context).last_view.stored_runs) == 0
    assert np.abs(held - single).max() <= 1


@pytest.mark.parametrize('hold_every', [1, 4], ids=['held-as-made', 'held-in-groups'])
def test_the_frames_that_follow_an_arrival_ask_the_store_only_for_the_shapes_still_waiting(monkeypatch, hold_every):

    monkeypatch.setattr(devicedraw, 'STATIC_FREE', 4)
    monkeypatch.setattr(devicedraw, 'STATIC_FREE_SECONDS', 1e9)
    monkeypatch.setattr(devicedraw, 'STATIC_SECONDS', 0.0)
    monkeypatch.setattr(devicedraw, 'LOADING_FREE', 40)
    monkeypatch.setattr(devicedraw, 'LOADING_SECONDS', 0.0)
    monkeypatch.setattr(devicedraw, 'HOLD_EVERY', hold_every)
    shapes = [basenodes.Shape(geometry=triangle(0.05 * n, 0.0, 0.04), appearance=colour(n % 9)) for n in range(40)]
    more = [basenodes.Shape(geometry=triangle(0.05 * n, 1.0, 0.04), appearance=colour(n % 9)) for n in range(40)]
    sun = scenes.sun()
    with scene_context([sun, *shapes], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn(context, 3)
        pool = webgpu_pass(context)
        store = pool._store
        context.getSceneGraph().children.extend(more)
        drawn(context, 1)
        for _ in range(60):
            waiting = 80 - len(pool.last_view.stored)
            assert asks(context, store) <= waiting
            if not waiting:
                break
        assert len(pool.last_view.stored) == 80
        assert asks(context, store, 3) == 0
        after = drawn(context)
        # a walk made from nothing finds what the kept one holds
        pool.storing.settled = []
        assert np.array_equal(drawn(context), after)
        assert len(pool.last_view.stored) == 80


def test_the_shapes_a_scene_starts_with_are_made_in_long_slices_and_those_that_arrive_later_in_short_ones(monkeypatch):

    monkeypatch.setattr(devicedraw, 'STATIC_FREE', 4)
    monkeypatch.setattr(devicedraw, 'STATIC_FREE_SECONDS', 1e9)
    monkeypatch.setattr(devicedraw, 'STATIC_SECONDS', 0.0)
    monkeypatch.setattr(devicedraw, 'LOADING_FREE', 40)
    monkeypatch.setattr(devicedraw, 'LOADING_SECONDS', 0.0)
    monkeypatch.setattr(devicedraw, 'HOLD_EVERY', 8)
    shapes = [basenodes.Shape(geometry=triangle(0.05 * n, 0.0, 0.04), appearance=colour(n % 9)) for n in range(40)]
    more = [basenodes.Shape(geometry=triangle(0.05 * n, 1.0, 0.04), appearance=colour(n % 9)) for n in range(40)]
    sun = scenes.sun()
    with scene_context([sun, *shapes], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn(context, 1)
        pool = webgpu_pass(context)
        assert len(pool.last_view.stored) == 40 and not pool.report().loading
        context.getSceneGraph().children.extend(more)
        counts = []
        for _ in range(40):
            drawn(context, 1)
            counts.append(len(pool.last_view.stored))
        assert counts[0] < 60 and counts[-1] == 80, counts


def test_a_shape_placed_at_several_paths_is_drawn_at_every_one(monkeypatch):
    """A shape used twice (a mesh two glTF nodes name, a DEF used again) is one object with a place for each path."""
    def pictures_of():
        shape = basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=colour(4))
        places = [basenodes.Transform(translation=(x, 0.0, 0.0), children=[shape]) for x in (-2.0, 2.0)]
        with scene_context([scenes.sun(), *places], size=SIZE, api='vulkan', software=True, ibl='off') as context:
            drawn(context)
            alone = drawn(context)
        return alone

    with_store = pictures_of()
    monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
    without = pictures_of()
    assert np.abs(with_store - without).max() <= 1
    half = SIZE[0] // 2
    assert with_store[:, :half].max() > 60 and with_store[:, half:].max() > 60


def test_the_ids_watched_stay_the_size_of_the_scene_as_nodes_come_and_go(monkeypatch):
    """Nodes added and removed many times over, as a streamed world's tiles are, leave no ids behind them."""
    from OpenGLContext.passes import webgpuwatch

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setattr(webgpuwatch, 'SPARE_IDS', 16)
    monkeypatch.setattr(devicedraw, 'HOLD_EVERY', 1)   # the store takes a shape in the frame it arrives

    def box(x, colour=(1, 0, 0)):
        return basenodes.Transform(translation=(x, 0, -5), children=[basenodes.Shape(
            appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(emissiveColor=colour)),
            geometry=triangle(-0.5, -0.5, 1.0))])

    stays = box(0)
    with scene_context([basenodes.Transform(children=[stays])], api='vulkan', software=True) as context:
        root = context.getSceneGraph().children[0]
        for _ in range(3):
            drawn_image(context)
        passing = webgpu_pass(context)
        first = len(passing._changes)
        gone = []       # held, so that no node made later takes the id of one that went
        for n in range(40):
            gone.append(box(1 + 0.01 * n, (0, 1, 0)))
            root.children = [stays, gone[-1]]
            drawn_image(context)
            root.children = [stays]
            drawn_image(context)
        assert len(passing._changes) <= 2 * first + 2 * 16
        stays.translation = (30, 0, -5)
        assert drawn_image(context)[:, :, 0].max() < 128, 'a node watched since before is still watched'
