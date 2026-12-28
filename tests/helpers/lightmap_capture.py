"""What more than one test module takes from ``tests/unit/passes/test_lightmap_capture.py``."""

from OpenGLContext.scenegraph import basenodes


def lamp_at(position, radius=0.4):
    material = basenodes.Material(emissiveColor=(1.0, 1.0, 1.0), diffuseColor=(0.0, 0.0, 0.0))
    return basenodes.Transform(translation=position, children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=material), geometry=basenodes.Sphere(radius=radius))])
