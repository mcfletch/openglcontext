"""Baking a LightProbeGrid from a room drawn through a context (GL), and keeping probes fresh as frames are drawn.

The room is brick on one side, green plaster on the other, an oak floor and a stucco ceiling and ends, lit by a lamp.
"""
import numpy as np
import pytest

from OpenGLContext.passes import probegrid, probegridbake
from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, PointLight, Shape, Transform
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

# desktop GL is what this module reads and counts
pytestmark = pytest.mark.usefixtures('desktop_gl')

#: Probe capture faces: small enough for a software rasteriser.
SIZE = 24

BRICK, PLASTER, OAK, STUCCO = (0.62, 0.2, 0.14), (0.25, 0.55, 0.3), (0.5, 0.33, 0.17), (0.75, 0.72, 0.65)


def wall(position, size, colour):
    return Transform(translation=position, children=[Shape(
        appearance=Appearance(material=PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.8)),
        geometry=Box(size=size))])


def room():
    """A 6 metre cube whose inner faces are at plus and minus 3 on each axis."""
    return [
        wall((-3.5, 0, 0), (1, 6, 8), BRICK), wall((3.5, 0, 0), (1, 6, 8), PLASTER),
        wall((0, -3.5, 0), (8, 1, 8), OAK), wall((0, 3.5, 0), (8, 1, 8), STUCCO),
        wall((0, 0, -3.5), (8, 6, 1), STUCCO), wall((0, 0, 3.5), (8, 6, 1), STUCCO),
        PointLight(location=(0, 2.0, 0), intensity=2.0, radius=20),
    ]


def grid(**named):
    return LightProbeGrid(center=(0, 0, 0), size=(4, 2, 4), resolution=(2, 2, 2), **named)


@pytest.fixture(scope='module')
def baked():
    node = grid()
    ticks = []
    with scene_context(room() + [node], size=(48, 48)) as context:
        result = probegridbake.bake_probe_grid(context, node, size=SIZE, bounces=1, frames_before=0,
                                               progress=lambda done, total: ticks.append((done, total)))
    return node, result, ticks


def test_a_bake_fills_the_node_with_finite_light_and_a_record_for_every_probe(baked):
    node, result, ticks = baked
    assert node.filled and node.visibility_tiles is not None
    assert result.coefficients.shape == (8, 9, 3) and result.tiles.shape == (8, 8, 8, 2)
    assert np.isfinite(node.coefficients).all() and np.isfinite(node.tiles).all()
    assert node.coefficients[:, 0].min() > 0.2
    assert ticks == [(i, 8) for i in range(1, 9)]


def test_a_probes_record_holds_the_distance_to_the_wall_each_way(baked):
    node, _result, _ticks = baked
    tile = node.visibility_tiles[node.layout.index(0, 0, 0)]       # at (-2, -1, -2)
    toward = lambda *axis: probegrid.visibility_lookup(tile, np.array([axis], 'd'))[0, 0]   # noqa: E731 reads best as a lookup
    assert toward(-1.0, 0.0, 0.0) == pytest.approx(1.0, rel=0.25)    # the brick wall
    assert toward(1.0, 0.0, 0.0) == pytest.approx(5.0, rel=0.25)     # the plaster wall
    assert toward(0.0, -1.0, 0.0) == pytest.approx(2.0, rel=0.25)    # the oak floor


def test_light_off_the_brick_wall_is_redder_than_light_off_the_plaster_wall(baked):
    node, _result, _ticks = baked
    brick_side = probegrid.evaluate(node.coefficients[node.layout.index(0, 0, 0)], np.array([[-1.0, 0.0, 0.0]]))[0]
    plaster_side = probegrid.evaluate(node.coefficients[node.layout.index(1, 0, 0)], np.array([[1.0, 0.0, 0.0]]))[0]
    assert brick_side[0] / brick_side[1] > plaster_side[0] / plaster_side[1] + 0.3


