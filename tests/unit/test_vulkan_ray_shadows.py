"""Shadows traced by ray query in the raster pass of an ``api='vulkan'`` context (``shadowing.method='rays'``).

A floor seen from above, an occluder two units over its middle and a light at
45 degrees: the occluder's shadow lies on the floor to one side of it.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpurayshadows  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, Coordinate, DirectionalLight, IndexedFaceSet, NavigationInfo, Normal, PixelTexture, PointLight, Shape,
    Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable, webgpu_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_layer_scenes as layers  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (64, 64)
#: The columns of the middle row that see the floor in the occluder's shadow, and out of it.
SHADED, LIT = 9, 55


def white():
    return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))


def scene(light):
    return [
        Viewpoint(position=(0.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        light,
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(12.0, 0.2, 12.0)), appearance=white())]),
        Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=white())]),
    ]


def sun():
    return DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0)


def lamp():
    return PointLight(location=(4.0, 6.0, 0.0), intensity=40.0, attenuation=(0.0, 0.0, 1.0), radius=100.0)


def drawn(api='vulkan', light=sun, children=None, **definition):
    """The middle row's brightness at the shaded and lit columns, and the picture."""
    reason = vulkan_unavailable(prefer='software') if api == 'vulkan' else webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    with scene_context(children if children is not None else scene(light()), size=SIZE, api=api, software=True,
                       ibl='off', **definition) as context:
        for _ in range(3):
            picture = drawn_image(context)
        device = context.windowsystem.device
        if api == 'vulkan' and not device.ray_queries:
            pytest.skip('%s offers no ray queries' % (device.description,))
        messages = list(getattr(device, 'messages', []))
    assert not messages
    row = picture[SIZE[1] // 2].astype(float).mean(axis=1)
    return row[SHADED], row[LIT], picture.astype(int)


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


@pytest.mark.parametrize('light', [sun, lamp], ids=['sun', 'lamp'])
def test_the_occluder_shades_the_floor_beside_it(light):
    shaded, lit, _picture = drawn(light=light, shadowing={'method': 'rays'})
    assert shaded < 0.6 * lit, (shaded, lit)


def test_with_shadows_off_the_floor_is_lit_throughout():
    shaded, lit, _picture = drawn(shadowing={'method': 'rays'}, shadows=False)
    assert shaded > 0.8 * lit, (shaded, lit)


def test_a_light_that_casts_no_shadow_casts_none():
    shaded, lit, _picture = drawn(
        light=lambda: DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0, shadows=False), shadowing={'method': 'rays'})
    assert shaded > 0.8 * lit, (shaded, lit)


def test_the_shadow_falls_where_the_shadow_maps_put_it():
    traced = drawn(shadowing={'method': 'rays'})[2]
    mapped = drawn()[2]
    difference = np.abs(traced - mapped).max(axis=2)
    assert (difference > 30).mean() < 0.04, (difference > 30).mean()


def test_a_cut_out_card_is_drawn_where_its_alpha_passes_and_not_where_it_fails():
    def card(x, colour, transparency):
        material = PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.9, transparency=transparency)
        return Transform(translation=(x, 2.0, 0.0), children=[
            Shape(geometry=Box(size=(1.2, 0.2, 1.2)), appearance=Appearance(material=material, alphaMode='MASK', alphaCutoff=0.5))])

    children = scene(sun())[:-1] + [card(-1.0, (1.0, 0.2, 0.2), 0.7), card(1.0, (0.2, 0.2, 1.0), 0.2)]
    picture = drawn(children=children, shadowing={'method': 'rays'})[2]
    row = SIZE[1] // 2
    left, right = picture[row, SIZE[0] // 2 - 13], picture[row, SIZE[0] // 2 + 13]
    assert abs(left[0] - left[2]) < 25, 'the card whose alpha fails shows the floor: %s' % (left,)
    assert right[2] - right[0] > 60, 'the card whose alpha passes is drawn: %s' % (right,)


def test_a_shadow_follows_the_occluder_that_moves():
    children = scene(sun())
    occluder = children[-1]
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}) as context:
        for _ in range(2):
            before = drawn_image(context).astype(float)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        occluder.translation = (0.0, 2.0, 4.0)
        for _ in range(2):
            after = drawn_image(context).astype(float)
        assert not context.windowsystem.device.messages
    assert after[32, SHADED].mean() > 1.5 * before[32, SHADED].mean()


