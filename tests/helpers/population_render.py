"""What more than one test module takes from ``tests/unit/character/test_population_render.py``."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.rigged_figure import figure_document, figure_model, placed_figure


EYE = (0.0, 1.5, 3.0)
SIZE = (160, 120)


def two_figures(near_x=-1.0, far_x=1.0):
    """A figure 4 m from the eye and another 14 m from it, each in its own transform, under a sun."""
    document = figure_document()
    nodes, models = [], []
    for x, z in ((near_x, -1.0), (far_x, -11.0)):
        model = figure_model(document)
        nodes.append(placed_figure(model, x, z))
        models.append(model)
    floor = basenodes.Shape(geometry=basenodes.Box(size=(40.0, 0.1, 40.0)), appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.6, 0.6, 0.6))))
    children = [basenodes.DirectionalLight(direction=(-0.3, -1.0, -0.4), intensity=3.0), floor, basenodes.Viewpoint(position=EYE, orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=0.9), *nodes]
    return children, nodes, models
