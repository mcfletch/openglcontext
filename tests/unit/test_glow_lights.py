"""The lights of glowing shapes on desktop GL (``lights.emissive``): light nodes the GL pass walks beside the scene."""
import dataclasses
import math

import numpy as np
import pytest

from OpenGLContext.passes import glowlights
from OpenGLContext.scenegraph import light as light_module
from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, PointLight, Shape, Transform, Viewpoint
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.rendersettings import merged

WHITE = (0.8, 0.8, 0.8)


class Placed:
    """A path to `shape` under a world matrix, as the pass's walk answers it."""

    def __init__(self, shape, matrix=None):
        self.shape = shape
        self.matrix = np.identity(4) if matrix is None else matrix

    def __getitem__(self, index):
        assert index == -1
        return self.shape

    def transformMatrix(self):
        return self.matrix


def glowing(geometry, strength, colour=(1.0, 1.0, 1.0), transparency=0.0):
    return Shape(geometry=geometry, appearance=Appearance(material=PhysicalMaterial(
        baseColor=WHITE, emissiveColor=colour, emissiveStrength=strength, transparency=transparency)))


def panel():
    """A 1 m square facing +z, as a mesh node."""
    flat = surfaces.panel(1.0, 1.0)
    return PBRMesh(positions=flat.positions, normals=flat.normals, texcoords=flat.texcoords, tangents=flat.tangents, indices=flat.indices)


def facing_down(strength):
    """A 1 m panel 2.9 m up, facing the floor, as a path."""
    turned = np.identity(4)
    turned[1, 1], turned[1, 2], turned[2, 1], turned[2, 2] = 0.0, 1.0, -1.0, 0.0
    turned[3, :3] = (0.0, 2.9, 0.0)
    return Placed(glowing(panel(), strength), turned)


def test_a_glowing_panel_is_a_spot_light_facing_the_way_it_faces():
    (lamp,) = glowlights.light_nodes(glowlights.glowing_emitters([facing_down(10.0)], 1.0))
    assert isinstance(lamp, light_module.SpotLight)
    assert np.allclose(lamp.direction, (0.0, -1.0, 0.0), atol=1e-6)
    assert lamp.cutOffAngle == pytest.approx(math.pi / 2)
    assert lamp.beamWidth == 0.0
    assert np.allclose(lamp.color, (1.0, 1.0, 1.0))
    assert lamp.intensity == pytest.approx(10.0, rel=1e-3)
    assert np.allclose(lamp.location, (0.0, 2.9, 0.0), atol=1e-6)
    assert lamp.radius > 0.0 and lamp._attenuation_floor > 0.0
    assert lamp._facing


def test_a_facing_light_is_carried_into_the_clustered_lights_and_the_device_light_buffer():
    """The many-lights record and the WebGPU and Vulkan light buffer both hold the flag the lit shaders read."""
    from OpenGLContext.passes import lightchoice, webgpuscene  # noqa: PLC0415 the modules under test
    values = lightchoice.LightValues(kind=lightchoice.SPOT, position=(0.0, 0.0, 0.0), direction=(0.0, -1.0, 0.0), color=(1.0, 1.0, 1.0),
                                     intensity=1.0, attenuation=(1.0, 0.0, 0.0), attenuation_floor=1.0, light_range=0.0, radius=0.0,
                                     beam_width=0.0, cutoff_angle=math.pi / 2, ambient_intensity=0.0, facing=True)
    (record,) = lightchoice.records([values], [0])
    assert record[5][1] == 1.0
    assert lightchoice.records([dataclasses.replace(values, facing=False)], [0])[0][5][1] == 0.0
    recorder = webgpuscene._LightRecorder()
    recorder.set_light(0, 'spot', direction=(0.0, -1.0, 0.0), beam_width=0.0, cutoff_angle=math.pi / 2, facing=True)
    recorder.set_light(1, 'spot', direction=(0.0, -1.0, 0.0))
    facing, cone = recorder.records
    assert (facing.kind, facing.facing) == (2, True), 'a facing light is a point light lit by the cosine to its direction'
    assert (cone.kind, cone.facing) == (3, False)


