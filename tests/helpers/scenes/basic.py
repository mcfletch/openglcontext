"""Lit primitives, the lights over them, and the context settings they are drawn with."""

from OpenGLContext.scenegraph import basenodes


SIZE = (96, 96)


def shadows_every_frame(context):
    """Make the WebGPU pass of ``context`` plan the draws of every shadow map in every frame, whether or not the map holds them already.

    A test that reads the draws of a map from a frame drawn before it has to ask this first: the second frame of a still scene
    keeps its maps and plans no draw.
    """
    context._webgpuPass._shadow_memory.reuse = False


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


def spot():
    return [
        basenodes.SpotLight(location=(0, 4, 4), direction=(0, -1, -1), cutOffAngle=0.7,
                            beamWidth=0.4, intensity=1.5),
        lit(basenodes.Box(size=(5, 0.4, 5)), (0.7, 0.7, 0.7)),
    ]


def headlit():
    return [lit(basenodes.Sphere(radius=1.8), (0.4, 0.7, 0.3))]


def textured():
    texture = basenodes.PixelTexture(
        image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    appearance = basenodes.Appearance(material=basenodes.Material(), texture=texture)
    return [sun(), basenodes.Shape(appearance=appearance,
                                   geometry=basenodes.Box(size=(2.5, 2.5, 2.5)))]


def image_textured():
    import numpy as np
    from PIL import Image

    pattern = np.zeros((4, 4, 3), np.uint8)
    pattern[..., 0] = np.linspace(40, 255, 4, dtype=np.uint8)[None, :]
    pattern[..., 1] = np.linspace(255, 40, 4, dtype=np.uint8)[:, None]
    pattern[::2, ::2, 2] = 220
    picture = Image.fromarray(pattern)
    picture.info['url'] = 'memory:webgpu-parity-pattern'
    texture = basenodes.ImageTexture()
    texture.setImage(picture)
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


def transparency():
    return [
        sun(),
        lit(basenodes.Box(size=(3, 3, 3)), (0.1, 0.6, 0.2)),
        lit(basenodes.Sphere(radius=1.4), (0.9, 0.1, 0.1), transparency=0.5),
    ]


def moved_shapes():
    return [
        sun(),
        basenodes.Transform(translation=(-1.5, 0, 0), rotation=(0, 1, 0, 0.6), children=[
            lit(basenodes.Box(size=(1.6, 1.6, 1.6)), (0.2, 0.7, 0.9))]),
        basenodes.Transform(translation=(1.5, 0.5, -1), scale=(1.0, 2.0, 1.0), children=[
            lit(basenodes.Sphere(radius=0.9), (0.9, 0.8, 0.1))]),
    ]


def sky():
    return [
        basenodes.Background(
            skyColor=[(0.1, 0.2, 0.7), (0.8, 0.9, 1.0)], skyAngle=[1.4],
            groundColor=[(0.3, 0.2, 0.1), (0.1, 0.1, 0.1)], groundAngle=[1.4]),
        sun(), lit(basenodes.Sphere(radius=1.4)),
    ]


def sky_only():
    return [basenodes.Background(skyColor=[(0.9, 0.3, 0.1), (0.1, 0.2, 0.9)], skyAngle=[1.57])]


def linear_fog():
    return [
        sun(),
        basenodes.Fog(color=(0.6, 0.6, 0.7), fogType='LINEAR', visibilityRange=14),
        lit(basenodes.Box(size=(2.5, 2.5, 2.5))),
    ]


def exponential_fog():
    return [
        sun(),
        basenodes.Fog(color=(0.8, 0.5, 0.3), fogType='EXPONENTIAL', visibilityRange=30),
        lit(basenodes.Sphere(radius=1.8)),
    ]


def fog_over_a_sky():
    return [
        basenodes.Background(skyColor=[(0.5, 0.6, 0.8)], groundColor=[(0.2, 0.3, 0.2)]),
        basenodes.Fog(color=(0.7, 0.7, 0.8), fogType='LINEAR', visibilityRange=16),
        sun(),
        basenodes.Transform(translation=(-1.2, 0, 0), children=[lit(basenodes.Box(size=(1.5, 1.5, 1.5)))]),
        basenodes.Transform(translation=(1.2, 0, -3), children=[lit(basenodes.Sphere(radius=1.2))]),
    ]


def coloured_lines():
    geometry = basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
        coordIndex=[0, 1, 2, 3, 0, -1],
        color=basenodes.Color(color=[(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)]),
        colorPerVertex=True)
    return [basenodes.Shape(geometry=geometry)]


def solid_lines():
    geometry = basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, 2, 0), (-2, 2, 0), (2, -2, 0)]),
        coordIndex=[0, 1, -1, 2, 3, -1])
    appearance = basenodes.Appearance(material=basenodes.Material(emissiveColor=(0.9, 0.6, 0.1)))
    return [basenodes.Shape(appearance=appearance, geometry=geometry)]