def test_the_grid_between_probes_matches_a_capture_made_at_that_point(baked):
    """The per-position reference: the room's middle, between all eight probes, captured on its own."""
    node, _result, _ticks = baked
    reference = grid()
    with scene_context(room(), size=(48, 48)) as context:
        context.OnDraw(force=1)
        from OpenGLContext.passes import renderpass
        flat = renderpass.current_pass()
        context.platform.setPosition((0.0, 0.0, 0.0))
        context.OnDraw(force=1)
        request = flat.zoneStage.requestMirrorProbe((0.0, 0.0, 0.0), SIZE, depth=True)
        for _ in range(6):
            context.OnDraw(force=1)
            if request.settled:
                break
    assert request.faces is not None
    coefficients, _tile = probegrid.bake_capture(request.faces, np.ones(request.faces.shape[:3]))
    normals = np.array([[1.0, 0, 0], [-1.0, 0, 0], [0, 1.0, 0], [0, -1.0, 0], [0, 0, 1.0], [0, 0, -1.0]])
    truth = probegrid.evaluate(coefficients, normals)
    found = probegrid.sample_irradiance(node.layout, node.coefficients, None, np.zeros((6, 3)), normals, bias=0.0)
    assert reference.counts == node.counts
    assert np.abs(found - truth).max() < 0.2 * truth.max()
    assert found.mean() == pytest.approx(truth.mean(), rel=0.15)


def test_a_second_bounce_changes_what_the_probes_hold():
    node = grid()
    with scene_context(room() + [node], size=(48, 48)) as context:
        first = probegridbake.bake_probe_grid(context, node, size=SIZE, bounces=1, frames_before=0)
        once = first.coefficients.copy()
        second = probegridbake.bake_probe_grid(context, node, size=SIZE, bounces=2, frames_before=0)
    assert second.bounces == 2
    assert np.isfinite(second.coefficients).all()
    assert np.abs(second.coefficients[:, 0] - once[:, 0]).max() > 0.01


def test_a_context_that_draws_no_capturing_pass_is_refused():
    class Plain:
        def OnDraw(self, force=0):
            return None
    with pytest.raises(RuntimeError):
        probegridbake.bake_probe_grid(Plain(), grid())


def test_a_grid_kept_fresh_fills_itself_a_few_probes_a_frame():
    node = grid(probesPerFrame=2)
    with scene_context(room() + [node], size=(48, 48)) as context:
        history = []
        for _ in range(8):
            drawn_image(context)
            history.append(node.filled)
        assert not history[0] and history[-1]
        assert node.coefficients[:, 0].min() > 0.2
        version = node.version
        drawn_image(context)
        assert node.version > version


def test_a_grid_that_has_settled_in_a_still_room_captures_one_probe_in_a_while_and_a_moved_lamp_starts_it_again():
    node = grid(probesPerFrame=2)
    lamp = PointLight(location=(0, 2.0, 0), intensity=2.0, radius=20)
    with scene_context(room()[:-1] + [lamp, node], size=(48, 48)) as context:
        for _ in range(40):
            drawn_image(context)
        assert context.framesToConverge() == 0
        version = node.version
        for _ in range(probegridbake.REFRESH_FRAMES * 2):
            drawn_image(context)
        assert node.version - version <= 2
        lamp.location = (1.0, 2.0, 0.0)
        version = node.version
        for _ in range(5):
            drawn_image(context)
        assert node.version - version >= 4
        assert context.framesToConverge() > 0


def test_the_probes_of_a_frame_share_one_fit_of_the_suns_shadows(monkeypatch):
    """A frame capturing several probes draws the sun's cascades about them once, and its own cascades back once."""
    from OpenGLContext.passes._flat import FlatPass  # noqa: PLC0415 GL
    from OpenGLContext.scenegraph.basenodes import DirectionalLight  # noqa: PLC0415 GL
    drawn = []
    shadows = FlatPass.renderFrameShadows

    def counted(self, *args, **named):
        drawn.append('fitted' if self._shadow_fit is not None else 'frame')
        return shadows(self, *args, **named)

    monkeypatch.setattr(FlatPass, 'renderFrameShadows', counted)
    node = grid(probesPerFrame=4)
    with scene_context(room() + [DirectionalLight(direction=(0.3, -1.0, 0.2)), node], size=(48, 48)) as context:
        drawn_image(context)
        drawn.clear()
        drawn_image(context)
    assert drawn.count('fitted') == 1, drawn


def test_frames_capturing_a_grids_probes_leave_the_frames_own_shadow_maps_as_they_are():
    """The captures' cascades are drawn into a depth array of their own, so the frame's hold while the camera and the casters do."""
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 GL
    from OpenGLContext.scenegraph.basenodes import DirectionalLight  # noqa: PLC0415 GL
    node = grid(probesPerFrame=2)
    sun = DirectionalLight(direction=(0.3, -1.0, 0.2), shadows=True)
    with scene_context(room() + [sun, node], size=(48, 48), shadows=True) as context:
        for _ in range(6):
            context.OnDraw(force=1)
        assert node.filled
        flat = renderpass.current_pass()
        drawn = []
        real = flat.shadows._renderDepth
        flat.shadows._renderDepth = lambda *args, **named: drawn.append(flat._shadow_fit is None) or real(*args, **named)
        version = node.version
        for _ in range(3):
            context.OnDraw(force=1)
        del flat.shadows._renderDepth
    assert node.version > version
    assert drawn.count(False) >= 3
    assert drawn.count(True) == 0


