"""Baking a LightProbeGrid from a room drawn through a context (GL), and keeping probes fresh as frames are drawn.

The room is brick on one side, green plaster on the other, an oak floor and a stucco ceiling and ends, lit by a lamp.
"""
import numpy as np
import pytest

from OpenGLContext.passes import probegrid, probegridbake
from OpenGLContext.scenegraph.basenodes import Appearance, Box, PointLight, Shape, Transform
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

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
        request = flat.requestMirrorProbe((0.0, 0.0, 0.0), SIZE, depth=True)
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
        for _ in range(14):
            drawn_image(context)
            history.append(node.filled)
        assert not history[0] and history[-1]
        assert node.coefficients[:, 0].min() > 0.2
        version = node.version
        for _ in range(4):
            drawn_image(context)
        assert node.version > version


def test_a_grid_with_no_rate_is_not_captured():
    node = grid()
    with scene_context(room() + [node], size=(48, 48)) as context:
        for _ in range(6):
            drawn_image(context)
    assert not node.filled