def static_card(size=1.0):
    """A square in the xz plane as a tile loader leaves a mesh: static, so the pass holds it in the static store."""
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh

    corners = np.array([(-size, 0, -size), (size, 0, -size), (size, 0, size), (-size, 0, size)], np.float32)
    mesh = PBRMesh(positions=corners, normals=np.tile((0.0, 1.0, 0.0), (4, 1)).astype(np.float32), texcoords=corners[:, [0, 2]],
                   indices=np.array((0, 2, 1, 0, 3, 2), np.uint32), unique=True)
    mesh.static = True
    return mesh


def test_a_held_shape_that_moves_every_frame_is_placed_from_columns_and_makes_no_placement_object(monkeypatch):
    from OpenGLContext.passes import webgpurays

    mover = Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=static_card(), appearance=white())])
    children = [*scene(sun())[:-1], mover]
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}) as context:
        for _ in range(3):
            before = drawn_image(context).astype(float)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        mover.translation = (0.0, 2.0, 1.0)
        for _ in range(2):
            drawn_image(context)
        made = []
        real = webgpurays.RayPlacement
        monkeypatch.setattr(webgpurays, 'RayPlacement', lambda *given, **named: made.append(len(given[0].positions)) or real(*given, **named))
        pictures = []
        for z in (2.0, 3.0, 4.0):
            mover.translation = (0.0, 2.0, z)
            pictures.append(drawn_image(context).astype(float))
        assert not context.windowsystem.device.messages
    assert 4 not in made, 'a frame that moves the held card makes no placement for it'
    assert pictures[-1][32, SHADED].mean() > 1.5 * before[32, SHADED].mean(), 'its shadow follows it'


def test_a_device_with_no_ray_queries_draws_the_shadow_maps():
    shaded, lit, _picture = drawn(api='webgpu', shadowing={'method': 'rays'})
    assert shaded < 0.6 * lit, (shaded, lit)


def test_repeated_shapes_cast_too():
    """Shapes drawn together as one instanced batch, which the pass keeps apart from its single draws."""
    children = scene(sun())
    occluder = Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=white())
    children[-1] = Transform(translation=(0.0, 2.0, 0.0), children=[occluder])
    children.extend(Transform(translation=(0.0, 2.0, 20.0 + 3.0 * number), children=[occluder]) for number in range(40))
    shaded, lit, _picture = drawn(children=children, shadowing={'method': 'rays'})
    assert shaded < 0.6 * lit, (shaded, lit)


def shadowed(children, **definition):
    """The picture of ``children`` on Vulkan, with shadow maps or traced shadows."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(children, size=(128, 128), api='vulkan', software=True, ibl='off', shadowCascades=2, **definition) as context:
        for _ in range(3):
            picture = drawn_image(context)
        device = context.windowsystem.device
        if not device.ray_queries:
            pytest.skip('no ray queries')
        assert not device.messages
    return picture.astype(int)


def shade_of(picture, plain):
    """Where ``picture`` is much darker than ``plain``, the same scene with nothing casting."""
    return (plain - picture).max(axis=2) > 40


def test_a_posed_figure_rays_cannot_meet_casts_its_shadow():
    """A skinned mesh is posed in its vertex stage, where no ray meets it: it casts into a shadow map the surfaces read beside their rays."""
    plain = shadowed(scenes.the_shadow_of_a_skinned_bar(), shadows=False)
    mapped = shade_of(shadowed(scenes.the_shadow_of_a_skinned_bar()), plain)
    traced = shade_of(shadowed(scenes.the_shadow_of_a_skinned_bar(), shadowing={'method': 'rays'}), plain)
    assert mapped.sum() > 100
    assert (mapped & traced).sum() > 0.9 * mapped.sum(), (mapped.sum(), traced.sum())


def test_a_figure_and_a_solid_both_cast():
    def children():
        found = scenes.the_shadow_of_a_skinned_bar()
        return [*found, Transform(translation=(1.8, 0.0, 1.0), children=[Shape(geometry=Box(size=(0.8, 0.8, 0.8)), appearance=white())])]

    plain = shadowed(children(), shadows=False)
    mapped = shade_of(shadowed(children()), plain)
    traced = shade_of(shadowed(children(), shadowing={'method': 'rays'}), plain)
    assert (mapped & traced).sum() > 0.9 * mapped.sum(), (mapped.sum(), traced.sum())


def test_with_nothing_but_what_rays_meet_no_map_is_drawn():
    from OpenGLContext.passes.renderpass import webgpu_pass

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(scene(sun()), size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}) as context:
        drawn_image(context)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        assert not webgpu_pass(context).prepare(context).layer_draws


def test_a_layer_node_that_casts_nothing_puts_no_mesh_in_a_map():
    """No layer node reads the maps, so a grid drawn with a scene leaves what rays meet to the rays."""
    from OpenGLContext.multiview.grid import Grid
    from OpenGLContext.passes.renderpass import webgpu_pass

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context([*scene(sun()), Grid()], size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}) as context:
        drawn_image(context)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        assert not webgpu_pass(context).prepare(context).layer_draws


def lit_pipelines(context, monkeypatch):
    """A list that gathers the constants of each lit pipeline the context's device makes from here on."""
    device = context.windowsystem.device
    made = []
    create = device.create_pipeline

    def keep(description):
        if 'FEATURES' in description.constants and description.depth is not None:
            made.append(dict(description.constants))
        return create(description)

    monkeypatch.setattr(device, 'create_pipeline', keep)
    return made


