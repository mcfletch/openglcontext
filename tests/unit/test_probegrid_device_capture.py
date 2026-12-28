"""Light-probe grids kept fresh by captures on WebGPU and Vulkan: the grid ``gi.sceneProbeGrid`` lays and a grid of a scene's own."""
import numpy as np
import pytest

from OpenGLContext.passes import probegridbake, renderpass, scenegrid, shadowmath, tonemapping
from OpenGLContext.passes.device import framedraws, staticstore
from OpenGLContext.scenegraph.basenodes import (
    Appearance, Background, Box, DirectionalLight, NavigationInfo, PointLight, Shape, SimpleBackground, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image
from tests.helpers.scene_probe_grid import panel_room
from tests.helpers.webgpu_mesh_pool import triangle
from OpenGLContext.rendersettings import merged

SIZE = (96, 96)


@pytest.fixture(autouse=True)
def captures_at_the_rate_asked(monkeypatch):
    """What a capture costs on a software rasteriser does not set how many a frame takes."""
    monkeypatch.setattr(probegridbake, 'CAPTURE_BUDGET', 1e9)
    monkeypatch.setattr(scenegrid, 'SPACING', 1.0)


@pytest.fixture(params=['webgpu', 'vulkan'])
def api(request, built_at_once):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    return request.param


def walls(api, on, **definition):
    """The mean level of the back wall below the panel once the picture has settled."""
    with scene_context(panel_room(), size=SIZE, api=api, ibl='off', bloom=False, **merged({'gi': {'sceneProbeGrid': on}}, definition)) as context:
        picture = np.asarray(settled_image(context), dtype=float)[..., :3]
        assert context.framesToConverge() == 0
    return picture[40:80, 16:80].mean()


def test_a_room_lit_only_by_a_glowing_panel_is_lit_by_the_scene_grid(api):
    dark, lit = walls(api, False), walls(api, True)
    assert dark < 3.0, dark
    assert lit > 30.0, (dark, lit)


def test_a_scene_grid_asks_for_frames_until_its_light_has_settled(api):
    with scene_context(panel_room(), size=SIZE, api=api, ibl='off', bloom=False, gi={'sceneProbeGrid': True}) as context:
        drawn_image(context)
        assert context.framesToConverge() > 0
        settled_image(context)
        grid = renderpass.device_pass(context).environment.grid
        assert context.framesToConverge() == 0 and grid.captures.waiting == 0
        asked = []
        grid.captures.request = lambda *given: asked.append(given)
        probes = grid.buffers.probes
        drawn_image(context)
    assert not asked and grid.buffers.probes is probes, 'a settled scene captures and uploads nothing'


def test_the_grid_is_off_while_the_bounce_light_is_traced():
    reason = api_unavailable('vulkan')
    if reason:
        pytest.skip(reason)
    with scene_context(panel_room(), size=SIZE, api='vulkan', ibl='off', bloom=False, gi={'method': 'rays', 'sceneProbeGrid': True}) as context:
        drawn_image(context)
        held = renderpass.device_pass(context)
        if not held.screen.traced_gi(context, held.frame_state.device):
            pytest.skip('this device traces no rays')
        assert held.environment.grid.captures.waiting == 0 and not held.environment.grid_paths


def coloured_room():
    """A closed room with a red wall on the left, a green one on the right, a blue floor and a lamp above and behind the middle: no two faces
    of a capture hold the same picture."""

    def slab(at, size, colour):
        material = PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.9)
        return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=Appearance(material=material))])

    white = (0.8, 0.8, 0.8)
    return [
        Viewpoint(position=(0.0, 2.0, 1.9), fieldOfView=1.3), NavigationInfo(headlight=False),
        PointLight(location=(0.6, 3.2, -1.2), intensity=6.0, attenuation=(0.0, 0.0, 1.0)),
        slab((0.0, -0.1, 0.0), (4.4, 0.2, 4.4), (0.1, 0.1, 0.8)), slab((0.0, 4.1, 0.0), (4.4, 0.2, 4.4), white),
        slab((-2.1, 2.0, 0.0), (0.2, 4.0, 4.0), (0.8, 0.1, 0.1)), slab((2.1, 2.0, 0.0), (0.2, 4.0, 4.0), (0.1, 0.8, 0.1)),
        slab((0.0, 2.0, -2.1), (4.0, 4.0, 0.2), white), slab((0.0, 2.0, 2.1), (4.0, 4.0, 0.2), white),
    ]