def test_a_glowing_box_lights_every_way_and_a_dim_or_blended_shape_gives_no_light():
    box = Placed(glowing(Box(size=(0.5, 0.5, 0.5)), 4.0, colour=(1.0, 0.5, 0.25)))
    dim = Placed(glowing(Box(size=(0.5, 0.5, 0.5)), 0.5))
    blended = Placed(glowing(Box(size=(0.5, 0.5, 0.5)), 4.0, transparency=0.5))
    lamps = glowlights.light_nodes(glowlights.glowing_emitters([box, dim, blended], 1.0))
    assert lamps and all(type(lamp) is light_module.PointLight for lamp in lamps)
    assert np.allclose(lamps[0].color, (1.0, 0.5, 0.25))
    assert glowlights.glowing_emitters([dim, blended], 1.0) is None


def test_the_most_intense_lights_come_first_and_each_names_its_shape():
    dim, bright = facing_down(5.0), facing_down(50.0)
    held = glowlights.GlowLights()
    held.update([dim, bright], 1.0, 0)
    first, second = held.group.children
    assert first.intensity > second.intensity
    assert first._shadow_ignores == frozenset((bright.shape,)) and second._shadow_ignores == frozenset((dim.shape,))
    assert first.shadows and second.shadows


def test_the_lights_are_kept_while_nothing_they_are_made_from_changes():
    held = glowlights.GlowLights()
    placed = facing_down(10.0)
    assert held.update([placed], 1.0, 'a')
    (first,) = held.group.children
    assert not held.update([placed], 1.0, 'a')
    assert not held.update([placed], 1.0, 'b'), 'a new key with the same lights keeps the nodes'
    assert held.group.children == [first]
    held.keep('c', 1.0)
    assert not held.update([], 1.0, 'c'), 'keep() counts the lights as made for its key'


def test_the_lights_are_made_again_for_each_input_that_changes():
    held = glowlights.GlowLights()
    placed = facing_down(10.0)
    held.update([placed], 1.0, 0)

    def location():
        (lamp,) = held.group.children
        return tuple(lamp.location)
    start = location()
    placed.matrix = placed.matrix.copy()
    placed.matrix[3, :3] = (1.0, 2.9, 0.0)
    assert held.update([placed], 1.0, 0), 'a shape that glows moved, with the same key'
    assert location() != start
    placed.shape.appearance.material.emissiveStrength = 30.0
    assert held.update([placed], 1.0, 1)
    assert held.group.children[0].intensity == pytest.approx(30.0, rel=1e-3)
    other = facing_down(10.0)
    assert held.update([placed, other], 1.0, 2) and len(held.group.children) == 2
    assert held.update([placed, other], 20.0, 2) and len(held.group.children) == 1, 'the threshold'
    assert held.clear() and not held.group.children and not held.clear()


def lit_room():
    """A closed white room 4 m across and 3 m high, seen from inside, lit only by a glowing panel on its ceiling facing the floor."""
    side, high, thick = 2.0, 3.0, 0.2

    def wall(at, size):
        return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=Appearance(
            material=PhysicalMaterial(baseColor=WHITE, metallic=0.0, roughness=0.9)))])
    lamp = surfaces.shape(surfaces.panel(1.0, 1.0), PhysicalMaterial(baseColor=WHITE, emissiveColor=(1.0, 1.0, 1.0), emissiveStrength=20.0),
                          (0.0, high - 0.05, 0.0), (1.0, 0.0, 0.0, math.pi / 2))
    return [
        Viewpoint(position=(0.0, 2.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2), fieldOfView=1.0), NavigationInfo(headlight=False),
        wall((0.0, -thick / 2, 0.0), (2 * side, thick, 2 * side)), wall((0.0, high + thick / 2, 0.0), (2 * side, thick, 2 * side)),
        wall((-side - thick / 2, high / 2, 0.0), (thick, high, 2 * side)), wall((side + thick / 2, high / 2, 0.0), (thick, high, 2 * side)),
        wall((0.0, high / 2, -side - thick / 2), (2 * side, high, thick)), wall((0.0, high / 2, side + thick / 2), (2 * side, high, thick)),
        lamp,
    ]


def box_room():
    """The room lit by a glowing 0.4 m box hanging 2.6 m up in place of the panel."""
    room = lit_room()
    room[-1] = Transform(translation=(0.0, 2.6, 0.0), children=[glowing(Box(size=(0.4, 0.4, 0.4)), 20.0)])
    return room


def available(api):
    """Skip where ``api`` has no device here."""
    from OpenGLContext.testing.glcontext import api_unavailable  # noqa: PLC0415 skipped where none
    if api != 'gl' and api_unavailable(api):
        pytest.skip(api_unavailable(api))