def coloured_points():
    positions = [(x * 0.5 - 2, y * 0.5 - 2, 0) for x in range(9) for y in range(9)]
    geometry = basenodes.PointSet(
        coord=basenodes.Coordinate(point=positions), size=4.0,
        color=basenodes.Color(color=[(1.0, (i % 9) / 9.0, 0.2) for i in range(81)]))
    return [basenodes.Shape(geometry=geometry)]


def solid_points():
    positions = [(x * 0.7 - 2, y * 0.7 - 2, -x * 0.1) for x in range(7) for y in range(7)]
    geometry = basenodes.PointSet(coord=basenodes.Coordinate(point=positions), size=5.0)
    appearance = basenodes.Appearance(material=basenodes.Material(emissiveColor=(0.2, 0.9, 0.9)))
    return [basenodes.Shape(appearance=appearance, geometry=geometry)]


def lines_in_front_of_a_box():
    geometry = basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-2.5, -2.5, 2), (2.5, 2.5, 2), (-2.5, 2.5, -2), (2.5, -2.5, -2)]),
        coordIndex=[0, 1, -1, 2, 3, -1])
    appearance = basenodes.Appearance(material=basenodes.Material(emissiveColor=(1.0, 1.0, 0.2)))
    return [sun(), lit(basenodes.Box(size=(2.5, 2.5, 2.5))),
            basenodes.Shape(appearance=appearance, geometry=geometry)]


def lettering(strings=('Engine',), colour=(1.0, 1.0, 1.0), **style):
    style.setdefault('justify', ['MIDDLE', 'MIDDLE'])
    return basenodes.Shape(
        geometry=basenodes.Text(string=list(strings), fontStyle=basenodes.FontStyle(**style)),
        appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=colour)))


def text():
    return [lettering(size=1.5)]


def text_in_lines():
    return [sun(), lettering(('one', 'two', 'three'), (1.0, 0.7, 0.2), size=0.9)]


def text_turned_away():
    turned = basenodes.Transform(rotation=(0, 1, 0, 0.9), children=[lettering(size=1.5)])
    return [sun(), turned]


def text_in_front_of_a_box():
    nearer = basenodes.Transform(translation=(0, 0, 2.5), children=[lettering(size=1.2, colour=(0.2, 1.0, 0.4))])
    return [sun(), lit(basenodes.Box(size=(2.5, 2.5, 2.5))), nearer]


def screen_text():
    from OpenGLContext.scenegraph.text.fontstyle3d import ScreenFontStyle

    shape = lettering(('pixels',))
    shape.geometry.fontStyle = ScreenFontStyle(pointSize=14, justify=['MIDDLE', 'MIDDLE'])
    return [shape]


def overlooking():
    """A camera above and in front of the origin, looking down at a floor."""
    return basenodes.Viewpoint(position=(0, 5, 9), orientation=(1, 0, 0, -0.5))


def floor():
    return basenodes.Transform(translation=(0, -1.5, 0), children=[
        lit(basenodes.Box(size=(9, 0.2, 9)), (0.7, 0.7, 0.7))])


def ball(height=0.5):
    return basenodes.Transform(translation=(0, height, 0), children=[lit(basenodes.Sphere(radius=1.0))])


def sun_shadow(**light):
    return [overlooking(), basenodes.DirectionalLight(direction=(-1, -1, -0.6), intensity=1.0, **light),
            floor(), ball()]


def spot_shadow(**light):
    return [overlooking(), basenodes.SpotLight(location=(2, 5, 3), direction=(-0.4, -1, -0.6),
                                               cutOffAngle=0.6, beamWidth=0.4, intensity=2.0, **light),
            floor(), ball()]


def sun_and_spot_shadows():
    return [overlooking(),
            basenodes.DirectionalLight(direction=(-1, -1, -0.6), intensity=0.6),
            basenodes.SpotLight(location=(-3, 5, 3), direction=(0.5, -1, -0.6), cutOffAngle=0.7,
                                beamWidth=0.5, intensity=1.5, color=(0.4, 0.5, 1.0)),
            floor(), ball(), basenodes.Transform(translation=(2.5, -0.5, -1.0), children=[
                lit(basenodes.Box(size=(1.2, 2.0, 1.2)), (0.3, 0.8, 0.3))])]


def sun_shadow_half_dark():
    return sun_shadow(shadowIntensity=0.5)


def sun_without_shadow():
    return sun_shadow(shadows=False)


def metal(colour=(0.9, 0.7, 0.3), roughness=0.3, radius=1.8):
    material = basenodes.PhysicalMaterial(baseColor=colour, metallic=1.0, roughness=roughness)
    return basenodes.Shape(appearance=basenodes.Appearance(material=material),
                           geometry=basenodes.Sphere(radius=radius))


def sky_on_a_sphere():
    return sphere()


def sky_on_a_metal_sphere():
    return [sun(), metal()]


def sky_on_a_rough_metal_sphere():
    return [sun(), metal((0.8, 0.8, 0.9), roughness=0.8)]