def captured(api):
    node = LightProbeGrid(center=(0.3, 2.0, -0.2), size=(2.0, 2.0, 2.0), resolution=(2, 2, 2), probesPerFrame=8)
    with scene_context([*coloured_room(), node], size=SIZE, api=api, ibl='off', bloom=False, shadows=False) as context:
        settled_image(context)
    return np.asarray(node.coefficients), np.asarray(node.visibility_tiles)


def test_a_grid_is_captured_as_desktop_gl_captures_it(api):
    """The same scene's probes hold the same light and the same distances on both, face for face."""
    light, seen = captured(api)
    gl_light, gl_seen = captured('gl')
    np.testing.assert_allclose(seen[..., 0], gl_seen[..., 0], rtol=0.03, atol=0.05)
    np.testing.assert_allclose(light, gl_light, rtol=0.08, atol=0.03)


@pytest.mark.parametrize('bloom', [True, False])
@pytest.mark.parametrize('background', [
    lambda: Background(skyColor=[(0.5, 0.5, 0.5)]), lambda: SimpleBackground(color=(0.5, 0.5, 0.5)),
], ids=['Background', 'SimpleBackground'])
@pytest.mark.parametrize('backend', ['gl', 'webgpu', 'vulkan'])
def test_a_probe_holds_the_whole_of_an_even_background_as_linear_light(backend, background, bloom, built_at_once):
    """Every probe of an empty scene holds the background's radiance from every direction."""
    reason = api_unavailable(backend)
    if reason:
        pytest.skip(reason)
    node = LightProbeGrid(center=(0.0, 1.0, 0.0), size=(1.0, 1.0, 1.0), resolution=(2, 2, 2), probesPerFrame=8)
    scene = [Viewpoint(position=(0.0, 1.0, 4.0)), background(), node]
    with scene_context(scene, size=SIZE, api=backend, ibl='off', bloom=bloom) as context:
        settled_image(context)
        shown = tonemapping.display(context, context.getSceneGraph())
    radiance = tonemapping.displayed_to_hdr((0.5, 0.5, 0.5), shown)
    # The first coefficient of radiance L from every direction is L times the square root of 4 pi.
    found = np.asarray(node.coefficients)[..., 0, :]
    np.testing.assert_allclose(found, np.broadcast_to(np.sqrt(4.0 * np.pi) * np.asarray(radiance), found.shape), rtol=0.01)


def hall_behind_the_camera():
    """A closed hall under a sun outside it, the camera near one end looking at the end wall: most of the hall is behind it."""

    def slab(at, size):
        material = PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9)
        return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=Appearance(material=material))])

    return [
        Viewpoint(position=(0.0, 2.0, -0.5), fieldOfView=0.8), NavigationInfo(headlight=False),
        DirectionalLight(direction=(0.2, -1.0, 0.4), intensity=4.0),
        slab((0.0, -0.1, 9.0), (4.4, 0.2, 22.4)), slab((0.0, 4.1, 9.0), (4.4, 0.2, 22.4)),
        slab((-2.1, 2.0, 9.0), (0.2, 4.0, 22.0)), slab((2.1, 2.0, 9.0), (0.2, 4.0, 22.0)),
        slab((0.0, 2.0, -2.1), (4.0, 4.0, 0.2)), slab((0.0, 2.0, 20.1), (4.0, 4.0, 0.2)),
    ]


def test_the_sun_is_shadowed_all_round_a_probe_as_on_desktop_gl(api):
    """The hall is closed, so the sun lights no probe, behind the camera as in front of it."""

    def captured_behind(api):
        node = LightProbeGrid(center=(0.0, 2.0, 15.0), size=(2.0, 2.0, 2.0), resolution=(2, 2, 2), probesPerFrame=8)
        with scene_context([*hall_behind_the_camera(), node], size=SIZE, api=api, ibl='off', bloom=False) as context:
            settled_image(context)
        return np.asarray(node.coefficients)

    np.testing.assert_allclose(captured_behind(api), captured_behind('gl'), rtol=0.1, atol=0.04)


