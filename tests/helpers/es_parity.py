"""What more than one test module takes from ``tests/unit/backends/test_es_parity.py``."""

from OpenGLContext.scenegraph import basenodes


def lit(geometry, colour=(0.8, 0.2, 0.1), **material):
    appearance = basenodes.Appearance(
        material=basenodes.Material(diffuseColor=colour, **material))
    return basenodes.Shape(appearance=appearance, geometry=geometry)


def sun():
    return basenodes.DirectionalLight(direction=(-1, -1, -1), intensity=1.0)


def box():
    return [sun(), lit(basenodes.Box(size=(2.5, 2.5, 2.5)))]


def sphere():
    return [sun(), lit(basenodes.Sphere(radius=1.8))]


def cone():
    return [sun(), lit(basenodes.Cone(bottomRadius=1.6, height=3.0))]


def cylinder():
    return [sun(), lit(basenodes.Cylinder(radius=1.5, height=3.0))]


def two_lights():
    return [
        sun(),
        basenodes.PointLight(location=(2, 2, 2), intensity=1.0, color=(0.2, 0.4, 1.0)),
        lit(basenodes.Sphere(radius=1.8), (0.9, 0.9, 0.9), specularColor=(1, 1, 1), shininess=0.6),
    ]


def transparency():
    return [
        sun(),
        lit(basenodes.Box(size=(3, 3, 3)), (0.1, 0.6, 0.2)),
        lit(basenodes.Sphere(radius=1.4), (0.9, 0.1, 0.1), transparency=0.5),
    ]


def textured():
    texture = basenodes.PixelTexture(
        image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    appearance = basenodes.Appearance(material=basenodes.Material(), texture=texture)
    return [sun(), basenodes.Shape(appearance=appearance,
                                   geometry=basenodes.Box(size=(2.5, 2.5, 2.5)))]


def vertex_colours():
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (0, 2, 0)]),
        coordIndex=[0, 1, 2, -1],
        color=basenodes.Color(color=[(1, 0, 0), (0, 1, 0), (0, 0, 1)]),
        colorPerVertex=True, solid=False)
    return [basenodes.Shape(geometry=face)]


def lines():
    geometry = basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
        coordIndex=[0, 1, 2, 3, 0, -1],
        color=basenodes.Color(color=[(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)]),
        colorPerVertex=True)
    return [basenodes.Shape(geometry=geometry)]


def points():
    positions = [(x * 0.5 - 2, y * 0.5 - 2, 0) for x in range(9) for y in range(9)]
    geometry = basenodes.PointSet(
        coord=basenodes.Coordinate(point=positions),
        color=basenodes.Color(color=[(1.0, (i % 9) / 9.0, 0.2) for i in range(81)]))
    return [basenodes.Shape(geometry=geometry)]


def fog():
    return [
        sun(),
        basenodes.Fog(color=(0.6, 0.6, 0.7), fogType='LINEAR', visibilityRange=14),
        lit(basenodes.Box(size=(2.5, 2.5, 2.5))),
    ]


def spot():
    return [
        basenodes.SpotLight(location=(0, 4, 4), direction=(0, -1, -1), cutOffAngle=0.7,
                            beamWidth=0.4, intensity=1.5),
        lit(basenodes.Box(size=(5, 0.4, 5)), (0.7, 0.7, 0.7)),
    ]


def sky():
    return [
        basenodes.Background(
            skyColor=[(0.1, 0.2, 0.7), (0.8, 0.9, 1.0)], skyAngle=[1.4],
            groundColor=[(0.3, 0.2, 0.1), (0.1, 0.1, 0.1)], groundAngle=[1.4]),
        sun(), lit(basenodes.Sphere(radius=1.4)),
    ]


def shadows():
    ground = basenodes.Transform(translation=(0, -1.6, 0), children=[
        lit(basenodes.Box(size=(8, 0.2, 8)), (0.6, 0.6, 0.6))])
    return [
        basenodes.DirectionalLight(direction=(-0.4, -1, -0.5), intensity=1.4),
        ground, lit(basenodes.Sphere(radius=1.2)),
    ]


def pbr_metal():
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    mesh = PBRMesh(
        positions=[(-1.5, -1.5, 0), (1.5, -1.5, 0), (1.5, 1.5, 0), (-1.5, 1.5, 0)],
        normals=[(0, 0, 1)] * 4,
        indices=[0, 1, 2, 0, 2, 3])
    material = PhysicalMaterial(baseColor=(0.9, 0.6, 0.2), metallic=1.0, roughness=0.3)
    return [sun(), basenodes.Shape(
        geometry=mesh, appearance=basenodes.Appearance(material=material))]


def glass():
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    pane = PBRMesh(
        positions=[(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)],
        normals=[(0, 0, 1)] * 4,
        indices=[0, 1, 2, 0, 2, 3])
    material = PhysicalMaterial(
        baseColor=(0.6, 0.8, 1.0), transmission=0.7, roughness=0.05, metallic=0.0)
    return [
        sun(),
        lit(basenodes.Sphere(radius=1.2), (0.9, 0.3, 0.2)),
        basenodes.Transform(translation=(0, 0, 1.5), children=[
            basenodes.Shape(geometry=pane, appearance=basenodes.Appearance(material=material))]),
    ]


def glowing():
    return [sun(), lit(basenodes.Sphere(radius=1.2), (0.2, 0.2, 0.2), emissiveColor=(1.0, 0.9, 0.3))]


def many_spheres():
    return [sun()] + [
        basenodes.Transform(translation=(x - 2.5, y - 1.5, 0), children=[
            lit(basenodes.Sphere(radius=0.4))])
        for x in range(6) for y in range(4)]


def lettering():
    return [basenodes.Shape(
        geometry=basenodes.Text(
            string=['Engine'],
            fontStyle=basenodes.FontStyle(size=1.5, justify=['MIDDLE', 'MIDDLE'])),
        appearance=basenodes.Appearance(
            material=basenodes.Material(diffuseColor=(1, 1, 1))))]


DEFINITIONS = {
    'bloom': {'bloom': True},
    'full image based light': {'ibl': 'full'},
    'order independent transparency': {'orderIndependentTransparency': True},
    'instancing': {'instancing': True},
}

SCENES = {
    'bloom': glowing,
    'full image based light': pbr_metal,
    'pbr metal': pbr_metal,
    'glass': glass,
    'order independent transparency': transparency,
    'instancing': many_spheres,
    'text': lettering,
    'textured': textured,
    'vertex colours': vertex_colours,
    'lines': lines,
    'points': points,
    'fog': fog,
    'spot light': spot,
    'background': sky,
    'shadows': shadows,
    'box': box,
    'sphere': sphere,
    'cone': cone,
    'cylinder': cylinder,
    'two lights': two_lights,
    'transparency': transparency,
}
