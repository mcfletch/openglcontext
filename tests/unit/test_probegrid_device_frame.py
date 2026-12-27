"""A WebGPU or Vulkan context lighting a shape from a LightProbeGrid: the cases of ``test_probegrid_frame.py`` (GL)."""
import numpy as np
import pytest

from OpenGLContext.passes import probegrid
from OpenGLContext.scenegraph.basenodes import Shape, Sphere
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_probegrid_frame import SIZE, centre, copper, grid, terracotta


@pytest.fixture(params=['webgpu', 'vulkan'])
def api(request, built_at_once):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    return request.param


def drawn(api, *nodes, appearance=terracotta, frames=1, **definition):
    children = [Shape(appearance=appearance(), geometry=Sphere(radius=1.5)), *nodes]
    with scene_context(children, size=SIZE, api=api, **definition) as context:
        for _ in range(frames - 1):
            drawn_image(context)
        return centre(drawn_image(context).astype('d'))


def test_a_shape_inside_a_grid_is_lit_by_it(api):
    plain = drawn(api)
    red = drawn(api, grid((4.0, 0.0, 0.0)))
    blue = drawn(api, grid((0.0, 0.0, 4.0)))
    assert red[0] > plain[0] + 20 and red[2] < plain[2]
    assert blue[2] > blue[0]
    assert red[0] > red[2] + 40


def test_the_option_off_leaves_the_environment_light(api):
    assert drawn(api, grid((4.0, 0.0, 0.0)), gi={'probeGrid': False}) == pytest.approx(drawn(api), abs=1.0)


def test_a_grid_with_no_data_changes_nothing(api):
    empty = LightProbeGrid(size=(8, 8, 8), resolution=(2, 2, 2))
    assert drawn(api, empty) == pytest.approx(drawn(api), abs=1.0)


def test_intensity_scales_the_grid_light(api):
    dim = drawn(api, grid((2.0, 2.0, 2.0), intensity=0.25))
    bright = drawn(api, grid((2.0, 2.0, 2.0), intensity=1.0))
    assert bright.sum() > dim.sum() + 30


def test_a_grid_the_shape_is_far_outside_of_changes_nothing(api):
    far = grid((4.0, 0.0, 0.0))
    far.center = (60.0, 0.0, 0.0)
    assert drawn(api, far) == pytest.approx(drawn(api), abs=1.0)


def test_updating_probes_is_seen_by_the_next_frame(api):
    node = grid((0.0, 0.0, 4.0))
    children = [Shape(appearance=terracotta(), geometry=Sphere(radius=1.5)), node]
    with scene_context(children, size=SIZE, api=api) as context:
        before = centre(drawn_image(context).astype('d'))
        red = np.zeros((8, 9, 3), 'f4')
        red[:, 0, 0] = 4.0 * probegrid.DC_SCALE
        node.update_probes(range(8), red)
        after = centre(drawn_image(context).astype('d'))
    assert before[2] > before[0] and after[0] > after[2] + 40


def test_visibility_records_reach_the_shader(api):
    """Every probe sees a wall a few centimetres off, so a receiver is hidden from all of them: the blend falls back to position."""
    node = grid((0.0, 4.0, 0.0))
    near = np.zeros((8, 8, 8, 2), 'f4')
    near[..., 0], near[..., 1] = 0.05, 0.0025
    node.set_probes(node.coefficients, near)
    found = drawn(api, node)
    assert found[1] > found[0] and found[1] > found[2]


def test_a_dark_grid_dims_the_environments_reflection_and_a_bright_one_leaves_it(api):
    plain = drawn(api, appearance=copper)
    dark = drawn(api, grid((0.02, 0.02, 0.02)), appearance=copper)
    bright = drawn(api, grid((8.0, 8.0, 8.0)), appearance=copper)
    assert plain.sum() > 150
    assert dark.sum() < 0.6 * plain.sum()
    assert bright == pytest.approx(plain, abs=3.0)


def test_the_tetrahedral_mode_lights_a_shape_as_the_trilinear_one_does_over_a_constant_grid(api):
    trilinear = drawn(api, grid((2.0, 1.0, 0.5)))
    tetrahedral = drawn(api, grid((2.0, 1.0, 0.5), interpolation='TETRAHEDRAL'))
    assert tetrahedral == pytest.approx(trilinear, abs=2.0)


def test_the_grid_lights_a_shape_as_it_does_on_desktop_gl(api):
    node = grid((2.0, 1.0, 0.5))
    assert drawn(api, node) == pytest.approx(drawn('gl', node), abs=4.0)