def sky_without_lights():
    return [metal(), basenodes.Transform(translation=(3, 0, 0), children=[
        lit(basenodes.Sphere(radius=1.0), (0.2, 0.6, 0.9))])]


def sky_and_two_lights():
    return two_lights()


def glowing(strength=4.0, colour=(1.0, 0.8, 0.3)):
    material = basenodes.PhysicalMaterial(baseColor=(0.2, 0.2, 0.2), emissiveColor=colour,
                                          emissiveStrength=strength)
    return [sun(), basenodes.Shape(appearance=basenodes.Appearance(material=material),
                                   geometry=basenodes.Sphere(radius=1.2))]


def glowing_beside_a_dim_sphere():
    near = basenodes.Transform(translation=(-2.2, 0, 0), children=[lit(basenodes.Sphere(radius=0.9))])
    far = basenodes.Transform(translation=(2.2, 0, 0), children=glowing(8.0, (0.3, 0.6, 1.0))[1:])
    return [sun(), near, far]


def glowing_over_a_sky():
    return [basenodes.Background(skyColor=[(0.1, 0.2, 0.6), (0.7, 0.8, 1.0)], skyAngle=[1.5],
                                 groundColor=[(0.2, 0.15, 0.1), (0.05, 0.05, 0.05)], groundAngle=[1.5])] \
        + glowing()


SCENES = {
    'box': box,
    'sphere': sphere,
    'cone': cone,
    'cylinder': cylinder,
    'two lights': two_lights,
    'spot light': spot,
    'headlight': headlit,
    'textured': textured,
    'image texture': image_textured,
    'vertex colours': vertex_colours,
    'transparency': transparency,
    'moved shapes': moved_shapes,
    'sky and ground': sky,
    'sky alone': sky_only,
    'linear fog': linear_fog,
    'exponential fog': exponential_fog,
    'fog over a sky': fog_over_a_sky,
    'coloured lines': coloured_lines,
    'solid lines': solid_lines,
    'coloured points': coloured_points,
    'solid points': solid_points,
    'lines in front of a box': lines_in_front_of_a_box,
    'text': text,
    'text in lines': text_in_lines,
    'text turned away': text_turned_away,
    'text in front of a box': text_in_front_of_a_box,
    'screen text': screen_text,
    'sun shadow': sun_shadow,
    'spot shadow': spot_shadow,
    'sun and spot shadows': sun_and_spot_shadows,
    'shadow of half intensity': sun_shadow_half_dark,
    'light without a shadow': sun_without_shadow,
    'sun shadow in three cascades': sun_shadow,
    'soft sun shadow': sun_shadow,
    'soft spot shadow': spot_shadow,
    'sun shadow fading with distance': sun_shadow,
    'analytic sky on a sphere': sky_on_a_sphere,
    'analytic sky on a metal sphere': sky_on_a_metal_sphere,
    'analytic sky on a rough metal sphere': sky_on_a_rough_metal_sphere,
    'analytic sky and no lights': sky_without_lights,
    'analytic sky and two lights': sky_and_two_lights,
    'analytic sky at half strength': sky_on_a_metal_sphere,
    'bloom of a glowing sphere': glowing,
    'bloom of two spheres': glowing_beside_a_dim_sphere,
    'bloom of a lit sphere': sphere,
    'bloom at a stronger exposure': glowing,
    'bloom with the hill curve': glowing,
}

#: Definition fields a scene is drawn with, beside the image-based light being off.
DEFINITIONS = {
    'bloom of a glowing sphere': {'bloom': True},
    'bloom of two spheres': {'bloom': True},
    'bloom of a lit sphere': {'bloom': True},
    'bloom at a stronger exposure': {'bloom': True, 'exposure': 2.0},
    'bloom with the hill curve': {'bloom': True, 'toneMapping': 'aces_hill'},
    'analytic sky on a sphere': {'ibl': 'analytic'},
    'analytic sky on a metal sphere': {'ibl': 'analytic'},
    'analytic sky on a rough metal sphere': {'ibl': 'analytic'},
    'analytic sky and no lights': {'ibl': 'analytic'},
    'analytic sky and two lights': {'ibl': 'analytic'},
    'analytic sky at half strength': {'ibl': 'analytic', 'iblIntensity': 0.5},
    'sun shadow in three cascades': {'shadowCascades': 3},
    'soft sun shadow': {'shadowsSoft': True},
    'soft spot shadow': {'shadowsSoft': True},
    'sun shadow fading with distance': {'shadowDistance': 12.0},
    'sphere with a stronger exposure': {'exposure': 2.5},
    'sphere with the hill curve': {'toneMapping': 'aces_hill'},
    'sphere with the neutral curve': {'toneMapping': 'khr_pbr_neutral'},
    'sphere with no curve': {'toneMapping': 'none'},
}
EXTRA_SCENES = {name: sphere for name in DEFINITIONS if name not in SCENES}