def test_a_grid_with_no_rate_is_not_captured():
    node = grid()
    with scene_context(room() + [node], size=(48, 48)) as context:
        for _ in range(6):
            drawn_image(context)
    assert not node.filled


def basenodes_emissive_wall(half):
    """The -x wall of a box of half side ``half`` about (0, 2, 0), radiance 1 and no reflectance, a slab 1 m thick behind its face."""
    material = PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), emissiveColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=1.0)
    return Transform(translation=(-half - 0.5, 2.0, 0.0), children=[Shape(
        appearance=Appearance(material=material), geometry=Box(size=(1, 2 * half + 1, 2 * half + 1)))])


def test_the_first_bounce_of_a_grid_holds_the_light_of_an_emissive_wall():
    """A probe at the middle of a closed box whose -x wall emits radiance 1 holds E / pi toward the wall equal to that wall's form factor from the probe."""
    half = 2.0
    emitter = basenodes_emissive_wall(half)
    others = [wall(position, size, (0.7, 0.7, 0.7)) for position, size in (
        ((half + 0.5, 2.0, 0.0), (1, 2 * half + 1, 2 * half + 1)), ((0.0, 2.0 - half - 0.5, 0.0), (2 * half + 1, 1, 2 * half + 1)),
        ((0.0, 2.0 + half + 0.5, 0.0), (2 * half + 1, 1, 2 * half + 1)), ((0.0, 2.0, half + 0.5), (2 * half + 1, 2 * half + 1, 1)),
        ((0.0, 2.0, -half - 0.5), (2 * half + 1, 2 * half + 1, 1)))]
    grid = LightProbeGrid(center=(0.0, 2.0, 0.0), size=(1.0, 1.0, 1.0), resolution=(3, 3, 3))
    environment = {'OPENGLCONTEXT_IBL': 'off', 'OPENGLCONTEXT_TONE_MAPPING': 'none', 'OPENGLCONTEXT_EXPOSURE': '1.0'}
    with scene_context([NavigationInfo(headlight=False, type=['NONE']), emitter, *others, grid], size=(64, 64), environment=environment) as context:
        baked = probegridbake.bake_probe_grid(context, grid, size=32, bounces=1, frames_before=0)
    held = probegrid.evaluate(baked.coefficients[13], np.array([-1.0, 0.0, 0.0])).mean()
    s = (np.arange(200) + 0.5) / 200 * 2 * half - half
    y, z = np.meshgrid(s, s)
    r2 = half ** 2 + y ** 2 + z ** 2
    form_factor = (half * half / (np.pi * r2 ** 2) * (2 * half / 200) ** 2).sum()
    assert held == pytest.approx(form_factor, rel=0.03)


def test_a_probe_inside_a_wall_is_not_captured_and_lights_nothing():
    """The outer probes stand inside the brick and plaster walls, whose captures would see the world behind them."""
    node = LightProbeGrid(center=(0, 0, 0), size=(7, 2, 4), resolution=(3, 2, 2))
    with scene_context(room() + [node], size=(48, 48)) as context:
        result = probegridbake.bake_probe_grid(context, node, size=SIZE, bounces=1, frames_before=0)
    inside = np.abs(node.layout.positions()[:, 0]) > 3.0
    assert inside.sum() == 8
    assert result.buried.tolist() == inside.tolist()
    assert np.all(node.tiles[inside] == 0.0)
    assert np.all(node.tiles[~inside][..., 0].max(axis=(1, 2)) > 1.0)


def test_a_world_that_streams_in_is_brought_to_the_grid_before_probes_are_judged_buried():
    """A streamed world shows a coarse solid where the camera is not, and a probe inside it is not buried."""
    node = grid()
    stand_in = Transform(children=[Shape(appearance=Appearance(material=PhysicalMaterial()),
                                         geometry=Box(size=(5, 4, 5)))])
    seen = []

    def stream(point):
        seen.append(point)
        stand_in.children = []

    with scene_context(room() + [stand_in, node], size=(48, 48)) as context:
        result = probegridbake.bake_probe_grid(context, node, size=SIZE, bounces=1, frames_before=0,
                                               before_frame=stream)
    assert not result.buried.any()
    assert node.coefficients[:, 0].min() > 0.2
    assert seen[0] == pytest.approx((0.0, 0.0, 0.0))


