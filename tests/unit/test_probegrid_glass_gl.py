"""A transmissive surface is lit by the frame's light-probe grid, as an opaque one is."""
import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image

SIZE = (64, 64)


def dark_room_grid():
    """A grid over the whole scene whose probes hold no light: the inside of a closed, unlit room."""
    grid = LightProbeGrid(size=(20.0, 20.0, 20.0), resolution=(2, 2, 2), probesPerFrame=0)
    grid.set_probes(np.zeros((8, 9, 3), 'f4'))
    return grid


def pane():
    """Glass across the view, of a high index so that it reflects a quarter of what it faces."""
    material = PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), transmission=1.0, roughness=0.3, metallic=0.0, ior=3.0)
    return basenodes.Shape(geometry=basenodes.Box(size=(20.0, 20.0, 0.1)), appearance=basenodes.Appearance(material=material))


def test_glass_reflects_what_the_grid_says_is_there(scene_context):
    def middle(*grid):
        children = [basenodes.NavigationInfo(headlight=False), basenodes.SimpleBackground(color=(0.0, 0.0, 0.0)), pane(), *grid]
        # Full transmission by name: a CPU rasteriser's default is the blended pane, which reflects a twelfth as much.
        environment = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_TRANSMISSION': 'full'}
        with scene_context(children, size=SIZE, environment=environment) as context:
            for _ in range(3):
                picture = drawn_image(context)
        return int(picture[24:40, 24:40].max())

    assert middle() > 40, 'the pane reflects no environment, so the scene shows nothing'
    assert middle(dark_room_grid()) < 10