def test_a_shape_at_two_paths_is_captured_by_faces_that_see_one_of_them(api, monkeypatch):
    """A mesh two nodes place is in view of one face of a capture at one path and of another face at the other,
    and the static store holds it for each path whichever a face sees."""
    monkeypatch.setattr(framedraws, 'HOLD_EVERY', 1)
    post = Shape(geometry=triangle(0.0, 0.0), appearance=Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.7, 0.7))))
    posts = [Transform(translation=(x, 0.4, z), children=[post]) for x, z in ((1.5, 0.0), (0.0, 1.5))]
    node = LightProbeGrid(center=(0.0, 1.0, 0.0), size=(0.2, 0.2, 0.2), resolution=(2, 2, 2), probesPerFrame=4)
    at_one_place = []
    plain = staticstore.StaticStore.hold

    def holding(self, shape, *given, **named):
        if shape is post and named.get('at') is None:
            at_one_place.append(shape)
        return plain(self, shape, *given, **named)

    monkeypatch.setattr(staticstore.StaticStore, 'hold', holding)
    with scene_context([*coloured_room(), *posts, node], size=SIZE, api=api, ibl='off', bloom=False) as context:
        settled_image(context)
        assert context.framesToConverge() == 0
    assert not at_one_place
    assert np.asarray(node.coefficients)[:, 0].min() > 0.0


def test_a_captures_cascades_reach_the_farthest_caster_from_any_of_its_points():
    casters = np.array([[0.0, 0.0, -30.0], [4.0, 0.0, 0.0]])
    near, far = shadowmath.capture_depth_range(casters, np.zeros(3), 2.0)
    assert (near, far) == pytest.approx((1.6, 32.0))


def panel_energy(api, **definition):
    """The mean light of a 2 x 2 x 2 grid's probes in the panel room, the constant coefficient of each."""
    node = LightProbeGrid(center=(0.0, 2.0, 0.0), size=(2.0, 2.0, 2.0), resolution=(2, 2, 2), probesPerFrame=8)
    with scene_context([*panel_room(), node], size=SIZE, api=api, ibl='off', bloom=False, shadows=False, **definition) as context:
        settled_image(context)
    return float(np.asarray(node.coefficients)[:, 0].mean())


def test_a_capture_leaves_out_the_glow_of_shapes_with_lights_of_their_own(api):
    """With ``lights.emissive`` the panel lights the room through lamps, and the captures leave its glow out as desktop GL's do."""
    glowing = panel_energy(api)
    assert glowing > 0.05
    lamps, gl = panel_energy(api, lights={'emissive': True}), panel_energy('gl', lights={'emissive': True})
    assert lamps == pytest.approx(gl, rel=0.15), (glowing, lamps, gl)


def test_a_face_of_a_capture_is_planned_with_the_shapes_in_its_view(api, monkeypatch):
    """A cube face sees a quarter turn each way, so a probe in the middle of a room has no face that sees every wall."""
    from OpenGLContext.passes.device.devicepass import DevicePass
    planned = []
    plain = DevicePass.prepare_part

    def counting(self, context, scene, walked, request):
        if request.capturing:
            planned.append(len(walked.shapes))
        return plain(self, context, scene, walked, request)

    monkeypatch.setattr(DevicePass, 'prepare_part', counting)
    node = LightProbeGrid(center=(0.0, 2.0, 0.0), size=(1.0, 1.0, 1.0), resolution=(1, 1, 1), probesPerFrame=1)
    with scene_context([*coloured_room(), node], size=SIZE, api=api, ibl='off', bloom=False) as context:
        # The first frame makes the room's shapes; the probe is captured in the one after it.
        for _ in range(2):
            drawn_image(context)
    assert len(planned) == 6
    assert max(planned) < 6 and min(planned) >= 1, planned