APIS = ['gl', 'webgpu', 'vulkan']
DEVICE_APIS = ['webgpu', 'vulkan']


def floor_light(api, room=None, **definition):
    """The mean linear light of the middle of the room's floor, seen from above."""
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 skipped where none
    available(api)
    with scene_context(lit_room() if room is None else room, size=(96, 96), api=api, ibl='off', toneMapping='none', **{'shadows': False, **definition}) as context:
        picture = settled_image(context).astype(float)
    scaled = picture[32:64, 32:64] / 255.0
    return float(np.where(scaled <= 0.04045, scaled / 12.92, ((scaled + 0.055) / 1.055) ** 2.4).mean())


def test_a_room_lit_only_by_a_glowing_panel_is_lit_on_desktop_gl_as_on_vulkan():
    """With lights.emissive off nothing lights the floor on desktop GL; with it on the panel lights it as the light the Vulkan pass makes
    of the same panel does, to 25 per cent."""
    dark = floor_light('gl', lights={'emissive': False})
    lit = floor_light('gl', lights={'emissive': True})
    vulkan = floor_light('vulkan', lights={'emissive': True})
    assert dark < 0.01, dark
    assert lit > 0.05, lit
    assert 0.75 * vulkan < lit < 1.25 * vulkan, (lit, vulkan)


def test_a_glowing_panel_lights_a_wall_beside_it_on_desktop_gl_as_on_vulkan():
    """The panel's light falls off with the cosine of the angle from the way it faces, as a Lambertian panel's does: the middle of a side
    wall, about 54 degrees off the panel's axis, is lit on desktop GL as on Vulkan, to 25 per cent."""
    room = lit_room()
    room[0] = Viewpoint(position=(0.0, 1.5, 0.0), orientation=(0.0, 1.0, 0.0, -math.pi / 2), fieldOfView=0.5)
    lit = floor_light('gl', room, lights={'emissive': True})
    vulkan = floor_light('vulkan', room, lights={'emissive': True})
    assert lit > 0.01, lit
    assert 0.75 * vulkan < lit < 1.25 * vulkan, (lit, vulkan)


def linear_mean(picture):
    scaled = picture[32:64, 32:64].astype(float) / 255.0
    return float(np.where(scaled <= 0.04045, scaled / 12.92, ((scaled + 0.055) / 1.055) ** 2.4).mean())


def test_desktop_gl_follows_a_glowing_panel_that_dims_and_moves():
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 skipped where none
    room = lit_room()
    lamp = room[-1]
    material = lamp.children[0].appearance.material
    with scene_context(room, size=(96, 96), api='gl', ibl='off', toneMapping='none', shadows=False, lights={'emissive': True}) as context:
        lit = linear_mean(settled_image(context))
        material.emissiveStrength = 0.5
        dimmed = linear_mean(settled_image(context))
        material.emissiveStrength = 20.0
        lamp.translation = (0.0, -10.0, 0.0)
        moved = linear_mean(settled_image(context))
    assert lit > 0.05, lit
    assert dimmed < 0.01, 'a panel below the threshold gives no light: %s' % dimmed
    assert moved < 0.01, 'a panel moved under the floor still lights it: %s' % moved


def test_a_glowing_box_lights_the_room_on_desktop_gl_with_shadows_on():
    """The box's light is inside it, and the box is left out of the light's shadow map."""
    lit = floor_light('gl', box_room(), lights={'emissive': True}, shadows=True)
    vulkan = floor_light('vulkan', box_room(), lights={'emissive': True})
    assert 0.9 * vulkan < lit < 1.1 * vulkan, (lit, vulkan)


