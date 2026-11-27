"""A context lighting a shape from a LightProbeGrid (GL): the grid's light reaches the lit pass, and the option turns it off."""
import numpy as np
import pytest

from OpenGLContext.passes import probegrid
from OpenGLContext.scenegraph.basenodes import Appearance, Shape, Sphere
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = (64, 64)


def terracotta():
    """A fired-clay surface: a warm base colour, no metal, a rough finish."""
    return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.45, 0.28), metallic=0.0, roughness=0.8))


def grid(colour, **named):
    """A 2 by 2 by 2 box of probes around the origin, every probe lit by ``colour`` from everywhere."""
    node = LightProbeGrid(center=(0, 0, 0), size=(8, 8, 8), resolution=(2, 2, 2), **named)
    stored = np.zeros((8, 9, 3), 'f4')
    stored[:, 0] = np.asarray(colour) * probegrid.DC_SCALE
    node.set_probes(stored)
    return node


def drawn(*nodes, **definition):
    children = [Shape(appearance=terracotta(), geometry=Sphere(radius=1.5)), *nodes]
    with scene_context(children, size=SIZE, **definition) as context:
        return drawn_image(context).astype('d')


def centre(image):
    return image[28:36, 28:36].reshape(-1, 3).mean(axis=0)


def test_a_shape_inside_a_grid_is_lit_by_it():
    plain = centre(drawn())
    red = centre(drawn(grid((4.0, 0.0, 0.0))))
    blue = centre(drawn(grid((0.0, 0.0, 4.0))))
    assert red[0] > plain[0] + 20 and red[2] < plain[2]
    assert blue[2] > blue[0]
    assert red[0] > red[2] + 40


def test_the_option_off_leaves_the_environment_light():
    plain = centre(drawn())
    off = centre(drawn(grid((4.0, 0.0, 0.0)), probeGrid=False))
    assert off == pytest.approx(plain, abs=1.0)


def test_a_grid_with_no_data_changes_nothing():
    plain = centre(drawn())
    empty = centre(drawn(LightProbeGrid(size=(8, 8, 8), resolution=(2, 2, 2))))
    assert empty == pytest.approx(plain, abs=1.0)


def test_intensity_scales_the_grid_light():
    dim = centre(drawn(grid((2.0, 2.0, 2.0), intensity=0.25)))
    bright = centre(drawn(grid((2.0, 2.0, 2.0), intensity=1.0)))
    assert bright.sum() > dim.sum() + 30


def test_a_grid_the_shape_is_far_outside_of_changes_nothing():
    plain = centre(drawn())
    far = grid((4.0, 0.0, 0.0))
    far.center = (60.0, 0.0, 0.0)
    assert centre(drawn(far)) == pytest.approx(plain, abs=1.0)


def test_updating_probes_is_seen_by_the_next_frame():
    node = grid((0.0, 0.0, 4.0))
    children = [Shape(appearance=terracotta(), geometry=Sphere(radius=1.5)), node]
    with scene_context(children, size=SIZE) as context:
        before = centre(drawn_image(context).astype('d'))
        red = np.zeros((8, 9, 3), 'f4')
        red[:, 0, 0] = 4.0 * probegrid.DC_SCALE
        node.update_probes(range(8), red)
        after = centre(drawn_image(context).astype('d'))
    assert before[2] > before[0] and after[0] > after[2] + 40


def test_visibility_records_reach_the_shader():
    """Every probe sees a wall a few centimetres off, so a receiver is hidden from all of them: the blend falls back to position."""
    node = grid((0.0, 4.0, 0.0))
    near = np.zeros((8, 8, 8, 2), 'f4')
    near[..., 0], near[..., 1] = 0.05, 0.0025
    node.set_probes(node.coefficients, near)
    with scene_context([Shape(appearance=terracotta(), geometry=Sphere(radius=1.5)), node], size=SIZE) as context:
        found = centre(drawn_image(context).astype('d'))
    assert found[1] > found[0] and found[1] > found[2]