def _captured(context, flat, centres, batch):
    """The requests for ``centres``, each wanting depth, served ``batch`` to a frame."""
    flat.captureBatch = batch
    requests = [flat.zoneStage.requestMirrorProbe(centre, SIZE, depth=True) for centre in centres]
    for _ in range(2 * len(centres)):
        context.OnDraw(force=1)
        if all(request.settled for request in requests):
            break
    flat.captureBatch = 1
    return requests


def test_probes_that_want_depth_are_drawn_together_and_agree_with_one_at_a_time(monkeypatch):
    """A frame's probe captures are drawn many faces to a walk of the scene, their depth read from the same tiles."""
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 GL
    from OpenGLContext.passes.glzones import Zones  # noqa: PLC0415 GL
    centres = [(-1.0, -1.0, -1.0), (1.0, 0.5, 1.0), (0.0, 1.0, -2.0)]
    with scene_context(room(), size=(48, 48)) as context:
        context.OnDraw(force=1)
        flat = renderpass.current_pass()
        if flat.settleMultiview() not in ('geometry', 'vertex') or flat.layered:
            pytest.skip('this driver draws no shared submission across views')
        alone = _captured(context, flat, centres, batch=1)
        walks = []
        one_at_a_time = Zones._drawCubeFaces

        def counted(self, *args, **named):
            walks.append(args[1])
            return one_at_a_time(self, *args, **named)

        monkeypatch.setattr(Zones, '_drawCubeFaces', counted)
        together = _captured(context, flat, centres, batch=len(centres))
    assert walks == []
    for single, shared in zip(alone, together):
        assert shared.faces is not None and shared.depth is not None and not shared.failed
        assert (shared.depth.near, shared.depth.far) == (single.depth.near, single.depth.far)
        assert shared.depth.stacked().shape == (6, SIZE, SIZE)
        np.testing.assert_allclose(shared.depth.stacked(), single.depth.stacked(), atol=1e-3)
        # The walls meet along lines where two surfaces are at one depth, and which of them a texel there
        # shows follows the order of the draws, which a shared submission changes: a line of a face at most.
        apart = np.abs(shared.faces - single.faces).max(axis=-1) > 0.02 * float(single.faces.max())
        assert apart.sum(axis=(1, 2)).max() <= SIZE, apart.sum(axis=(1, 2))
        assert np.median(np.abs(shared.faces - single.faces)) < 1e-3


def test_probes_drawn_together_take_the_light_of_the_grid_they_are_in():
    """A shared draw is made with programs holding every part, so a filled grid lights it as it lights a draw alone."""
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 GL
    centres = [(-1.0, -1.0, -1.0), (1.0, 0.5, 1.0), (0.0, 1.0, -2.0)]
    node = grid()
    with scene_context(room() + [node], size=(48, 48)) as context:
        probegridbake.bake_probe_grid(context, node, size=SIZE, bounces=1, frames_before=0)
        context.OnDraw(force=1)
        flat = renderpass.current_pass()
        if flat.settleMultiview() not in ('geometry', 'vertex') or flat.layered:
            pytest.skip('this driver draws no shared submission across views')
        alone = _captured(context, flat, centres, batch=1)
        together = _captured(context, flat, centres, batch=len(centres))
    for single, shared in zip(alone, together):
        assert shared.faces.mean() == pytest.approx(single.faces.mean(), rel=0.02)
        assert np.median(np.abs(shared.faces - single.faces)) < 1e-3


def test_a_frame_that_captures_a_probe_draws_the_shadow_maps_once_for_the_capture_and_once_for_itself():
    """The capture's maps are drawn about the probe before the frame's own, which are then drawn once."""
    from OpenGLContext.passes import renderpass
    from OpenGLContext.scenegraph.basenodes import DirectionalLight
    with scene_context(room() + [DirectionalLight(direction=(0.3, -1.0, 0.2), shadows=True)], size=(48, 48), shadows=True) as context:
        context.OnDraw(force=1)
        flat = renderpass.current_pass()
        drawn = []
        real = flat.renderFrameShadows
        flat.renderFrameShadows = lambda *args, **named: drawn.append(1) or real(*args, **named)
        context.OnDraw(force=1)
        alone = len(drawn)
        drawn.clear()
        request = flat.zoneStage.requestMirrorProbe((0.0, 0.0, 0.0), SIZE)
        context.OnDraw(force=1)
        del flat.renderFrameShadows
    assert request.settled
    assert alone == 1
    assert len(drawn) == 2