@pytest.mark.parametrize('batch', [1, 2], ids=['one-at-a-time', 'together'])
def test_a_probe_capture_that_leaves_out_glow_does_not_see_the_panel_glow(batch):
    """The probe grid's captures leave out the glow of a shape that has lights, which light the grid's surroundings directly; a capture
    for a mirror sees it."""
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 skipped where none
    from OpenGLContext.testing.scenes import scene_context  # noqa: PLC0415 skipped where none
    with scene_context(lit_room(), size=(48, 48), api='gl', ibl='off', toneMapping='none', shadows=False, lights={'emissive': False}) as context:
        context.OnDraw(force=1)
        flat = renderpass.current_pass()
        flat.captureBatch = batch
        centres = [(0.0, 1.5, 0.0)] * batch
        seen = [flat.zoneStage.requestMirrorProbe(centre, 16) for centre in centres]
        left_out = [flat.zoneStage.requestMirrorProbe(centre, 16, glow_cutoff=1.0) for centre in centres]
        for _ in range(8):
            context.OnDraw(force=1)
            if all(request.settled for request in seen + left_out):
                break
        flat.captureBatch = 1
    for glowing, dark in zip(seen, left_out):
        assert glowing.faces is not None and dark.faces is not None
        assert glowing.faces.max() > 10.0, glowing.faces.max()
        assert dark.faces.max() < 1.0, dark.faces.max()


def test_the_probe_grid_is_captured_again_when_the_glow_it_leaves_out_changes():
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 skipped where none
    from OpenGLContext.testing.scenes import scene_context  # noqa: PLC0415 skipped where none
    with scene_context(lit_room(), size=(48, 48), api='gl', ibl='off', shadows=False, lights={'emissive': True}) as context:
        context.OnDraw(force=1)
        flat = renderpass.current_pass()
        assert flat.probeGlowCutoff() == 1.0
        before = flat.probeWorld()
        context.contextDefinition.lights.emissiveThreshold = 4.0
        assert flat.probeGlowCutoff() == 4.0
        assert flat.probeWorld() != before
        context.contextDefinition.lights.emissive = False
        assert flat.probeGlowCutoff() == 0.0


@pytest.mark.parametrize('api', APIS)
def test_a_glowing_box_outside_a_closed_room_does_not_light_it_with_shadows_on(api):
    """The walls shadow the light of a glowing shape as they shadow the scene's own lights, and the shape does not shadow its own light."""
    room = lit_room()
    room[-1] = Transform(translation=(-3.0, 1.5, 0.0), children=[glowing(Box(size=(0.4, 0.4, 0.4)), 20.0)])
    outside = floor_light(api, room, lights={'emissive': True}, shadows=True)
    assert outside < 0.01, outside


def grille_room():
    """The room with a grille of 3 cm slats 10 cm apart hung 1 m under the ceiling panel."""
    room = lit_room()
    slats = [Transform(translation=(-1.0 + 0.1 * at, 2.0, 0.0), children=[Shape(geometry=Box(size=(0.03, 0.02, 2.0)), appearance=Appearance(
        material=PhysicalMaterial(baseColor=WHITE, roughness=0.9)))]) for at in range(21)]
    return room + slats


def floor_stripes(api, **definition):
    """The variation of the floor's light across the slats' shadow, as a share of its mean."""
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 skipped where none
    available(api)
    with scene_context(grille_room(), size=(96, 96), api=api, ibl='off', toneMapping='none', shadows=True,
                       **merged({'lights': {'emissive': True}}, definition)) as context:
        picture = settled_image(context).astype(float)[40:56, 40:56].mean(axis=(0, 2))
    return float(picture.std() / max(picture.mean(), 1e-6))


@pytest.mark.parametrize('api', APIS)
def test_the_shadow_of_a_glowing_panel_is_as_soft_as_the_panel_is_wide(api):
    """A 1 m panel 2 m over the floor blurs the shadow of a grille 1 m under it into an even light; a point at its middle would draw
    every slat."""
    assert floor_stripes(api) < 0.05


def blind_room():
    """The room with 1 cm slats every 3 cm hung 40 cm under the ceiling panel, as a blind stands before a window's light."""
    room = lit_room()
    slats = [Transform(translation=(-0.75 + 0.03 * at, 2.55, 0.0), children=[Shape(geometry=Box(size=(0.01, 0.005, 1.5)), appearance=Appearance(
        material=PhysicalMaterial(baseColor=WHITE, roughness=0.9)))]) for at in range(51)]
    return room + slats


def blind_floor(api, **definition):
    """The middle of the floor under the slats, as linear floats ``(rows, columns)``."""
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 skipped where none
    available(api)
    with scene_context(blind_room(), size=(192, 192), api=api, ibl='off', toneMapping='none', shadows=True,
                       **merged({'lights': {'emissive': True}}, definition)) as context:
        return settled_image(context).astype(float)[64:128, 64:128].mean(axis=2)


