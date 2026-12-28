"""Shapes that are seen through, held by the static store: those that blend in any order, drawn in the order of the draws that blend over them, and glass."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.devicestored import DeviceStored  # noqa: E402 after the skip
from OpenGLContext.passes import devicedraw, devicerayscene, webgpupass  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip
from tests.unit.test_webgpu_mesh_pool import triangle  # noqa: E402 after the skip

SIZE = (64, 64)
PANES = 6


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def pane(n, **material):
    fields = {'baseColor': (0.15 * n, 0.7, 1.0 - 0.15 * n), 'roughness': 0.9, 'metallic': 0.0, 'transparency': 0.5, **material}
    shape = basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=basenodes.Appearance(material=PhysicalMaterial(**fields)))
    return basenodes.Transform(translation=(-0.6 + 0.25 * n, -0.4 + 0.15 * n, -1.5 + 0.6 * n), scale=(2.0, 2.0, 2.0), children=[shape])


def panes(between=()):
    """Overlapping see-through triangles one behind another before a wall, and what is ``between`` them."""
    wall = basenodes.Transform(translation=(-1.0, -1.0, -2.5), scale=(4.0, 4.0, 1.0), children=[
        basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=0.0)))])
    return [scenes.sun(), wall, *(pane(n) for n in range(PANES)), *between]


def lettered(z):
    """Text, which blends in order, at the depth ``z``."""
    return basenodes.Transform(translation=(-1.5, 0.0, z), children=[scenes.lettering(('OOOO',), colour=(1.0, 0.2, 0.1))])


def drawn(context, frames=3):
    for _ in range(frames):
        picture = drawn_image(context)
    assert not context.windowsystem.device.messages
    return picture.astype(int)


def held(context):
    """The runs of see-through shapes the last frame drew from the store, by how many shapes are in each."""
    planned = webgpu_pass(context).prepare(context)
    return [len(draw.parts) for draw in planned.draws if draw.run_key is not None and draw.weighted]


def compare(monkeypatch, make, change=None, **definition):
    """The picture with the store and without it, and the runs the store drew."""
    pictures, runs = [], []
    for storing in (True, False):
        if not storing:
            monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
        children = make()
        with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', **{'orderIndependentTransparency': True, **definition}) as context:
            drawn(context)
            if change is not None:
                change(children)
            pictures.append(drawn(context))
            runs.append(held(context))
    assert not runs[1]
    assert pictures[0].std() > 5
    return (*pictures, runs[0])


@pytest.mark.parametrize('definition', [
    {}, {'shadows': True}, {'bloom': True}, {'reflections': {'method': 'rays'}, 'occlusion': {'method': 'rays'}, 'shadowing': {'method': 'rays'}},
], ids=['plain', 'shadow maps', 'bloom', 'rays'])
def test_the_store_draws_what_the_shapes_draw_one_at_a_time(monkeypatch, definition):
    with_store, without, runs = compare(monkeypatch, panes, **definition)
    assert sum(runs) == PANES
    assert np.abs(with_store - without).max() <= 1


@pytest.mark.parametrize('z', [-1.2, 0.0, 1.2, 3.0])
def test_text_between_the_shapes_is_over_those_behind_it_and_under_those_before_it(monkeypatch, z):
    with_store, without, runs = compare(monkeypatch, lambda: panes([lettered(z)]))
    assert sum(runs) == PANES and len(runs) >= 1
    assert np.abs(with_store - without).max() <= 1


def test_text_splits_the_run_into_what_is_behind_it_and_what_is_before_it(monkeypatch):
    _with, _without, runs = compare(monkeypatch, lambda: panes([lettered(0.0)]))
    assert sorted(runs) == [3, 3]


def test_a_shape_moved_is_drawn_where_it_went(monkeypatch):
    def move(children):
        children[3].translation = (0.8, 0.9, 1.0)

    with_store, without, _runs = compare(monkeypatch, panes, move)
    assert np.abs(with_store - without).max() <= 1


def test_a_material_made_opaque_is_drawn_opaque(monkeypatch):
    def fill(children):
        children[4].children[0].appearance.material.transparency = 0.0

    with_store, without, runs = compare(monkeypatch, panes, fill)
    assert sum(runs) == PANES - 1
    assert np.abs(with_store - without).max() <= 1


def test_a_see_through_shape_that_glows_makes_no_light_and_one_in_a_mirror_is_not_shown():
    """What rays see and what gives light are opaque surfaces, held by the store or not."""
    children = [scenes.sun(), *(pane(n, emissiveColor=(4.0, 1.0, 1.0)) for n in range(PANES))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', orderIndependentTransparency=True) as context:
        drawn(context)
        device_pass = webgpu_pass(context)
        planned = device_pass.prepare(context)
        assert len(planned.stored) == PANES
        assert not list(devicerayscene._stored_seen(planned))
        assert device_pass._store.emitters(0.5) is None


def test_the_shapes_leave_the_store_where_the_option_is_switched_off():
    children = panes()
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', orderIndependentTransparency=True) as context:
        first = drawn(context)
        assert sum(held(context)) == PANES
        context.contextDefinition.orderIndependentTransparency = False
        switched = drawn(context)
        assert not held(context)
        context.contextDefinition.orderIndependentTransparency = True
        for _ in range(devicedraw.HOLD_EVERY + 1):
            # The shapes are in every frame, those before the store takes them too.
            assert np.abs(drawn(context, 1) - first).max() <= 1
        assert sum(held(context)) == PANES
    with scene_context(panes(), size=SIZE, api='vulkan', software=True, ibl='off', orderIndependentTransparency=False) as context:
        assert np.array_equal(drawn(context), switched)


GLASS = {'transparency': 0.0, 'transmission': 0.9, 'ior': 1.5, 'roughness': 0.1}


def glazed(between=()):
    """The shapes of :func:`panes` as glass."""
    return [scenes.sun(), *panes()[1:2], *(pane(n, **GLASS) for n in range(PANES)), *between]


def held_glass(context):
    planned = webgpu_pass(context).prepare(context)
    return [len(draw.parts) for draw in planned.draws if draw.run_key is not None and draw.glass]


@pytest.mark.parametrize('definition', [
    {}, {'shadows': True}, {'bloom': True}, {'reflections': {'method': 'rays'}, 'occlusion': {'method': 'rays'}, 'shadowing': {'method': 'rays'}},
    {'reflections': {'method': 'rays'}, 'quality': {'temporalAA': 'taa'}},
], ids=['plain', 'shadow maps', 'bloom', 'rays', 'temporal'])
@pytest.mark.parametrize('thick', [False, True], ids=['thin', 'measured'])
def test_the_store_draws_glass_as_the_shapes_draw_one_at_a_time(monkeypatch, definition, thick):
    def make():
        children = glazed([lettered(0.0)])
        if thick:
            for each in children[2:2 + PANES]:
                material = each.children[0].appearance.material
                material.thickness, material.attenuationColor, material.attenuationDistance = 0.4, (0.4, 0.9, 0.5), 0.5
        return children

    pictures = []
    for storing in (True, False):
        if not storing:
            monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
        with scene_context(make(), size=SIZE, api='vulkan', software=True, ibl='off', transmission='full', **definition) as context:
            pictures.append(drawn(context))
            assert sum(held_glass(context)) == (PANES if storing else 0)
    assert pictures[0].std() > 5
    assert np.abs(pictures[0] - pictures[1]).max() <= 1


def test_glass_that_blends_is_drawn_by_itself_in_order(monkeypatch):
    pictures = []
    for storing in (True, False):
        if not storing:
            monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
        with scene_context(glazed(), size=SIZE, api='vulkan', software=True, ibl='off', transmission='blend') as context:
            pictures.append(drawn(context))
            assert not held_glass(context)
    assert np.array_equal(*pictures)


def test_glass_that_glows_gives_no_light_and_is_not_seen_by_reflections():
    children = [scenes.sun(), *(pane(n, emissiveColor=(4.0, 1.0, 1.0), **GLASS) for n in range(PANES))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', transmission='full') as context:
        drawn(context)
        device_pass = webgpu_pass(context)
        planned = device_pass.prepare(context)
        assert len(planned.stored) == PANES
        # The ray scene marks what is glass: only the rays that follow light through glass meet it.
        materials = [material for _mesh, _world, material in devicerayscene._stored_seen(planned)]
        assert [material.glass for material in materials] == [True] * PANES
        assert device_pass._store.emitters(0.5) is None


def test_a_generated_texture_shows_the_stores_glass_as_a_solid(monkeypatch):
    """The panes about a mirror ball that a generated cube map draws, with the store and without it."""
    def make():
        ball = basenodes.Transform(translation=(0.4, 0.2, 2.0), children=[basenodes.Shape(
            geometry=basenodes.Sphere(radius=0.5),
            appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(1.0, 1.0, 1.0)), texture=basenodes.GeneratedCubeMapTexture(size=32, update='ALWAYS')))])
        return [*glazed(), ball]

    pictures = []
    for storing in (True, False):
        if not storing:
            monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
        with scene_context(make(), size=SIZE, api='vulkan', software=True, ibl='off', transmission='full') as context:
            pictures.append(drawn(context, 4))
            assert sum(held_glass(context)) == (PANES if storing else 0)
    assert np.abs(pictures[0] - pictures[1]).max() <= 1
