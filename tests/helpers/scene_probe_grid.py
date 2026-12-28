"""What more than one test module takes from ``tests/unit/passes/test_scene_probe_grid.py``."""

from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def panel_room(more=(), glow=4.0):
    """A closed room of 4 m with a glowing panel on its ceiling, ``glow`` its strength, and no light: the walls are lit by the panel alone."""

    def slab(at, size, emissive=(0.0, 0.0, 0.0)):
        material = PhysicalMaterial(baseColor=(0.7, 0.7, 0.7), metallic=0.0, roughness=0.9, emissiveColor=emissive, emissiveStrength=glow)
        return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=Appearance(material=material))])

    return [
        Viewpoint(position=(0.0, 2.0, 1.9), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=1.3),
        NavigationInfo(headlight=False),
        slab((0.0, -0.1, 0.0), (4.4, 0.2, 4.4)), slab((0.0, 4.1, 0.0), (4.4, 0.2, 4.4)),
        slab((-2.1, 2.0, 0.0), (0.2, 4.0, 4.0)), slab((2.1, 2.0, 0.0), (0.2, 4.0, 4.0)),
        slab((0.0, 2.0, -2.1), (4.0, 4.0, 0.2)), slab((0.0, 2.0, 2.1), (4.0, 4.0, 0.2)),
        slab((0.0, 3.98, 0.0), (1.0, 0.04, 1.0), emissive=(1.0, 1.0, 1.0)),
        *more,
    ]