@pytest.mark.parametrize('api', APIS)
def test_slats_close_before_a_glowing_panel_draw_no_stripes_across_the_floor(api):
    """The panel is wider than the slats are apart, so each point of the floor sees the same share of it between them: the floor is
    evenly lit, with no repeat of the slats in it."""
    columns = blind_floor(api).mean(axis=0)
    assert columns.mean() > 20.0, 'the floor is lit'
    assert columns.std() / columns.mean() < 0.03, columns.round()


@pytest.mark.parametrize('api', APIS)
def test_fewer_reads_of_a_glowing_panels_shadow_leave_more_grain(api):
    """``shadowing.sourceReads`` is how many reads are made across the panel: with a quarter of the default the floor under the slats
    is grainier, and lit the same on average."""
    def grain(floor):
        return float((floor - floor.mean(axis=0, keepdims=True)).std() / floor.mean())
    default, fewer = blind_floor(api), blind_floor(api, shadowing={'sourceReads': 8})
    assert grain(fewer) > 1.5 * grain(default), (grain(fewer), grain(default))
    assert abs(fewer.mean() - default.mean()) < 0.05 * default.mean(), (fewer.mean(), default.mean())


@pytest.mark.parametrize('api', APIS)
def test_glass_between_a_glowing_panel_and_the_floor_lets_its_light_through(api):
    room = lit_room()
    glass = Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(3.8, 0.02, 3.8)), appearance=Appearance(
        material=PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.0, transmission=1.0)))])
    bare = floor_light(api, lit_room(), lights={'emissive': True}, shadows=True)
    glazed = floor_light(api, room + [glass], lights={'emissive': True}, shadows=True)
    assert glazed > 0.7 * bare, (glazed, bare)


def strip(strength, at):
    """A 3 m by 0.3 m glowing strip facing down, as a path."""
    turned = np.identity(4)
    turned[1, 1], turned[1, 2], turned[2, 1], turned[2, 2] = 0.0, 1.0, -1.0, 0.0
    turned[3, :3] = (at, 2.9, 0.0)
    flat = surfaces.panel(3.0, 0.3)
    mesh = PBRMesh(positions=flat.positions, normals=flat.normals, texcoords=flat.texcoords, tangents=flat.tangents, indices=flat.indices)
    return Placed(glowing(mesh, strength), turned)


def test_long_shapes_are_split_only_as_far_as_the_shadow_maps_go():
    """A long shape is lit by several lights; with a budget of shadow maps, by no more than leaves each light a map."""
    strips = [strip(10.0, -1.0), strip(10.0, 1.0)]
    free = glowlights.GlowLights()
    free.update(strips, 1.0, 0)
    assert len(free.group.children) > 4
    held = glowlights.GlowLights()
    held.update(strips, 1.0, 0, budget=4)
    assert len(held.group.children) == 4
    assert sum(lamp.intensity for lamp in held.group.children) == pytest.approx(sum(lamp.intensity for lamp in free.group.children))
    assert held.update(strips, 1.0, 0, budget=0), 'a new budget makes the lights again'
    assert len(held.group.children) == len(free.group.children)


def test_shapes_that_cannot_all_have_a_map_are_split_as_with_no_budget():
    strips = [strip(10.0, float(at)) for at in range(3)]
    free, held = glowlights.GlowLights(), glowlights.GlowLights()
    free.update(strips, 1.0, 0)
    held.update(strips, 1.0, 0, budget=2)
    assert len(held.group.children) == len(free.group.children)


def test_every_light_of_two_glowing_strips_has_a_shadow_map():
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 skipped where none
    from OpenGLContext.testing.scenes import scene_context  # noqa: PLC0415 skipped where none
    room = lit_room()[:-1]
    for at in (-1.0, 1.0):
        room.append(Transform(translation=(at, 2.9, 0.0), rotation=(1.0, 0.0, 0.0, math.pi / 2), children=[
            glowing(strip(10.0, 0.0).shape.geometry, 10.0)]))
    with scene_context(room, size=(48, 48), api='gl', ibl='off', lights={'emissive': True}, shadows=True) as context:
        context.OnDraw(force=1)
        context.OnDraw(force=1)
        flat = renderpass.current_pass()
        lamps = list(flat._glowLights.group.children)
        assert len(flat.shadows.bindings) == len(lamps), (len(flat.shadows.bindings), len(lamps))


