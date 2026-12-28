"""What more than one test module takes from ``tests/unit/passes/test_lazy_shadows.py``."""

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def scene(lights=None):
    floor = basenodes.Transform(translation=(0, -1, 0), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(12, 0.1, 12)),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8))))])
    caster = basenodes.Transform(translation=(0, 0.5, 0), children=[basenodes.Shape(
        geometry=basenodes.Sphere(radius=0.8),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.3, 0.2), metallic=0.3, roughness=0.4)))])
    leaf = basenodes.Transform(translation=(2.2, 0.0, 0.5), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(1.0, 1.0, 0.1)),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.7, 0.2), diffuseTransmission=0.6)))])
    sun = basenodes.DirectionalLight(direction=(1, -1, -0.3), intensity=1.5, shadows=True)
    lamp = basenodes.SpotLight(location=(-3, 3, 2), direction=(0.6, -0.8, -0.5), intensity=40.0, shadows=True,
                               beamWidth=0.6, cutOffAngle=0.9)
    bulb = basenodes.PointLight(location=(1.5, 2.5, 2.0), intensity=60.0, shadows=True)
    eye = basenodes.Viewpoint(position=(0, 6, 7), orientation=(1, 0, 0, -0.7))
    chosen = {'sun and spot': [sun, lamp], 'point': [bulb], 'all': [sun, lamp, bulb]}[lights or 'sun and spot']
    return [eye, basenodes.NavigationInfo(headlight=False), *chosen, floor, caster, leaf]