@pytest.mark.parametrize('definition', [{'shadowing': {'method': 'rays'}}, {'shadows': False}], ids=['traced', 'no shadows'])
def test_a_view_with_no_shadow_map_has_the_maps_left_out_of_its_lit_pipelines(definition, monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(scene(sun()), size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        made = lit_pipelines(context, monkeypatch)
        for _ in range(3):
            drawn_image(context)
        assert not context.windowsystem.device.messages
    assert made and all(each.get('SHADOW_MAPS') == 0.0 for each in made), made


def test_a_view_with_a_shadow_map_keeps_the_maps_in_its_lit_pipelines(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(scenes.the_shadow_of_a_skinned_bar(), size=SIZE, api='vulkan', software=True, ibl='off', shadowCascades=2) as context:
        made = lit_pipelines(context, monkeypatch)
        for _ in range(3):
            drawn_image(context)
    assert made and not any('SHADOW_MAPS' in each for each in made), made


def test_a_shadow_map_that_appears_after_frames_without_one_is_read():
    """The pipelines made while the view had no map are not the ones that draw it once it has."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    plain = shadowed(scenes.the_shadow_of_a_skinned_bar(), shadows=False)
    with scene_context(scenes.the_shadow_of_a_skinned_bar(), size=(128, 128), api='vulkan', software=True, ibl='off',
                       shadowCascades=2, shadows=False) as context:
        for _ in range(3):
            drawn_image(context)
        context.contextDefinition.shadows = True
        for _ in range(3):
            later = drawn_image(context).astype(int)
        assert not context.windowsystem.device.messages
    assert shade_of(later, plain).sum() > 100


def test_what_a_layer_node_casts_falls_on_the_surfaces_that_trace():
    """Trees are drawn by a layer node, which rays do not meet: their shadows reach the floor by the maps."""
    def children():
        light = DirectionalLight(direction=(-0.6, -1.0, -0.3), intensity=2.0, shadows=True)
        return [layers.seen_from(position=(0, 7.0, 12.0), pitch=-0.5), light, layers.floor(), layers.trees(count=12)]

    plain = shadowed(children(), shadows=False)
    mapped = shade_of(shadowed(children()), plain)
    traced = shade_of(shadowed(children(), shadowing={'method': 'rays'}), plain)
    assert mapped.sum() > 100, mapped.sum()
    assert (mapped & traced).sum() > 0.9 * mapped.sum(), (mapped.sum(), traced.sum())


def lamps(count):
    """``count`` shadow casting lamps in a ring above the occluder."""
    found = []
    for number in range(count):
        turn = 2.0 * math.pi * number / count
        found.append(PointLight(location=(2.0 * math.cos(turn), 4.0, 2.0 * math.sin(turn)), intensity=1.5 / count, shadows=True))
    return found


def traced_pictures(children, monkeypatch, **definition):
    """The traced picture of ``children`` with the shadow pass, and with each surface tracing for itself, and the two textures of the pass's mask."""
    from OpenGLContext.passes.renderpass import webgpu_pass
    from OpenGLContext.passes.webgpupass import WebGPUPass

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    found = []
    for ahead in (True, False):
        if not ahead:
            monkeypatch.setattr(WebGPUPass, 'prepasses', lambda *given: False)
        with scene_context(children(), size=SIZE, api='vulkan', software=True, ibl='off', **merged({'shadowing': {'method': 'rays'}}, definition)) as context:
            for _ in range(3):
                picture = drawn_image(context)
            device = context.windowsystem.device
            if not device.ray_queries:
                pytest.skip('no ray queries')
            passed = webgpu_pass(context)
            if ahead:
                assert passed._shadow_mask is not None and passed._shadow_mask.texture is not None and passed._shadow_mask.second is not None
                mask = device.read_texture(passed._shadow_mask.texture), device.read_texture(passed._shadow_mask.second)
            assert not device.messages
        found.append(picture.astype(int))
    return found[0], found[1], mask


def test_the_shadow_pass_draws_what_each_surface_tracing_draws(monkeypatch):
    ahead, inline, (first, second) = traced_pictures(lambda: scene(sun()), monkeypatch)
    assert (np.abs(ahead - inline).max(axis=2) > 24).mean() < 0.01
    assert (first[..., 0] == 0).any() and (first[..., 0] == 255).any()
    # A light the frame does not have is lit everywhere.
    assert (second == 255).all()


def mask_reads(monkeypatch):
    """Whether each frame drawn from here on had the shadow pass read the surfaces' normals, and whether its surfaces traced rays themselves."""
    from OpenGLContext.passes.webgpupass import WebGPUPass

    found = []
    kept = WebGPUPass.encode_prepass

    def encode(self, *given):
        found.append((self.mask_reads_normals, self.traced_past_mask))
        return kept(self, *given)

    monkeypatch.setattr(WebGPUPass, 'encode_prepass', encode)
    return found


@pytest.mark.parametrize('from_depth', [4, 8], ids=['four from the depth', 'eight from the depth'])
def test_the_shadow_pass_traces_every_light_with_a_ray_of_its_own(from_depth, monkeypatch):
    """The lights past those traced from the depth (``shadowing.maskLights``) are traced from the normals the prepass writes, and are
    in the second texture of the mask: the surfaces that read it trace none."""
    assert webgpurayshadows.OWN_RAYS <= webgpurayshadows.MASKED_LIGHTS
    found = mask_reads(monkeypatch)
    ahead, inline, (first, second) = traced_pictures(lambda: [*scene(sun()), *lamps(7)], monkeypatch, shadowing={'maskLights': from_depth})
    assert found and set(found) == {(from_depth < 8, False)}
    assert (np.abs(ahead - inline).max(axis=2) > 24).mean() < 0.01
    assert (first[..., 3] == 0).any()
    assert all((second[..., channel] == 0).any() for channel in range(4))


def test_a_frame_of_four_lights_or_fewer_writes_no_normals_in_its_prepass(monkeypatch):
    assert webgpurayshadows.MASK_LIGHTS == 4
    found = mask_reads(monkeypatch)
    _ahead, _inline, (_first, second) = traced_pictures(lambda: [*scene(sun()), *lamps(3)], monkeypatch)
    assert found and set(found) == {(False, False)}
    assert (second == 255).all()


def tilted_floor():
    """A floor whose triangles face up and whose vertex normals lean far to +x, under five lamps of which the last is far to -x:
    that lamp is in front of the triangles and behind the surface their normals describe."""
    lean = (math.sin(math.radians(80.0)), math.cos(math.radians(80.0)), 0.0)
    floor = IndexedFaceSet(
        coord=Coordinate(point=[(-6.0, 0.0, -6.0), (-6.0, 0.0, 6.0), (6.0, 0.0, 6.0), (6.0, 0.0, -6.0)]),
        coordIndex=[0, 1, 2, 3, -1], normal=Normal(vector=[lean] * 4), normalIndex=[0, 1, 2, 3, -1])
    return [
        Viewpoint(position=(0.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        *lamps(4),
        PointLight(location=(-20.0, 1.0, 0.0), intensity=40.0, attenuation=(0.0, 0.0, 1.0), radius=100.0, shadows=True),
        Shape(geometry=floor, appearance=white()),
    ]


def test_a_light_past_those_traced_from_the_depth_starts_its_ray_off_the_vertex_normal(monkeypatch):
    """The lit surface's own ray is blocked by its surface where the light is behind its vertex normal; the shadow pass's ray from the
    prepass's normals answers the same, where a normal taken from the depth would find the light above the floor."""
    ahead, inline, (_first, second) = traced_pictures(tilted_floor, monkeypatch)
    middle = second[SIZE[1] // 2, SIZE[0] // 2]
    assert middle[0] == 0, middle
    assert (np.abs(ahead - inline).max(axis=2) > 24).mean() < 0.01


def two_materials():
    """The scene with a red and a blue box beside the occluder, each with a map of its own."""
    def box(x, texel):
        material = PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.9, metallic=0.0,
                                    baseTexture=PixelTexture(image=[1, 1, 3, texel]))
        return Transform(translation=(x, 0.5, 2.0), children=[Shape(geometry=Box(size=(1.5, 1.0, 1.5)), appearance=Appearance(material=material))])

    return [*scene(sun()), box(-2.0, 0xFF0000), box(2.0, 0x0000FF)]


def test_each_surface_keeps_its_own_material_when_shadows_are_traced_ahead(monkeypatch):
    ahead, inline, _mask = traced_pictures(two_materials, monkeypatch)
    assert (np.abs(ahead - inline).max(axis=2) > 24).mean() < 0.01


def coplanar():
    """Two plates at one depth over the floor, red first and then blue: the one drawn first keeps the pixels."""
    def plate(colour):
        material = PhysicalMaterial(baseColor=colour, roughness=0.9, metallic=0.0)
        return Transform(translation=(0.0, 0.5, 2.0), children=[Shape(geometry=Box(size=(3.0, 0.4, 2.0)), appearance=Appearance(material=material))])

    return [*scene(sun()), plate((0.9, 0.0, 0.0)), plate((0.0, 0.0, 0.9))]


def test_surfaces_at_one_depth_show_the_one_they_show_without_a_prepass(monkeypatch):
    ahead, inline, _mask = traced_pictures(coplanar, monkeypatch)
    assert (np.abs(ahead - inline).max(axis=2) > 24).mean() < 0.01


def cut_out():
    """A plate over the floor that is clear on one half: a surface that discards where its map is."""
    material = PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.9, metallic=0.0,
                                baseTexture=PixelTexture(image=[2, 1, 4, 0xFF0000FF, 0xFF000000]))
    plate = Shape(geometry=Box(size=(5.0, 0.2, 5.0)), appearance=Appearance(material=material, alphaMode='MASK'))
    return [*scene(sun()), Transform(translation=(0.0, 1.0, 0.0), children=[plate])]


def test_a_surface_that_discards_shows_what_is_behind_it_when_shadows_are_traced_ahead(monkeypatch):
    ahead, inline, _mask = traced_pictures(cut_out, monkeypatch)
    # The edge of the shadow falls on a pixel either side of where it does when the surface traces: the two rays start from a normal of
    # the depth and of the shading, so one column of the picture may differ.
    assert (np.abs(ahead - inline).max(axis=2) > 24).mean() < 0.02
    floor = (ahead == 187).all(axis=2)
    assert floor.mean() > 0.3


@pytest.mark.parametrize('ahead', [True, False], ids=['shadow pass', 'traced by the surface'])
def test_a_surface_seen_from_behind_traces_from_the_side_it_is_seen_from(ahead, monkeypatch):
    from OpenGLContext.passes.webgpupass import WebGPUPass
    from tests.unit.test_shadow_back_faces import seen_from_behind

    if not ahead:
        monkeypatch.setattr(WebGPUPass, 'prepasses', lambda *given: False)
    shaded, lit, _picture = drawn(children=seen_from_behind(), shadowing={'method': 'rays'})
    assert lit > 100 and shaded < 0.6 * lit, (shaded, lit)