@pytest.mark.parametrize('api', APIS)
def test_a_glazing_bar_just_before_a_glowing_panel_does_not_black_out_the_floor(api):
    """A bar 8 cm before the middle of a window's light covers little of it, and the floor keeps most of its light."""
    bar = Transform(translation=(0.0, 2.87, 0.0), children=[Shape(geometry=Box(size=(1.2, 0.005, 0.06)), appearance=Appearance(
        material=PhysicalMaterial(baseColor=WHITE, roughness=0.9)))])
    bare = floor_light(api, lit_room(), lights={'emissive': True}, shadows=True)
    barred = floor_light(api, lit_room() + [bar], lights={'emissive': True}, shadows=True)
    assert barred > 0.8 * bare, (barred, bare)


@pytest.mark.parametrize('api', ['gl', 'vulkan'])
def test_a_wide_face_close_to_a_point_light_shadows_what_is_under_it(api):
    """The bar passes 8 cm under the light while its corners are 60 cm from it: the shadow map's near plane is fitted to the
    nearest of the bar, not of its corners."""
    room = lit_room()
    room[-1] = PointLight(location=(0.0, 2.95, 0.0), color=(1.0, 1.0, 1.0), intensity=4.0, attenuation=(0.0, 0.0, 1.0), radius=20.0)
    bar = Transform(translation=(0.0, 2.87, 0.0), children=[Shape(geometry=Box(size=(1.2, 0.02, 0.6)), appearance=Appearance(
        material=PhysicalMaterial(baseColor=WHITE, roughness=0.9)))])
    bare = floor_light(api, room, shadows=True)
    barred = floor_light(api, room + [bar], shadows=True)
    assert bare > 0.02, bare
    assert barred < 0.2 * bare, (barred, bare)


@pytest.mark.parametrize('api', DEVICE_APIS)
def test_a_shelf_under_a_glowing_panel_darkens_the_floor_as_on_desktop_gl(api):
    """A 1.6 m shelf 1 m under the panel shadows the middle of the floor as much on the device passes as on desktop GL, to a fifth."""
    shelf = Transform(translation=(0.0, 1.0, 0.0), children=[Shape(geometry=Box(size=(1.6, 0.05, 1.6)), appearance=Appearance(
        material=PhysicalMaterial(baseColor=WHITE, roughness=0.9)))])
    room = lit_room() + [shelf]
    room[0] = Viewpoint(position=(0.0, 0.8, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2), fieldOfView=1.0)
    bare = floor_light(api, lit_room()[1:] + [room[0]], lights={'emissive': True}, shadows=True)
    shelved = floor_light(api, room, lights={'emissive': True}, shadows=True)
    gl = floor_light('gl', room, lights={'emissive': True}, shadows=True)
    assert shelved < 0.5 * bare, (shelved, bare)
    assert shelved == pytest.approx(gl, rel=0.2, abs=0.01), (shelved, gl)


@pytest.mark.parametrize('api', DEVICE_APIS)
def test_every_light_of_two_glowing_strips_has_a_shadow_map_on_a_device(api):
    """The strips are split only as far as leaves every light one of the frame's maps."""
    from OpenGLContext.passes import renderpass, webgpushadow  # noqa: PLC0415 skipped where none
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 skipped where none
    available(api)
    room = lit_room()[:-1]
    for at in (-1.0, 1.0):
        room.append(Transform(translation=(at, 2.9, 0.0), rotation=(1.0, 0.0, 0.0, math.pi / 2), children=[
            glowing(strip(10.0, 0.0).shape.geometry, 10.0)]))
    with scene_context(room, size=(48, 48), api=api, ibl='off', lights={'emissive': True}, shadows=True) as context:
        settled_image(context)
        held = renderpass.webgpu_pass(context)
        plan = held.prepare(context).shadows
    assert plan is not None and 4 < len(plan.slots) <= webgpushadow.MAX_SHADOW_LIGHTS
    assert plan.cubes == len(plan.slots)


@pytest.mark.parametrize('api', DEVICE_APIS)
def test_a_still_room_draws_its_lamps_maps_once(api):
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 skipped where none
    from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image  # noqa: PLC0415 skipped where none
    available(api)
    with scene_context(box_room(), size=(48, 48), api=api, ibl='off', lights={'emissive': True}, shadows=True) as context:
        settled_image(context)
        drawn_image(context)
        assert renderpass.webgpu_pass(context).shadow_passes_drawn == 0
