"""Scenes the WebGPU parity tests draw on both desktop GL and WebGPU."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh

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


# --- Material maps -------------------------------------------------------------

def picture_texture(rows, **fields):
    """An ImageDataTexture of ``rows``, an ``(h, w, 3)`` or ``(h, w, 4)`` uint8 array, top row first."""
    import numpy as np
    from PIL import Image

    from OpenGLContext.scenegraph.imagedata import ImageDataTexture

    return ImageDataTexture(image=Image.fromarray(np.asarray(rows, dtype=np.uint8)), **fields)


def grid(size):
    import numpy as np

    return np.mgrid[0:size, 0:size]


def weave(size=16, **fields):
    """Base colour: a coloured checker whose cells shade from red to green."""
    import numpy as np

    y, x = grid(size)
    rows = np.zeros((size, size, 3), np.uint8)
    cell = ((x // 4 + y // 4) % 2) == 0
    rows[..., 0] = np.where(cell, 230, 40)
    rows[..., 1] = (x * 255 // (size - 1)).astype(np.uint8)
    rows[..., 2] = np.where(cell, 60, 200)
    return picture_texture(rows, **fields)


def roughness_and_metal(size=16, **fields):
    """Metallic-roughness: roughness in green runs down the rows, metal in blue is a checker."""
    import numpy as np

    y, x = grid(size)
    rows = np.zeros((size, size, 3), np.uint8)
    rows[..., 1] = 40 + (y * 215 // (size - 1))
    rows[..., 2] = np.where(((x // 4 + y // 4) % 2) == 0, 255, 0)
    return picture_texture(rows, **fields)


def bumps(size=16, **fields):
    """A tangent-space normal map of square cells that lean left and right."""
    import numpy as np

    y, x = grid(size)
    lean = np.where(((x // 4 + y // 4) % 2) == 0, 0.7, -0.7)
    rows = np.zeros((size, size, 3), np.uint8)
    rows[..., 0] = (lean * 0.5 + 0.5) * 255
    rows[..., 1] = 128 + (np.where(x % 4 < 2, 25, -25))
    rows[..., 2] = (np.sqrt(1.0 - lean ** 2) * 0.5 + 0.5) * 255
    return picture_texture(rows, **fields)


def shade_map(size=16, **fields):
    """An occlusion map: dark squares on a light field, in the red channel."""
    import numpy as np

    y, x = grid(size)
    rows = np.full((size, size, 3), 255, np.uint8)
    rows[..., 0] = np.where(((x // 4 + y // 4) % 2) == 0, 40, 255)
    return picture_texture(rows, **fields)


def glow_map(size=16, **fields):
    """An emissive map: coloured spots on black."""
    import numpy as np

    y, x = grid(size)
    rows = np.zeros((size, size, 3), np.uint8)
    spot = ((x % 8) - 4) ** 2 + ((y % 8) - 4) ** 2 < 6
    rows[..., 0] = np.where(spot, 255, 0)
    rows[..., 1] = np.where(spot, 140, 0)
    rows[..., 2] = np.where(spot & (x > 7), 255, 0)
    return picture_texture(rows, **fields)


def noise_map(size=64, **fields):
    """Fine detail that mip levels average: noise of a fixed seed."""
    import numpy as np

    random = np.random.default_rng(7)
    return picture_texture(random.integers(0, 256, (size, size, 3)), **fields)


def mapped(geometry=None, appearance_fields=None, colour=(0.9, 0.9, 0.9), **fields):
    """A shape whose PhysicalMaterial has the given fields, on a sphere unless ``geometry`` says."""
    material = basenodes.PhysicalMaterial(baseColor=colour, **fields)
    appearance = basenodes.Appearance(material=material, **(appearance_fields or {}))
    return basenodes.Shape(appearance=appearance, geometry=geometry or basenodes.Sphere(radius=1.8))


def mapped_scene(**fields):
    return [sun(), mapped(**fields)]


def base_colour_map():
    return mapped_scene(baseTexture=weave())


def roughness_metal_map():
    return mapped_scene(baseTexture=weave(), metallicRoughnessTexture=roughness_and_metal(), metallic=1.0)


def normal_mapped_sphere():
    return mapped_scene(normalTexture=bumps())


def normal_mapped_mesh_with_no_tangents():
    """A PBRMesh of a tilted quad with a normal map and no tangents: both APIs draw it without the map."""
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh

    positions = np.array([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], 'f')
    normals = np.tile(np.array([0, 0, 1], 'f'), (4, 1))
    texcoords = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f')
    mesh = PBRMesh(positions=positions, normals=normals, texcoords=texcoords, indices=np.array([0, 1, 2, 0, 2, 3], 'uint32'), solid=False)
    material = basenodes.PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), normalTexture=bumps(), roughness=0.4)
    quad = basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=mesh)
    return [sun(), basenodes.Transform(rotation=(0, 1, 0, 0.5), children=[quad])]


def normal_mapped_box():
    return [sun(), mapped(basenodes.Box(size=(2.5, 2.5, 2.5)), normalTexture=bumps(), normalScale=1.5)]


def occlusion_mapped():
    return mapped_scene(baseTexture=weave(), occlusionTexture=shade_map(), occlusionStrength=0.8)


def emissive_mapped():
    return mapped_scene(colour=(0.3, 0.3, 0.3), emissiveTexture=glow_map(), emissiveColor=(1.0, 1.0, 1.0),
                        emissiveStrength=2.0)


def every_map():
    return [sun(), basenodes.PointLight(location=(2, 2, 3), intensity=1.0, color=(0.4, 0.5, 1.0)),
            mapped(baseTexture=weave(), metallicRoughnessTexture=roughness_and_metal(),
                   normalTexture=bumps(), occlusionTexture=shade_map(), emissiveTexture=glow_map(),
                   emissiveColor=(0.6, 0.6, 0.6), metallic=0.8, roughness=0.7)]


def transformed_map():
    transform = basenodes.TextureTransform(scale=(2.0, 3.0), rotation=0.4, translation=(0.2, 0.1))
    return [sun(), mapped(appearance_fields={'textureTransform': transform}, baseTexture=weave())]


def transformed_texture_of_an_appearance():
    """A VRML97 appearance: its texture and its texture transform beside a Material."""
    texture = basenodes.PixelTexture(
        image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    appearance = basenodes.Appearance(
        material=basenodes.Material(), texture=texture,
        textureTransform=basenodes.TextureTransform(scale=(3.0, 3.0), center=(0.5, 0.5), rotation=0.6))
    return [sun(), basenodes.Shape(appearance=appearance, geometry=basenodes.Sphere(radius=1.8))]


def two_transforms_by_label():
    """Base colour and emissive maps each read through a transform of their own."""
    from vrml.x3d import nodes as x3d

    transforms = x3d.MultiTextureTransform(textureTransform=[
        basenodes.TextureTransform(scale=(2.0, 2.0), mapping='base'),
        basenodes.TextureTransform(rotation=0.8, translation=(0.3, 0.0), mapping='glow')])
    return [sun(), mapped(appearance_fields={'textureTransform': transforms}, baseTexture=weave(),
                          baseTextureMapping='base', emissiveTexture=glow_map(),
                          emissiveTextureMapping='glow', emissiveColor=(1.0, 1.0, 1.0))]


def second_coordinate_set():
    """A quad whose second texture coordinate set mirrors the first; the base map reads the second."""
    from vrml.x3d import nodes as x3d

    first = [(0, 0), (1, 0), (1, 1), (0, 1)]
    second = [(1, 0), (0, 0), (0, 1), (1, 1)]
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=x3d.MultiTextureCoordinate(texCoord=[
            basenodes.TextureCoordinate(point=first), basenodes.TextureCoordinate(point=second)]))
    return [sun(), mapped(face, baseTexture=weave(), baseTextureMapping='TEXCOORD_1')]


def stretched_quad(repeat, **fields):
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(-0.5, -0.5), (1.5, -0.5), (1.5, 1.5), (-0.5, 1.5)]))
    return [sun(), mapped(face, baseTexture=weave(repeatS=repeat, repeatT=repeat))]


def repeated_map():
    return stretched_quad(True)


def clamped_map():
    return stretched_quad(False)


def minified_map():
    """Noise at four texels to the pixel, which only the mip levels average."""
    return [sun(), mapped(basenodes.Box(size=(2.5, 2.5, 2.5)), baseTexture=noise_map(128))]


def cutout_map(size=16, **fields):
    """Colour with an alpha that is 255, 150 or 0 in cells: a hard cutout and a part-transparent one."""
    import numpy as np

    y, x = grid(size)
    cells = (x // 4 + y // 4) % 3
    rows = np.zeros((size, size, 4), np.uint8)
    rows[..., 0] = 60 + x * 12
    rows[..., 1] = 220 - y * 10
    rows[..., 2] = 90
    rows[..., 3] = np.choose(cells, [255, 150, 0])
    return picture_texture(rows, **fields)


def cutout_over_a_box(appearance_fields=None, **fields):
    """A quad wearing the cutout, in front of a box that shows through where it has no pixels."""
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 1), (2, -2, 1), (2, 2, 1), (-2, 2, 1)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (1, 0), (1, 1), (0, 1)]))
    behind = basenodes.Transform(translation=(0, 0, -1), children=[
        lit(basenodes.Box(size=(3, 3, 1)), (0.9, 0.8, 0.2))])
    return [sun(), behind, mapped(face, appearance_fields, baseTexture=cutout_map(), **fields)]


def alpha_mask():
    return cutout_over_a_box({'alphaMode': 'MASK', 'alphaCutoff': 0.5})


def alpha_mask_of_a_higher_cutoff():
    return cutout_over_a_box({'alphaMode': 'MASK', 'alphaCutoff': 0.8})


def alpha_blend():
    return cutout_over_a_box()


def alpha_opaque():
    return cutout_over_a_box({'alphaMode': 'OPAQUE'}, transparency=0.4)


# --- Instancing ----------------------------------------------------------------

def ring(count, radius, make, centre=(0.0, 0.0, 0.0)):
    """``make(index)`` placed on a circle in the xy plane."""
    import math

    placed = []
    for index in range(count):
        angle = 2.0 * math.pi * index / count
        spot = (centre[0] + radius * math.cos(angle), centre[1] + radius * math.sin(angle), centre[2])
        placed.append(basenodes.Transform(translation=spot, children=[make(index)]))
    return placed


def tint(index, count):
    """A colour for each of ``count`` shapes."""
    import colorsys

    return colorsys.hsv_to_rgb(index / float(count), 0.7, 0.9)


def sphere_field():
    """Twelve spheres of one radius, each its own colour: one geometry, twelve materials."""
    return [sun()] + ring(12, 2.6, lambda i: lit(basenodes.Sphere(radius=0.6), tint(i, 12)))


def mapped_boxes():
    """Eight boxes sharing a base colour map and a normal map, tinted apart."""
    base, normal = weave(), bumps()

    def make(index):
        return mapped(basenodes.Box(size=(0.9, 0.9, 0.9)), colour=tint(index, 8), baseTexture=base,
                      normalTexture=normal)

    turned = [basenodes.Transform(rotation=(0.3, 1.0, 0.2, 0.15 * i), children=[node])
              for i, node in enumerate(ring(8, 2.4, make))]
    return [sun()] + turned


def mirrored_boxes():
    """Eight boxes, every other one mirrored by a negative scale, which turns its triangles about."""
    def make(index):
        scale = (-1.0, 1.0, 1.0) if index % 2 else (1.0, 1.0, 1.0)
        return basenodes.Transform(scale=scale, children=[lit(basenodes.Box(size=(1.0, 1.4, 0.8)), tint(index, 8))])

    return [sun()] + ring(8, 2.2, make)


def mirrored_pair():
    """Two boxes, one mirrored: too few to batch, so each draws by itself with its winding turned or not."""
    mirror = basenodes.Transform(translation=(-1.6, 0, 0), scale=(-1.0, 1.0, 1.0), children=[
        lit(basenodes.Box(size=(1.0, 1.6, 1.0)), (0.2, 0.7, 0.9))])
    plain = basenodes.Transform(translation=(1.6, 0, 0), children=[
        lit(basenodes.Box(size=(1.0, 1.6, 1.0)), (0.9, 0.7, 0.2))])
    return [sun(), mirror, plain]


def placed_shape():
    """One InstancedShape put down six times, and none put down at all beside it."""
    import numpy as np

    from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices

    angles = np.linspace(0.0, 2.0 * np.pi, 6, endpoint=False)
    where = np.stack([2.4 * np.cos(angles), 2.4 * np.sin(angles), np.zeros(6)], axis=1)
    shape = InstancedShape(
        geometry=basenodes.Cone(bottomRadius=0.5, height=1.2),
        appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.3, 0.7, 0.9))),
        placements=placement_matrices(translations=where, scales=np.linspace(0.6, 1.4, 6)[:, None].repeat(3, 1)))
    empty = InstancedShape(geometry=basenodes.Sphere(radius=3.0), placements=np.zeros((0, 4, 4), 'f'))
    return [sun(), shape, empty]


def spheres_among_glass():
    """Opaque spheres that batch, and a transparent one of the same radius that draws by itself."""
    opaque = ring(6, 2.4, lambda i: lit(basenodes.Sphere(radius=0.6), tint(i, 6)))
    glass = basenodes.Transform(translation=(0, 0, 0.6), children=[
        lit(basenodes.Sphere(radius=0.6), (0.9, 0.2, 0.2), transparency=0.5)])
    return [sun()] + opaque + [glass]


def spheres_on_a_floor(light):
    balls = [basenodes.Transform(translation=(x, 0.5 + 0.4 * (i % 3), z), children=[
        lit(basenodes.Sphere(radius=0.5), tint(i, 8))])
        for i, (x, z) in enumerate([(-3, -1), (-2, 1), (-1, -2), (0, 0), (1, 2), (2, -1), (3, 1), (0, -3)])]
    return [overlooking(), light, floor()] + balls


def sphere_shadows_of_a_sun():
    return spheres_on_a_floor(basenodes.DirectionalLight(direction=(-1, -1, -0.6), intensity=1.0))


def sphere_shadows_of_a_spot():
    return spheres_on_a_floor(basenodes.SpotLight(location=(2, 6, 4), direction=(-0.3, -1, -0.8),
                                                  cutOffAngle=0.9, beamWidth=0.6, intensity=3.0))


INSTANCE_SCENES = {
    'instanced spheres': sphere_field,
    'instanced boxes with maps': mapped_boxes,
    'instanced mirrored boxes': mirrored_boxes,
    'mirrored pair': mirrored_pair,
    'instanced placements': placed_shape,
    'instanced spheres among glass': spheres_among_glass,
    'instanced shadows of a sun': sphere_shadows_of_a_sun,
    'instanced shadows of a spot': sphere_shadows_of_a_spot,
}

# --- Backgrounds ----------------------------------------------------------------

SIDES = ('right', 'left', 'top', 'bottom', 'front', 'back')


def side_picture(index, alpha=False):
    """A side's image: a colour of its own, a white corner at the top left and a black one at the bottom right.

    With ``alpha`` the right half of the picture is half transparent.
    """
    import numpy as np
    from PIL import Image

    base = [(220, 60, 60), (60, 200, 80), (70, 90, 230), (230, 200, 60), (200, 70, 200), (60, 210, 210)][index]
    rows = np.zeros((8, 8, 4), np.uint8)
    rows[...] = (*base, 255)
    rows[:3, :3] = (255, 255, 255, 255)
    rows[6:, 6:] = (0, 0, 0, 255)
    if alpha:
        rows[:, 4:, 3] = 110
    picture = Image.fromarray(rows, 'RGBA')
    picture.info['url'] = 'memory:webgpu-parity-side-%d-%d' % (index, alpha)
    return picture


def looking_about():
    """A wide view turned to see the front and the right side of a background, and a little of the top."""
    return basenodes.Viewpoint(position=(0, 0, 0), orientation=(0.3, 1, 0, -0.7), fieldOfView=1.9)


def cube_background(sides=SIDES, alpha=False, **sky):
    background = basenodes.Background(**sky)
    for index, name in enumerate(SIDES):
        if name in sides:
            getattr(background, name).setImage(side_picture(index, alpha))
    return background


def cube_sides():
    return [looking_about(), cube_background(skyColor=[(0.1, 0.1, 0.3), (0.6, 0.7, 0.9)], skyAngle=[1.5]),
            sun(), lit(basenodes.Sphere(radius=0.4))]


def cube_sides_part_transparent():
    return [looking_about(), cube_background(('front', 'right', 'top'), alpha=True,
                                             skyColor=[(0.9, 0.4, 0.1), (0.2, 0.2, 0.8)], skyAngle=[1.2],
                                             groundColor=[(0.1, 0.3, 0.1)], groundAngle=[]),
            sun(), lit(basenodes.Sphere(radius=0.4))]


def cube_sides_without_a_sky():
    return [looking_about(), cube_background(('front', 'left', 'top', 'back'))]


def texture_background():
    from OpenGLContext.scenegraph.imagetexture import ImageTexture

    def image(index):
        texture = ImageTexture()
        texture.setImage(side_picture(index))
        return texture

    pixels = basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    return [looking_about(),
            basenodes.TextureBackground(skyColor=[(0.0, 0.0, 0.4), (0.5, 0.7, 1.0)], skyAngle=[1.5],
                                        frontTexture=image(4), rightTexture=image(0), topTexture=image(2),
                                        leftTexture=pixels),
            sun(), lit(basenodes.Sphere(radius=0.4))]


def cube_map_background():
    background = basenodes.CubeBackground(faceLayout='CUBEMAP')
    for index, name in enumerate(SIDES):
        getattr(background, name).setImage(side_picture(index))
    return [looking_about(), background]


def transparent_background():
    return [basenodes.Background(skyColor=[(0.9, 0.3, 0.1), (0.1, 0.2, 0.9)], skyAngle=[1.57], transparency=0.5),
            sun(), lit(basenodes.Sphere(radius=1.4))]


def fully_transparent_background():
    return [basenodes.Background(skyColor=[(0.9, 0.3, 0.1)], transparency=1.0), sun(),
            lit(basenodes.Sphere(radius=1.4))]


def panorama(height=16, width=32):
    """Linear radiance: a bright sun in a blue sky over dark ground, with a bar of colour at the horizon."""
    import numpy as np

    rows = np.zeros((height, width, 3), np.float32)
    rows[:height // 2] = (0.2, 0.4, 1.2)
    rows[height // 2:] = (0.05, 0.08, 0.04)
    rows[height // 2 - 1:height // 2 + 1] = (1.5, 0.6, 0.2)
    rows[2:5, 6:10] = (30.0, 28.0, 20.0)
    rows[:, 20] = (0.0, 2.0, 0.0)
    return rows


def hdr_background(exposure=1.0):
    from OpenGLContext.scenegraph.hdrbackground import HDRBackground

    return [basenodes.Viewpoint(position=(0, 0, 4), orientation=(0, 1, 0, -0.4), fieldOfView=1.7),
            HDRBackground(image=panorama(), exposure=exposure), sun(), lit(basenodes.Sphere(radius=0.6))]


def hdr_background_exposed():
    return hdr_background(2.5)


# --- Point-light shadows ----------------------------------------------------------

def point_shadow(**light):
    return [overlooking(), basenodes.PointLight(location=(1.5, 3.5, 2.0), intensity=2.5, **light),
            floor(), ball()]


def point_and_sun_shadows():
    return [overlooking(),
            basenodes.DirectionalLight(direction=(-1, -1, -0.6), intensity=0.5),
            basenodes.PointLight(location=(-2.5, 3.0, 1.0), intensity=2.0, color=(1.0, 0.6, 0.4)),
            floor(), ball(), basenodes.Transform(translation=(2.5, -0.5, -1.0), children=[
                lit(basenodes.Box(size=(1.2, 2.0, 1.2)), (0.3, 0.8, 0.3))])]


def point_shadow_half_dark():
    return point_shadow(shadowIntensity=0.5)


def point_without_shadow():
    return point_shadow(shadows=False)


def wide_spot_shadow():
    """A spot whose cone is wider than one perspective map takes a cube map, as a point light does."""
    return [overlooking(), basenodes.SpotLight(location=(0.5, 4.5, 1.0), direction=(0, -1, 0),
                                               cutOffAngle=1.3, beamWidth=1.0, intensity=3.0),
            floor(), ball()]


def point_shadows_of_instances():
    """Eight spheres that draw as one instanced draw, each face of a cube drawing those in its view."""
    return spheres_on_a_floor(basenodes.PointLight(location=(0.5, 4.0, 2.5), intensity=3.0))


def four_point_lights():
    """Four lights that each cast a shadow: all the slots there are."""
    lights = [basenodes.PointLight(location=(x, 3.5, z), intensity=1.2, color=colour)
              for (x, z), colour in zip([(-3, 2), (3, 2), (-3, -2), (3, -2)],
                                        [(1, 0.4, 0.4), (0.4, 1, 0.4), (0.4, 0.4, 1), (1, 1, 0.4)])]
    return [overlooking(), *lights, floor(), ball()]


def point_light_in_a_room():
    """A point light between six boxes, each throwing its shadow on a wall behind it, seen from inside the room."""
    boxes = []
    for axis in range(3):
        for sign in (-1.0, 1.0):
            spot = [0.0, 0.0, 0.0]
            spot[axis] = 2.2 * sign
            wall = [0.0, 0.0, 0.0]
            wall[axis] = 5.0 * sign
            size = [9.0, 9.0, 9.0]
            size[axis] = 0.2
            boxes.append(basenodes.Transform(translation=tuple(spot), children=[
                lit(basenodes.Box(size=(1.0, 1.0, 1.0)), (0.8, 0.3 + 0.1 * axis, 0.3))]))
            boxes.append(basenodes.Transform(translation=tuple(wall), children=[
                lit(basenodes.Box(size=tuple(size)), (0.75, 0.75, 0.75))]))
    return [basenodes.Viewpoint(position=(0, 0, 4.2), orientation=(0, 1, 0, 0.5), fieldOfView=2.2),
            basenodes.PointLight(location=(0, 0, 0), intensity=3.0)] + boxes


MAP_SCENES = {
    'base colour map': base_colour_map,
    'metallic roughness map': roughness_metal_map,
    'normal map on a sphere': normal_mapped_sphere,
    'a normal map on a mesh with no tangents': normal_mapped_mesh_with_no_tangents,
    'normal map on a box': normal_mapped_box,
    'occlusion map': occlusion_mapped,
    'occlusion map on the sky': occlusion_mapped,
    'emissive map': emissive_mapped,
    'every map': every_map,
    'texture transform': transformed_map,
    'appearance texture transform': transformed_texture_of_an_appearance,
    'transforms by mapping label': two_transforms_by_label,
    'second coordinate set': second_coordinate_set,
    'repeated map': repeated_map,
    'clamped map': clamped_map,
    'minified map': minified_map,
    'alpha mask': alpha_mask,
    'alpha mask with a higher cutoff': alpha_mask_of_a_higher_cutoff,
    'alpha blend of a texture': alpha_blend,
    'opaque alpha mode': alpha_opaque,
}

DEFINITIONS['occlusion map on the sky'] = {'ibl': 'analytic'}
SCENES.update(MAP_SCENES)
SCENES.update(INSTANCE_SCENES)

BACKGROUND_SCENES = {
    'cube background': cube_sides,
    'cube background of part transparent sides': cube_sides_part_transparent,
    'cube background with no sky': cube_sides_without_a_sky,
    'texture background': texture_background,
    'cube map background': cube_map_background,
    'transparent background': transparent_background,
    'fully transparent background': fully_transparent_background,
    'hdr background': hdr_background,
    'hdr background at a stronger exposure': hdr_background_exposed,
    'hdr background with bloom': hdr_background,
    'hdr background with the hill curve': hdr_background,
}
DEFINITIONS['hdr background with bloom'] = {'bloom': True}
DEFINITIONS['hdr background with the hill curve'] = {'toneMapping': 'aces_hill'}
SCENES.update(BACKGROUND_SCENES)

POINT_SHADOW_SCENES = {
    'point light shadow': point_shadow,
    'point and sun shadows': point_and_sun_shadows,
    'point shadow of half intensity': point_shadow_half_dark,
    'point light without a shadow': point_without_shadow,
    'wide spot shadow': wide_spot_shadow,
    'point light in a room': point_light_in_a_room,
    'point shadows of instances': point_shadows_of_instances,
    'four point lights': four_point_lights,
}
SCENES.update(POINT_SHADOW_SCENES)

# --- The prefiltered environment probe ------------------------------------------------

def probe_spheres(*lights):
    """A rough dielectric, a smooth metal and a rough metal side by side, lit by ``lights`` alone."""
    def at(x, colour, **material):
        shape = basenodes.Shape(
            appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(baseColor=colour, **material)),
            geometry=basenodes.Sphere(radius=0.9))
        return basenodes.Transform(translation=(x, 0, 0), children=[shape])

    return [basenodes.Viewpoint(position=(0, 0, 6.5), fieldOfView=1.0), *lights,
            at(-2.0, (0.8, 0.3, 0.2), metallic=0.0, roughness=0.6),
            at(0.0, (0.95, 0.8, 0.5), metallic=1.0, roughness=0.15),
            at(2.0, (0.7, 0.75, 0.85), metallic=1.0, roughness=0.6)]


def probe_of_a_panorama(*lights):
    from OpenGLContext.scenegraph.hdrbackground import HDRBackground

    spheres = probe_spheres(*lights)
    return [spheres[0], HDRBackground(image=panorama(32, 64)), *spheres[1:]]


def probe_of_the_studio(*lights):
    return probe_spheres(*lights)


def probe_of_a_panorama_and_a_sun():
    return probe_of_a_panorama(sun())


def probe_of_the_studio_and_a_sun():
    return probe_of_the_studio(sun())


def smooth_faces(size, level=0, tint=(1.0, 1.0, 1.0)):
    """The six faces of a smooth environment, a bright sky and a warm side, blurred more at each level."""
    import numpy as np

    from OpenGLContext.scenegraph.imagebasedlight import face_directions

    faces = []
    blur = 0.5 ** level
    for face in range(6):
        d = face_directions(face, size)
        sky = 0.6 + 0.4 * blur * d[..., 1]
        warm = 0.5 * blur * np.maximum(d[..., 0], 0.0) ** 2
        faces.append(np.stack([sky + warm, sky + 0.4 * warm, 0.7 * sky], -1).astype('f4') * np.asarray(tint, 'f4'))
    return faces


def image_light(**named):
    """An image-based light of a five-level chain and the coefficients of a bright top and a warm right."""
    from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight

    chain = [smooth_faces(16 >> level, level) for level in range(5)]
    coefficients = [(0.9, 0.85, 0.8), (0.0, 0.0, 0.0), (0.35, 0.3, 0.3), (0.0, 0.0, 0.0)] + [(0.0, 0.0, 0.0)] * 5
    return ImageBasedLight(specular=chain, irradianceCoefficients=coefficients, **named)


def probe_of_an_image_light():
    return probe_spheres(image_light())


def probe_of_a_turned_image_light():
    return probe_spheres(image_light(rotation=(0.0, 0.5, 0.0, 0.866), intensity=1.5))


def probe_of_an_image_light_and_a_sun():
    return probe_spheres(image_light(), sun())


def probe_of_one_level_of_an_image_light():
    from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight

    light = image_light()
    return probe_spheres(ImageBasedLight(specular=[light.specular[0]], irradianceCoefficients=light.irradianceCoefficients))


def probe_of_an_environment_light():
    from OpenGLContext.scenegraph.environmentlight import EnvironmentLight

    coefficients = [0.9, 0.85, 0.8, 0, 0, 0, 0.35, 0.3, 0.3] + [0.0] * 18
    return probe_spheres(EnvironmentLight(diffuseCoefficients=coefficients, color=(1.0, 0.9, 0.8), intensity=1.2))


PROBE_SCENES = {
    'probe of a panorama': probe_of_a_panorama,
    'probe of a panorama and a sun': probe_of_a_panorama_and_a_sun,
    'probe of a panorama at half strength': probe_of_a_panorama,
    'probe of a panorama at a stronger exposure': probe_of_a_panorama,
    'probe of the studio': probe_of_the_studio,
    'probe of the studio and a sun': probe_of_the_studio_and_a_sun,
    'probe of an image light': probe_of_an_image_light,
    'probe of a turned image light': probe_of_a_turned_image_light,
    'probe of an image light and a sun': probe_of_an_image_light_and_a_sun,
    'probe of one level of an image light': probe_of_one_level_of_an_image_light,
    'probe of an environment light': probe_of_an_environment_light,
}
for _name in PROBE_SCENES:
    DEFINITIONS[_name] = {'ibl': 'full'}
DEFINITIONS['probe of a panorama at half strength'] = {'ibl': 'full', 'iblIntensity': 0.5}
DEFINITIONS['probe of a panorama at a stronger exposure'] = {'ibl': 'full', 'exposure': 2.0}
SCENES.update(PROBE_SCENES)


# --- The rest of the environment probe -----------------------------------------------------------

def scoped_environment_light():
    """An EnvironmentLight whose ``global`` is false lights the shapes of its group: the last sphere is outside it."""
    from OpenGLContext.scenegraph.environmentlight import EnvironmentLight

    coefficients = [0.9, 0.85, 0.8, 0, 0, 0, 0.35, 0.3, 0.3] + [0.0] * 18
    light = EnvironmentLight(diffuseCoefficients=coefficients, color=(1.0, 0.9, 0.8), intensity=1.2, **{'global': False})
    spheres = probe_spheres()
    return [spheres[0], basenodes.Group(children=[light, spheres[1], spheres[2]]), spheres[3]]


def global_environment_light():
    """The same light with ``global`` true lights all three."""
    from OpenGLContext.scenegraph.environmentlight import EnvironmentLight

    coefficients = [0.9, 0.85, 0.8, 0, 0, 0, 0.35, 0.3, 0.3] + [0.0] * 18
    light = EnvironmentLight(diffuseCoefficients=coefficients, color=(1.0, 0.9, 0.8), intensity=1.2, **{'global': True})
    spheres = probe_spheres()
    return [spheres[0], basenodes.Group(children=[light, spheres[1], spheres[2]]), spheres[3]]


PROBE_EXTRA_SCENES = {
    'a scoped environment light': scoped_environment_light,
    'a global environment light in a group': global_environment_light,
}
for _name in PROBE_EXTRA_SCENES:
    DEFINITIONS[_name] = {'ibl': 'full'}
DEFINITIONS['a scoped environment light under the analytic sky'] = {'ibl': 'analytic'}
PROBE_EXTRA_SCENES['a scoped environment light under the analytic sky'] = scoped_environment_light
SCENES.update(PROBE_EXTRA_SCENES)

# --- Transmission ----------------------------------------------------------------------

def stripes():
    """A wall of five colour bars behind the glass, which a refracting sphere bends and a rough one blurs."""
    colours = [(0.9, 0.15, 0.15), (0.95, 0.85, 0.2), (0.2, 0.7, 0.25), (0.15, 0.4, 0.9), (0.85, 0.2, 0.8)]
    bars = [basenodes.Transform(translation=(-2.0 + 1.0 * index, 0.0, -2.0), children=[
        lit(basenodes.Box(size=(0.9, 5.0, 0.4)), colour)]) for index, colour in enumerate(colours)]
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), *bars]


def glass(radius=1.3, at=(0.0, 0.0, 0.0), scale=None, **material):
    """A sphere of transmissive PhysicalMaterial; ``material`` are its fields."""
    fields = {'baseColor': (1.0, 1.0, 1.0), 'roughness': 0.05, 'metallic': 0.0, 'transmission': 1.0,
              'thickness': 0.8, **material}
    shape = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(**fields)),
        geometry=basenodes.Sphere(radius=radius))
    return basenodes.Transform(translation=at, scale=scale or (1.0, 1.0, 1.0), children=[shape])


def clear_glass():
    return [*stripes(), glass()]


def rough_glass():
    return [*stripes(), glass(roughness=0.5)]


def very_rough_glass():
    return [*stripes(), glass(roughness=1.0)]


def tinted_glass():
    return [*stripes(), glass(baseColor=(0.7, 0.9, 1.0))]


def absorbing_glass():
    return [*stripes(), glass(attenuationColor=(0.2, 0.8, 0.3), attenuationDistance=1.2, thickness=1.5)]


def half_transmissive_glass():
    return [*stripes(), glass(transmission=0.5, baseColor=(0.9, 0.7, 0.6))]


def dense_glass():
    return [*stripes(), glass(ior=2.0)]


def thin_glass():
    return [*stripes(), glass(ior=1.1, thickness=0.3)]


def dispersive_glass():
    return [*stripes(), glass(dispersion=20.0, thickness=1.2)]


def scaled_glass():
    """The thickness is in the glass's own units, which a scale of 2 doubles."""
    return [*stripes(), glass(radius=0.65, scale=(2.0, 2.0, 2.0), thickness=0.5)]


def two_panes_of_glass():
    return [*stripes(), glass(radius=1.0, at=(-0.8, 0.0, 0.0)), glass(radius=1.0, at=(0.8, 0.0, 1.5), roughness=0.3)]


def glass_over_a_blended_shape():
    behind = basenodes.Transform(translation=(0.0, 0.0, -0.6), children=[
        lit(basenodes.Sphere(radius=0.8), (0.9, 0.5, 0.1), transparency=0.5)])
    return [*stripes(), behind, glass(at=(0.5, 0.0, 1.0), radius=1.0)]


def glass_in_front_of_a_blended_shape():
    front = basenodes.Transform(translation=(0.5, 0.0, 2.0), children=[
        lit(basenodes.Sphere(radius=0.6), (0.2, 0.9, 0.3), transparency=0.5)])
    return [*stripes(), glass(), front]


def a_dielectric_of_another_index():
    shape = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(
            baseColor=(0.8, 0.2, 0.2), roughness=0.2, metallic=0.0, ior=2.4)),
        geometry=basenodes.Sphere(radius=1.4))
    return [sun(), shape]


def glass_behind_a_box():
    """A box in front of the glass hides the half of it that is behind the box's edge: the glass keeps the opaque depth."""
    wall = basenodes.Transform(translation=(0.9, 0.0, 1.4), children=[lit(basenodes.Box(size=(1.6, 3.0, 0.4)), (0.8, 0.8, 0.2))])
    return [*stripes(), glass(), wall]


def glass_in_the_probe():
    return [*stripes(), glass(roughness=0.2)]


TRANSMISSION_SCENES = {
    'clear glass': clear_glass,
    'rough glass': rough_glass,
    'glass of full roughness': very_rough_glass,
    'tinted glass': tinted_glass,
    'absorbing glass': absorbing_glass,
    'half transmissive glass': half_transmissive_glass,
    'glass of a high index': dense_glass,
    'thin glass of a low index': thin_glass,
    'dispersive glass': dispersive_glass,
    'scaled glass': scaled_glass,
    'two panes of glass': two_panes_of_glass,
    'glass over a blended shape': glass_over_a_blended_shape,
    'glass in front of a blended shape': glass_in_front_of_a_blended_shape,
    'glass behind a box': glass_behind_a_box,
    'clear glass with bloom': clear_glass,
    'clear glass at a stronger exposure': clear_glass,
    'clear glass lit by the probe': glass_in_the_probe,
    'dielectric of another index': a_dielectric_of_another_index,
    'blended glass': clear_glass,
    'glass with transmission off': clear_glass,
}
for _name in TRANSMISSION_SCENES:
    DEFINITIONS[_name] = {'transmission': 'full'}
DEFINITIONS['clear glass with bloom'] = {'transmission': 'full', 'bloom': True}
DEFINITIONS['clear glass at a stronger exposure'] = {'transmission': 'full', 'exposure': 2.0}
DEFINITIONS['clear glass lit by the probe'] = {'transmission': 'full', 'ibl': 'full'}
DEFINITIONS['blended glass'] = {'transmission': 'blend'}
DEFINITIONS['glass with transmission off'] = {'transmission': 'off'}
DEFINITIONS['dielectric of another index'] = {}
SCENES.update(TRANSMISSION_SCENES)

# --- Order-independent transparency -------------------------------------------------------

def veil(at, colour, radius=1.0, transparency=0.5):
    return basenodes.Transform(translation=at, children=[lit(basenodes.Sphere(radius=radius), colour, transparency=transparency)])


def overlapping_veils():
    """Three spheres of equal opacity that overlap: weighted blending mixes them evenly whichever is drawn first."""
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            veil((-0.7, 0.0, 0.0), (0.9, 0.1, 0.1)), veil((0.7, 0.0, 0.1), (0.1, 0.9, 0.1)),
            veil((0.0, 0.8, 0.2), (0.1, 0.1, 0.9))]


def overlapping_veils_in_another_order():
    first, second, third = overlapping_veils()[2:]
    return [*overlapping_veils()[:2], third, first, second]


def veils_of_different_opacity():
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            veil((-0.7, 0.0, 0.0), (0.9, 0.8, 0.1), transparency=0.8),
            veil((0.7, 0.0, 0.1), (0.1, 0.8, 0.9), transparency=0.3)]


def veils_in_front_of_a_box():
    box = basenodes.Transform(translation=(0.0, 0.0, -1.5), children=[lit(basenodes.Box(size=(2.5, 2.5, 1.0)), (0.8, 0.8, 0.2))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), box,
            veil((-0.6, 0.0, 0.5), (0.9, 0.1, 0.1)), veil((0.6, 0.3, 0.6), (0.1, 0.2, 0.9))]


def veils_behind_a_box():
    """What is behind an opaque surface is not drawn by the weighted pass, which tests against the opaque depth."""
    box = basenodes.Transform(translation=(0.8, 0.0, 1.5), children=[lit(basenodes.Box(size=(1.4, 3.0, 1.0)), (0.8, 0.8, 0.2))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), box,
            veil((-0.4, 0.0, 0.0), (0.9, 0.1, 0.1)), veil((0.4, 0.2, -0.2), (0.1, 0.2, 0.9))]


def a_pane_that_shows_both_its_sides():
    """A quad that is not solid, tilted so that its two layers cover one another."""
    pane = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-1.5, -1.5, 0), (1.5, -1.5, 0), (1.5, 1.5, 0), (-1.5, 1.5, 0)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False)
    shape = basenodes.Shape(appearance=basenodes.Appearance(
        material=basenodes.Material(diffuseColor=(0.2, 0.6, 0.9), transparency=0.5)), geometry=pane)
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            basenodes.Transform(rotation=(0, 1, 0, 0.5), children=[shape]),
            veil((0.0, 0.0, 0.4), (0.9, 0.3, 0.1))]


def veils_and_text():
    """Text blends in order: between the first sphere and the other two, it ends one weighted run and a second begins."""
    return [*overlapping_veils(), basenodes.Transform(translation=(0.0, 0.0, 0.05), children=[
        lettering(('Engine',), (1, 1, 1), size=1.2)])]


def veils_and_glass():
    return [*stripes(), glass(radius=1.0, at=(-0.6, 0.0, 0.0)), veil((0.6, 0.0, 1.0), (0.9, 0.2, 0.2)), veil((0.9, 0.2, 1.5), (0.2, 0.9, 0.2))]


def veils_over_a_clear_sky():
    return [basenodes.Background(skyColor=[(0.9, 0.3, 0.1)], transparency=1.0), *overlapping_veils()]


OIT_SCENES = {
    'weighted veils': overlapping_veils,
    'weighted veils in another order': overlapping_veils_in_another_order,
    'weighted veils of different opacity': veils_of_different_opacity,
    'weighted veils in front of a box': veils_in_front_of_a_box,
    'weighted veils behind a box': veils_behind_a_box,
    'weighted pane of two layers': a_pane_that_shows_both_its_sides,
    'weighted veils and text': veils_and_text,
    'weighted veils and glass': veils_and_glass,
    'weighted veils over a clear sky': veils_over_a_clear_sky,
    'weighted veils with bloom': overlapping_veils,
    'weighted veils at a stronger exposure': overlapping_veils,
    'veils blended in order': overlapping_veils,
    'veils blended in order in another order': overlapping_veils_in_another_order,
}
for _name in OIT_SCENES:
    DEFINITIONS[_name] = {'orderIndependentTransparency': True, 'transmission': 'full'}
DEFINITIONS['weighted veils with bloom'] = {'orderIndependentTransparency': True, 'bloom': True}
DEFINITIONS['weighted veils at a stronger exposure'] = {'orderIndependentTransparency': True, 'exposure': 2.0}
DEFINITIONS['veils blended in order'] = {'orderIndependentTransparency': False}
DEFINITIONS['veils blended in order in another order'] = {'orderIndependentTransparency': False}
SCENES.update(OIT_SCENES)

# --- Picking ------------------------------------------------------------------------------

def shapes_of(children):
    """Every shape under ``children``, in scene order: what a pick's path ends in is one of them."""
    found = []
    for node in children:
        if getattr(node, 'geometry', None):
            found.append(node)
        found.extend(shapes_of(getattr(node, 'children', None) or []))
    return found


def pick_row():
    """A box, a sphere and a cone side by side, and a far wall behind them all."""
    wall = basenodes.Transform(translation=(0.0, 0.0, -3.0), children=[lit(basenodes.Box(size=(9.0, 6.0, 0.2)), (0.5, 0.5, 0.6))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), wall,
            basenodes.Transform(translation=(-2.2, 0, 0), children=[lit(basenodes.Box(size=(1.6, 1.6, 1.6)), (0.8, 0.2, 0.1))]),
            basenodes.Transform(translation=(0.0, 0, 0.5), children=[lit(basenodes.Sphere(radius=0.9), (0.2, 0.8, 0.2))]),
            basenodes.Transform(translation=(2.2, 0, 0), children=[lit(basenodes.Cone(bottomRadius=0.8, height=1.8), (0.2, 0.3, 0.9))])]


def pick_through_a_veil():
    """A transparent sphere in front of a box: the nearest surface is the one a pick finds."""
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            basenodes.Transform(translation=(0.0, 0, -1.0), children=[lit(basenodes.Box(size=(3.0, 3.0, 1.0)), (0.8, 0.8, 0.2))]),
            veil((0.5, 0.0, 1.0), (0.9, 0.2, 0.2), radius=1.0)]


def pick_a_pane_of_glass():
    return [*stripes(), glass(radius=1.2)]


def pick_past_a_shape_that_cannot_be_picked():
    front = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.9, 0.1, 0.1))),
        geometry=basenodes.Sphere(radius=1.2), pickable=False)
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            basenodes.Transform(translation=(0.0, 0, -1.5), children=[lit(basenodes.Box(size=(3.0, 3.0, 1.0)), (0.2, 0.7, 0.2))]),
            front]


def pick_a_cut_out():
    """Cells of a quad are cut away by its alpha mask: a pick there reaches the wall behind."""
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 1), (2, -2, 1), (2, 2, 1), (-2, 2, 1)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (1, 0), (1, 1), (0, 1)]))
    behind = basenodes.Transform(translation=(0, 0, -1), children=[lit(basenodes.Box(size=(5, 5, 0.3)), (0.6, 0.6, 0.8))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), behind,
            mapped(face, {'alphaMode': 'MASK', 'alphaCutoff': 0.5}, baseTexture=cutout_map())]


def pick_many_alike():
    """Eight spheres that draw as one instanced group: each pick still finds the sphere under it."""
    return [basenodes.Viewpoint(position=(0, 0, 8), fieldOfView=1.0), sun(),
            *[basenodes.Transform(translation=(-3.0 + 0.9 * index, 0.0, 0.0), children=[
                lit(basenodes.Sphere(radius=0.5), (0.3 + 0.08 * index, 0.5, 0.7))]) for index in range(8)]]


def pick_placements():
    import numpy as np  # noqa: PLC0415 kept with its use

    from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices  # noqa: PLC0415 kept with its use

    where = np.array([(-0.9, 0.0, 0.0), (0.0, 0.0, 0.0), (0.9, 0.0, 0.0)])
    shape = InstancedShape(
        geometry=basenodes.Sphere(radius=0.5),
        appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.8, 0.5, 0.2))),
        placements=placement_matrices(translations=where))
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), shape]


def pick_text():
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0),
            lettering(('Pick',), (1.0, 1.0, 1.0), size=2.2)]


def pick_a_line():
    """A vertical line and a horizontal one, a box over part of the second."""
    def line(a, b):
        return basenodes.Shape(
            appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 1, 0))),
            geometry=basenodes.IndexedLineSet(coord=basenodes.Coordinate(point=[a, b]), coordIndex=[0, 1, -1]))

    box = basenodes.Transform(translation=(1.2, -0.4, 1.0), children=[lit(basenodes.Box(size=(1.4, 1.2, 1.0)), (0.2, 0.6, 0.8))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            line((0.6, -2.0, 0.0), (0.6, 2.0, 0.0)), line((-2.5, 0.8, 0.0), (2.5, 0.8, 0.0)), box]


def pick_points_of_a_set():
    """A row of points and a pointset behind a sphere: the point of the set under the pointer is the set."""
    row = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 0.5, 0))),
        geometry=basenodes.PointSet(coord=basenodes.Coordinate(point=[(-2.0 + 0.5 * i, 1.0, 0.0) for i in range(9)])))
    ball = basenodes.Transform(translation=(0.0, -0.8, 1.0), children=[lit(basenodes.Sphere(radius=0.9), (0.8, 0.3, 0.2))])
    behind = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(0, 1, 0.5))),
        geometry=basenodes.PointSet(coord=basenodes.Coordinate(point=[(-0.5 + 0.25 * i, -0.8, -1.0) for i in range(5)])))
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), row, ball, behind]


PICK_SCENES = {
    'a row of shapes': pick_row,
    'a veil in front of a box': pick_through_a_veil,
    'a pane of glass': pick_a_pane_of_glass,
    'a shape that cannot be picked': pick_past_a_shape_that_cannot_be_picked,
    'a cut out': pick_a_cut_out,
    'many alike': pick_many_alike,
    'placements': pick_placements,
    'text': pick_text,
    'a line': pick_a_line,
    'points of a set': pick_points_of_a_set,
}
#: The pixels a scene is picked at where they are not the grid every other scene uses: a row and a column through each line or point.
PICK_POINTS = {
    'a line': [(x, 48 + 12) for x in range(8, 90, 3)] + [(48 + 18, y) for y in range(4, 92, 3)],
    'points of a set': [(x, 48 - 8) for x in range(20, 80)] + [(x, 48 + 8) for x in range(20, 80)],
}


# --- Material extensions: factors ---------------------------------------------------------------

def lamps(**fields):
    """A sun and a bluish point light over a PhysicalMaterial sphere of ``fields``, a dielectric unless they say."""
    return [sun(), basenodes.PointLight(location=(2, 2, 3), intensity=1.0, color=(0.4, 0.5, 1.0)),
            mapped(**{'metallic': 0.0, **fields})]


def clearcoated():
    return lamps(colour=(0.7, 0.1, 0.1), roughness=0.6, clearcoat=1.0, clearcoatRoughness=0.05)


def clearcoated_metal():
    return lamps(colour=(0.9, 0.7, 0.3), metallic=1.0, roughness=0.3, clearcoat=0.6, clearcoatRoughness=0.4)


def sheened():
    return lamps(colour=(0.2, 0.1, 0.4), roughness=0.8, sheenColor=(0.9, 0.5, 0.8), sheenRoughness=0.35)


def sheened_and_rough():
    return lamps(colour=(0.1, 0.3, 0.2), roughness=0.9, sheenColor=(0.6, 0.9, 0.5), sheenRoughness=0.9)


def specular_dimmed():
    """A light at the sphere's edge reflects at grazing angles, which the specular factor dims."""
    return [basenodes.DirectionalLight(direction=(-1.0, -0.1, 0.5), intensity=4.0),
            mapped(colour=(0.6, 0.2, 0.2), metallic=0.0, roughness=0.3, specular=0.1)]


def specular_tinted():
    return lamps(colour=(0.2, 0.2, 0.6), roughness=0.25, ior=2.0, specularColor=(1.0, 0.4, 0.1))


def low_index():
    return lamps(colour=(0.5, 0.5, 0.5), roughness=0.2, ior=1.1)


def high_index():
    return lamps(colour=(0.5, 0.5, 0.5), roughness=0.2, ior=2.0)


def iridescent():
    return lamps(colour=(0.5, 0.5, 0.5), roughness=0.15, iridescence=1.0, iridescenceIor=1.3,
                 iridescenceThicknessMin=150.0, iridescenceThicknessMax=500.0)


def iridescent_metal():
    return lamps(colour=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.2, iridescence=0.8,
                 iridescenceThicknessMin=100.0, iridescenceThicknessMax=400.0)


def anisotropic():
    return lamps(colour=(0.9, 0.8, 0.7), metallic=1.0, roughness=0.4, anisotropyStrength=0.8, anisotropyRotation=0.5)


def anisotropic_box():
    return [sun(), mapped(basenodes.Box(size=(2.5, 2.5, 2.5)), colour=(0.8, 0.8, 0.9), metallic=0.0, roughness=0.35,
                          anisotropyStrength=0.9)]


def emissive_stronger():
    return lamps(colour=(0.3, 0.3, 0.3), emissiveColor=(0.8, 0.3, 0.1), emissiveStrength=3.0)


def translucent():
    """Light from behind goes through the sphere's shell."""
    return [basenodes.DirectionalLight(direction=(0.3, -0.2, -1), intensity=2.0),
            mapped(colour=(0.9, 0.9, 0.9), metallic=0.0, roughness=0.8, diffuseTransmission=0.7,
                   diffuseTransmissionColor=(0.3, 0.9, 0.3))]


def translucent_and_absorbing():
    return [basenodes.DirectionalLight(direction=(-0.4, -0.3, -1), intensity=2.0),
            mapped(colour=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.7, diffuseTransmission=1.0, thickness=1.0,
                   attenuationColor=(0.2, 0.6, 0.8), attenuationDistance=1.5)]


def retroreflective():
    return lamps(colour=(0.6, 0.6, 0.6), roughness=0.3, retroreflection=0.8)


def everything_at_once():
    return lamps(colour=(0.5, 0.2, 0.2), metallic=0.3, roughness=0.4, clearcoat=0.7, clearcoatRoughness=0.1,
                 sheenColor=(0.4, 0.4, 0.9), sheenRoughness=0.5, specular=0.8, ior=1.8, iridescence=0.5,
                 emissiveColor=(0.1, 0.0, 0.0))


EXTENSION_SCENES = {
    'clearcoat': clearcoated,
    'clearcoat on a metal': clearcoated_metal,
    'sheen': sheened,
    'rough sheen': sheened_and_rough,
    'dimmed specular': specular_dimmed,
    'tinted specular': specular_tinted,
    'low index of refraction': low_index,
    'high index of refraction': high_index,
    'iridescence': iridescent,
    'iridescent metal': iridescent_metal,
    'anisotropy': anisotropic,
    'anisotropic box': anisotropic_box,
    'stronger emissive': emissive_stronger,
    'diffuse transmission': translucent,
    'diffuse transmission with absorption': translucent_and_absorbing,
    'retroreflection': retroreflective,
    'every extension': everything_at_once,
    'clearcoat under the analytic sky': clearcoated,
    'sheen under the analytic sky': sheened,
    'diffuse transmission under the analytic sky': translucent,
    'clearcoat under the probe': clearcoated_metal,
    'sheen under the probe': sheened,
    'iridescence under the probe': iridescent_metal,
    'diffuse transmission under the probe': translucent,
}
DEFINITIONS['clearcoat under the analytic sky'] = {'ibl': 'analytic'}
DEFINITIONS['sheen under the analytic sky'] = {'ibl': 'analytic'}
DEFINITIONS['diffuse transmission under the analytic sky'] = {'ibl': 'analytic'}
DEFINITIONS['clearcoat under the probe'] = {'ibl': 'full'}
DEFINITIONS['sheen under the probe'] = {'ibl': 'full'}
DEFINITIONS['iridescence under the probe'] = {'ibl': 'full'}
DEFINITIONS['diffuse transmission under the probe'] = {'ibl': 'full'}
SCENES.update(EXTENSION_SCENES)


# --- Material extensions: maps ------------------------------------------------------------------

def extension_map(red=None, green=None, blue=None, alpha=None, size=16, **fields):
    """A map of four channels, each ``'x'`` or ``'y'`` (a ramp along the columns or the rows), ``'checker'``,
    ``'spots'`` or a level from 0 to 1; a channel left out is full."""
    import numpy as np

    y, x = grid(size)
    rows = np.full((size, size, 4), 255, np.uint8)
    for index, kind in enumerate((red, green, blue, alpha)):
        if kind is None:
            continue
        if kind == 'x':
            values = 30 + x * 225 // (size - 1)
        elif kind == 'y':
            values = 30 + y * 225 // (size - 1)
        elif kind == 'checker':
            values = np.where(((x // 4 + y // 4) % 2) == 0, 255, 20)
        elif kind == 'spots':
            values = np.where(((x % 8) - 4) ** 2 + ((y % 8) - 4) ** 2 < 8, 255, 40)
        else:
            values = np.full((size, size), int(kind * 255))
        rows[..., index] = values
    return picture_texture(rows, **fields)


def coat_map():
    return lamps(colour=(0.6, 0.1, 0.1), roughness=0.6, clearcoat=1.0, clearcoatRoughness=0.05,
                 clearcoatTexture=extension_map(red='checker'))


def coat_roughness_map():
    return lamps(colour=(0.1, 0.3, 0.6), roughness=0.6, clearcoat=1.0, clearcoatRoughness=1.0,
                 clearcoatRoughnessTexture=extension_map(green='y', alpha=0.2))


def coat_normal_map():
    return lamps(colour=(0.5, 0.5, 0.1), roughness=0.7, clearcoat=1.0, clearcoatRoughness=0.1,
                 clearcoatNormalTexture=bumps(), clearcoatNormalScale=1.5)


def coat_with_base_normal_map():
    return lamps(colour=(0.5, 0.5, 0.1), roughness=0.7, clearcoat=1.0, clearcoatRoughness=0.1,
                 normalTexture=bumps(), clearcoatTexture=extension_map(red='x'))


def sheen_maps():
    return lamps(colour=(0.1, 0.1, 0.3), roughness=0.8, sheenColor=(1.0, 1.0, 1.0), sheenRoughness=1.0,
                 sheenColorTexture=weave(), sheenRoughnessTexture=extension_map(alpha='y'))


def specular_maps():
    return lamps(colour=(0.5, 0.2, 0.2), roughness=0.25, ior=2.0, specular=1.0, specularColor=(1.0, 1.0, 1.0),
                 specularTexture=extension_map(alpha='checker'), specularColorTexture=weave())


def iridescence_maps():
    return lamps(colour=(0.5, 0.5, 0.5), roughness=0.15, iridescence=1.0, iridescenceThicknessMin=100.0,
                 iridescenceThicknessMax=600.0, iridescenceTexture=extension_map(red='spots'),
                 iridescenceThicknessTexture=extension_map(green='x'))


def anisotropy_map():
    return lamps(colour=(0.9, 0.8, 0.7), metallic=1.0, roughness=0.4, anisotropyStrength=1.0,
                 anisotropyTexture=extension_map(red='x', green='y', blue='checker'))


def diffuse_transmission_maps():
    return [basenodes.DirectionalLight(direction=(0.3, -0.2, -1), intensity=2.0),
            mapped(colour=(0.9, 0.9, 0.9), metallic=0.0, roughness=0.8, diffuseTransmission=1.0,
                   diffuseTransmissionColor=(1.0, 1.0, 1.0), diffuseTransmissionTexture=extension_map(alpha='checker'),
                   diffuseTransmissionColorTexture=weave())]


def transmission_maps():
    return [*stripes(), glass(radius=1.3, transmissionTexture=extension_map(red='checker'),
                              thicknessTexture=extension_map(green='x'))]


def maps_of_two_sizes():
    return lamps(colour=(0.6, 0.1, 0.1), roughness=0.5, clearcoat=1.0, clearcoatRoughness=0.1,
                 sheenColor=(0.8, 0.8, 0.2), sheenRoughness=0.5,
                 clearcoatTexture=extension_map(red='checker', size=8),
                 sheenRoughnessTexture=extension_map(alpha='y', size=32))


def maps_through_a_transform():
    transform = basenodes.TextureTransform(scale=(2.0, 2.0), rotation=0.3, translation=(0.1, 0.0))
    return [sun(), mapped(appearance_fields={'textureTransform': transform}, colour=(0.6, 0.1, 0.1), metallic=0.0,
                          roughness=0.5, clearcoat=1.0, clearcoatRoughness=0.05,
                          clearcoatTexture=extension_map(red='checker'))]


def maps_of_a_second_coordinate_set():
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (0, 0), (0, 0), (0, 0)]))
    return [sun(), mapped(face, colour=(0.6, 0.1, 0.1), metallic=0.0, roughness=0.5, clearcoat=1.0,
                          clearcoatRoughness=0.05, clearcoatTexture=extension_map(red='x'))]


EXTENSION_MAP_SCENES = {
    'clearcoat map': coat_map,
    'clearcoat roughness map': coat_roughness_map,
    'clearcoat normal map': coat_normal_map,
    'clearcoat over a normal map': coat_with_base_normal_map,
    'sheen maps': sheen_maps,
    'specular maps': specular_maps,
    'iridescence maps': iridescence_maps,
    'anisotropy map': anisotropy_map,
    'diffuse transmission maps': diffuse_transmission_maps,
    'transmission and thickness maps': transmission_maps,
    'extension maps of two sizes': maps_of_two_sizes,
    'extension maps through a texture transform': maps_through_a_transform,
}
DEFINITIONS['transmission and thickness maps'] = {'transmission': 'full'}
SCENES.update(EXTENSION_MAP_SCENES)


def coated_spheres():
    """Twelve spheres of one clearcoated material, each a colour of its own, which batch with the coat they share."""
    def make(index):
        return mapped(basenodes.Sphere(radius=0.6), colour=tint(index, 12), metallic=0.0, roughness=0.5,
                      clearcoat=1.0, clearcoatRoughness=0.1)

    return [sun()] + ring(12, 2.6, make)


def spheres_of_different_coats():
    """Twelve spheres whose clearcoat grows from none to full: each coat is a group of its own."""
    def make(index):
        return mapped(basenodes.Sphere(radius=0.6), colour=(0.7, 0.2, 0.2), metallic=0.0, roughness=0.5,
                      clearcoat=index / 11.0, clearcoatRoughness=0.1)

    return [sun()] + ring(12, 2.6, make)


EXTENSION_INSTANCE_SCENES = {
    'clearcoated spheres in one group': coated_spheres,
    'spheres of different coats': spheres_of_different_coats,
}
SCENES.update(EXTENSION_INSTANCE_SCENES)


# --- Documents lit by X3D's rules ---------------------------------------------------------------

def document(body, lights=b'', headlight=False, extra=b'', head=b'', viewpoint=b"<Viewpoint position='0 0 6' fieldOfView='1.0'/>"):
    """A scene read from X3D text, so that X3D's lighting rules draw it: ``body`` is the shapes."""
    from OpenGLContext.loaders.loader import Loader

    navigation = b'' if headlight else b"<NavigationInfo headlight='false'/>"
    text = (b"<X3D version='4.0'>" + head + b"<Scene>" + viewpoint
            + navigation + extra + lights + body + b"</Scene></X3D>")
    return Loader.loads(text, 'parity.x3d')


SPHERE = b"<Sphere radius='1.8'/>"
PIXELS = b"<PixelTexture image='2 2 3 0xFF0000 0x00FF00 0x0000FF 0xFFFF00'/>"


def shape(appearance, geometry=SPHERE):
    return b"<Shape><Appearance>" + appearance + b"</Appearance>" + geometry + b"</Shape>"


SUN = b"<DirectionalLight direction='-1 -1 -1' intensity='1' global='true'/>"


def phong_sphere():
    return document(shape(b"<Material diffuseColor='0.8 0.3 0.2' specularColor='0.6 0.6 0.6' shininess='0.5'/>"), SUN)


def headlit_material():
    return document(shape(b"<Material diffuseColor='0.2 0.6 0.8' specularColor='0.4 0.4 0.4' shininess='0.3'/>"),
                    headlight=True)


def point_and_spot_lights():
    lights = (b"<PointLight location='3 2 3' color='1 0.6 0.4' intensity='0.9' ambientIntensity='0.2' "
              b"attenuation='1 0.1 0.02' radius='20'/>"
              b"<SpotLight location='-3 3 4' direction='1 -1 -1.5' beamWidth='0.3' cutOffAngle='0.8' "
              b"color='0.4 0.6 1' intensity='1.2' radius='30'/>")
    return document(shape(b"<Material diffuseColor='0.8 0.8 0.8' specularColor='0.7 0.7 0.7' shininess='0.4' "
                          b"ambientIntensity='0.3'/>"), lights)


def ambient_light():
    return document(shape(b"<Material diffuseColor='0.7 0.4 0.2' ambientIntensity='0.8'/>"),
                    b"<DirectionalLight direction='-1 -1 -1' intensity='0.5' ambientIntensity='0.6'/>"
                    b"<DirectionalLight direction='1 0 -1' intensity='0.2' ambientIntensity='0.3' global='true'/>")


def phong_textured():
    return document(shape(b"<Material diffuseColor='1 1 1' specularColor='0.5 0.5 0.5' shininess='0.5'/>" + PIXELS), SUN)


def emissive_phong():
    return document(shape(b"<Material diffuseColor='0.2 0.2 0.2' emissiveColor='0.5 0.1 0.0' transparency='0.3'/>"), SUN)


def unlit_textured():
    return document(shape(PIXELS, b"<Box size='2.5 2.5 2.5'/>"), SUN)


def unlit_plain():
    return document(shape(b"", b"<Box size='2.5 2.5 2.5'/>"), SUN)


def x3d_vertex_colours():
    geometry = (b"<IndexedFaceSet coordIndex='0 1 2 -1' solid='false' colorPerVertex='true'>"
                b"<Coordinate point='-2 -2 0 2 -2 0 0 2 0'/><Color color='1 0 0 0 1 0 0 0 1'/></IndexedFaceSet>")
    return document(shape(b"<Material diffuseColor='1 1 1' specularColor='0.3 0.3 0.3'/>", geometry), SUN)


def fogged_phong():
    return document(shape(b"<Material diffuseColor='0.8 0.3 0.2'/>"), SUN,
                    extra=b"<Fog fogType='LINEAR' color='0.5 0.5 0.7' visibilityRange='9'/>")


def two_sided_cylinder():
    """An open tube, seen from outside by its front faces and from inside by its back faces."""
    appearance = (b"<TwoSidedMaterial diffuseColor='0.9 0.2 0.2' backDiffuseColor='0.2 0.3 0.9' "
                  b"specularColor='0.4 0.4 0.4' backSpecularColor='0.6 0.6 0.1' shininess='0.4' backShininess='0.2' "
                  b"separateBackColor='true'/>")
    geometry = b"<Cylinder radius='1.5' height='3' top='false' bottom='false' solid='false'/>"
    return document(b"<Transform rotation='1 0 0 -0.6'>" + shape(appearance, geometry) + b"</Transform>", SUN)


def two_sided_the_same():
    """A TwoSidedMaterial that does not separate its back colours lights both sides alike."""
    geometry = b"<Cylinder radius='1.5' height='3' top='false' bottom='false' solid='false'/>"
    return document(b"<Transform rotation='1 0 0 -0.6'>" + shape(
        b"<TwoSidedMaterial diffuseColor='0.2 0.8 0.3' backDiffuseColor='0.9 0.9 0.1'/>", geometry) + b"</Transform>", SUN)


def filled_with_hatch():
    fill = b"<FillProperties filled='true' hatched='true' hatchStyle='5' hatchColor='1 1 0'/>"
    return document(shape(b"<Material diffuseColor='0.2 0.5 0.8'/>" + fill), SUN)


def not_filled():
    fill = b"<FillProperties filled='false' hatched='true' hatchStyle='6' hatchColor='0 1 0'/>"
    return document(shape(b"<Material diffuseColor='0.2 0.5 0.8'/>" + fill), SUN)


def hatch_styles():
    fills = [b"<FillProperties hatched='true' hatchStyle='%d' hatchColor='1 1 1'/>" % style for style in (1, 2, 3, 4)]
    shapes = [b"<Transform translation='%d 0 0'>" % (-3 + 2 * index) + shape(
        b"<Material diffuseColor='0.8 0.2 0.5'/>" + fill, b"<Box size='1.6 1.6 1.6'/>") + b"</Transform>"
        for index, fill in enumerate(fills)]
    return document(b"".join(shapes), SUN)


def scoped_light():
    """A directional light is scoped to its group by default: the box outside it is not lit by it."""
    inside = (b"<Group><DirectionalLight direction='-1 -1 -1' intensity='1'/>" + shape(
        b"<Material diffuseColor='0.8 0.4 0.2'/>", b"<Sphere radius='1.0'/>") + b"</Group>")
    outside = b"<Transform translation='3 0 0'>" + shape(
        b"<Material diffuseColor='0.2 0.4 0.8'/>", b"<Box size='1.5 1.5 1.5'/>") + b"</Transform>"
    return document(inside + outside, b"<PointLight location='0 4 4' intensity='0.3' global='true'/>")


def spot_in_a_document():
    """A spot above and in front of a wall: its cone is a linear ramp from the beam width to the cut-off angle."""
    return document(shape(b"<Material diffuseColor='0.8 0.8 0.8' specularColor='0.5 0.5 0.5' shininess='0.3'/>",
                          b"<Box size='8 8 0.3'/>"),
                    b"<SpotLight location='1 2 5' direction='-0.2 -0.4 -1' beamWidth='0.15' cutOffAngle='0.5' "
                    b"intensity='1.5'/>")


def baked_light_in_code():
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (0, 2, 0)]),
        coordIndex=[0, 1, 2, -1], color=basenodes.Color(color=[(1, 0.2, 0.2), (0.2, 1, 0.2), (0.2, 0.2, 1)]),
        colorPerVertex=True, solid=False)
    return [sun(), mapped(face, colour=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.5, bakedLight=True)]


DOCUMENT_SCENES = {
    'a document material': phong_sphere,
    'a document material under the headlight': headlit_material,
    'a document point and spot light': point_and_spot_lights,
    'a document ambient intensity': ambient_light,
    'a document textured material': phong_textured,
    'a document emissive transparent material': emissive_phong,
    'a document unlit texture': unlit_textured,
    'a document with no appearance': unlit_plain,
    'a document with vertex colours': x3d_vertex_colours,
    'a document with fog': fogged_phong,
    'a two sided material': two_sided_cylinder,
    'a two sided material of one colour': two_sided_the_same,
    'a hatched fill': filled_with_hatch,
    'an unfilled hatch': not_filled,
    'the hatch styles': hatch_styles,
    'a scoped light': scoped_light,
    'a document spot light': spot_in_a_document,
    'baked light': baked_light_in_code,
    'a document gouraud': phong_textured,
    'a document flat': phong_sphere,
    'a document phong': phong_textured,
    'a document textured flat': phong_textured,
    'a document in linear light': phong_textured,
    'a document with exposure': phong_sphere,
    'a document with the hill curve': phong_sphere,
    'a document with bloom': phong_sphere,
    'an engine scene flat': sphere,
    'an engine box flat': box,
}
DEFINITIONS['a document gouraud'] = {'shading': 'gouraud'}
DEFINITIONS['a document flat'] = {'shading': 'flat'}
DEFINITIONS['a document phong'] = {'shading': 'phong'}
DEFINITIONS['a document textured flat'] = {'shading': 'flat'}
DEFINITIONS['a document in linear light'] = {'colorSpace': 'linear'}
DEFINITIONS['a document with exposure'] = {'exposure': 1.8}
DEFINITIONS['a document with the hill curve'] = {'toneMapping': 'aces_hill'}
DEFINITIONS['a document with bloom'] = {'bloom': True}
DEFINITIONS['an engine scene flat'] = {'shading': 'flat'}
DEFINITIONS['an engine box flat'] = {'shading': 'flat'}
SCENES.update(DOCUMENT_SCENES)

# --- Shading as edges and corners ---------------------------------------------------------------

def wire_scene(geometry=SPHERE):
    """``geometry`` of a document, turned and moved a little so that no edge lies on the boundary of two rows of pixels."""
    return lambda: document(b"<Transform translation='0.013 0.017 0' rotation='0.3 1 0.2 0.1'>" + shape(
        b"<Material diffuseColor='0.9 0.5 0.2'/>", geometry) + b"</Transform>", SUN)


def bent_sheet():
    """A strip of triangles bent into a curve, with no back to cull: both sides are drawn."""
    points = b' '.join(b'%.3f %.3f %.3f' % (x, y, 0.4 * x * x - 0.5) for y in (-1.6, 0.0, 1.6) for x in (-2.4, -0.8, 0.8, 2.4))
    faces = b' '.join(b'%d %d %d -1' % corners for row in range(2) for column in range(3) for corners in (
        (4 * row + column, 4 * row + column + 1, 4 * row + column + 5),
        (4 * row + column, 4 * row + column + 5, 4 * row + column + 4)))
    return (b"<IndexedFaceSet solid='false' coordIndex='" + faces + b"'><Coordinate point='" + points
            + b"'/></IndexedFaceSet>")


WIRE_SCENES = {
    'a wireframe box': wire_scene(b"<Box size='2.5 2.5 2.5'/>"),
    'a wireframe sphere': wire_scene(b"<Sphere radius='1.8'/>"),
    'a wireframe of a sheet drawn on both sides': wire_scene(bent_sheet()),
    'points of a box': wire_scene(b"<Box size='2.5 2.5 2.5'/>"),
    'points of a sphere': wire_scene(b"<Sphere radius='1.8'/>"),
    'a wireframe engine sphere': sphere,
    'a wireframe of a moved box': lambda: [sun(), basenodes.Transform(rotation=(0.3, 1, 0.2, 0.6), translation=(0.5, 0.01, 0), children=[
        lit(basenodes.Box(size=(2.5, 2.5, 2.5)))])],
}
for name in WIRE_SCENES:
    DEFINITIONS[name] = {'shading': 'point' if name.startswith('points') else 'wireframe'}
SCENES.update(WIRE_SCENES)


# --- Shadows of lines and points, and the lights that get a shadow map ---------------------------

def shadow_ground(*casters, light=None):
    """A floor under ``casters``, seen from above and lit by a sun whose shadow map is coarse enough to show a line's."""
    floor = basenodes.Transform(translation=(0, -1.5, 0), children=[lit(basenodes.Box(size=(9, 0.2, 9)), (0.7, 0.7, 0.7))])
    camera = basenodes.Viewpoint(position=(0, 6, 6), orientation=(1, 0, 0, -0.78), fieldOfView=1.0)
    sun_light = light or basenodes.DirectionalLight(direction=(0, -1, 0), intensity=1.5, shadowMapResolution=128)
    return [camera, sun_light, floor, *casters]


def glowing_shape(geometry, cast=True):
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 1, 0))),
                            geometry=geometry)
    shape.castShadow = cast
    return shape


def shadow_of_a_line():
    return shadow_ground(glowing_shape(basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-2, 0, -1), (2, 0, -1), (2, 0, 1), (-2, 0, 1), (-2, 0, -1)]),
        coordIndex=[0, 1, 2, 3, 4, -1])))


def shadow_of_points():
    return shadow_ground(glowing_shape(basenodes.PointSet(
        coord=basenodes.Coordinate(point=[(x * 0.4, 0.0, z * 0.4) for x in range(-5, 6) for z in range(-3, 4)]))))


def line_that_does_not_cast():
    return shadow_ground(glowing_shape(basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-2, 0, 0), (2, 0, 0)]), coordIndex=[0, 1, -1]), cast=False))


def moved_lines_and_a_sphere():
    """A line of a shape moved by its transform, beside a sphere: lines and triangles in one map."""
    line = basenodes.Transform(translation=(1.5, 0.2, -1.0), children=[glowing_shape(basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-1, 0, 0), (1, 0, 0), (1, 1, 0)]), coordIndex=[0, 1, 2, -1]))])
    ball = basenodes.Transform(translation=(-1.5, 0, 0), children=[lit(basenodes.Sphere(radius=0.8), (0.8, 0.3, 0.2))])
    return shadow_ground(line, ball)


def lights_out_of_view():
    """Five point lights that cast shadows, the first three beside the view where they reach nothing in it.

    A light whose range (``effectiveRange``) does not reach into the view's frustum does not take one of the four shadow maps."""
    def lamp(x, y, z, colour):
        return basenodes.PointLight(location=(x, y, z), intensity=4.0, color=colour,
                                    attenuation=(1.0, 0.0, 0.3), shadowMapResolution=256)

    away = [lamp(90, 0, 0, (1, 0, 0)), lamp(-90, 0, 0, (0, 1, 0)), lamp(0, 90, 0, (0, 0, 1))]
    near = [lamp(2, 2, 3, (1.0, 0.9, 0.7)), lamp(-2, 2, 3, (0.5, 0.7, 1.0))]
    ball = lit(basenodes.Sphere(radius=0.9), (0.8, 0.8, 0.8))
    floor = basenodes.Transform(translation=(0, -1.0, 0), children=[lit(basenodes.Box(size=(8, 0.2, 8)), (0.7, 0.7, 0.7))])
    return [basenodes.Viewpoint(position=(0, 1, 7), fieldOfView=1.0), *away, *near, ball, floor]


SHADOW_STREAM_SCENES = {
    'the shadow of a line': shadow_of_a_line,
    'the shadow of points': shadow_of_points,
    'a line that casts no shadow': line_that_does_not_cast,
    'shadows of a line and a sphere': moved_lines_and_a_sphere,
    'lights outside the view take no shadow map': lights_out_of_view,
}
SCENES.update(SHADOW_STREAM_SCENES)



# --- MultiTexture, texture projectors and specular-glossiness materials ------------------------------

def pixels(rows):
    """A PixelTexture of ``rows`` of 0xRRGGBB (or 0xRRGGBBAA, four components) values."""
    components = 4 if any(value > 0xFFFFFF for row in rows for value in row) else 3
    text = ' '.join('0x%0*X' % (2 * components, value) for row in rows for value in row)
    return ("<PixelTexture image='%d %d %d %s'/>" % (len(rows[0]), len(rows), components, text)).encode()


CHECKER = pixels([[0xFF3030, 0xFFFFFF] * 2, [0xFFFFFF, 0xFF3030] * 2] * 2)
STRIPES = pixels([[0x2040FF, 0x20C0FF, 0x40FF80, 0xFFE040, 0xFF8040, 0xFF2020]] * 2)
RAMP = pixels([[0x202020, 0x606060, 0xA0A0A0, 0xE0E0E0], [0xE0E0E0, 0xA0A0A0, 0x606060, 0x202020]])
SOFT = pixels([[0xFF000080, 0x00FF0040, 0x0000FFC0, 0xFFFF00FF]] * 2)


def multitexture(*textures, mode='', source='', function='', color='1 1 1', alpha='1'):
    """A MultiTexture of ``textures``; ``mode``, ``source`` and ``function`` are lists of names, quoted as X3D has them."""
    names = {'mode': mode, 'source': source, 'function': function}
    fields = b''.join(b" %s='%s'" % (key.encode(), ' '.join('"%s"' % n for n in value.split()).encode())
                      for key, value in names.items() if value)
    return (b"<MultiTexture color='" + color.encode() + b"' alpha='" + alpha.encode() + b"'" + fields + b'>'
            + b''.join(textures) + b'</MultiTexture>')


def layered_sphere(texture, material=b"<Material diffuseColor='0.9 0.9 0.9' specularColor='0.4 0.4 0.4' shininess='0.4'/>",
                   geometry=SPHERE, extra=b'', lights=SUN, **named):
    return document(shape(material + texture + extra, geometry), lights, **named)


def modulated_layers():
    return layered_sphere(multitexture(CHECKER, STRIPES, mode='MODULATE MODULATE'))


def added_layers():
    return layered_sphere(multitexture(STRIPES, RAMP, mode='MODULATE ADD'))


def layer_mode_row(modes, textures=(CHECKER, STRIPES), **named):
    """A row of boxes, one for each of ``modes``, each a MultiTexture of ``textures`` combined by it."""
    boxes = []
    for index, mode in enumerate(modes):
        placed = b"<Transform translation='%.1f %.1f 0'>" % (-2.25 + 1.5 * (index % 4), 0.85 - 1.7 * (index // 4))
        boxes.append(placed + shape(
            b"<Material diffuseColor='0.8 0.8 0.8'/>" + multitexture(*textures, mode='MODULATE ' + mode, **named),
            b"<Box size='1.3 1.3 1.3'/>") + b'</Transform>')
    return document(b''.join(boxes), SUN)


def modes_of_the_first_half():
    return layer_mode_row(['REPLACE', 'MODULATE_2X', 'MODULATE_4X', 'ADD', 'ADD_SIGNED', 'ADD_SIGNED_2X', 'ADD_SMOOTH', 'SUBTRACT'])


def modes_of_the_second_half():
    return layer_mode_row(['BLEND_DIFFUSE_ALPHA', 'BLEND_TEXTURE_ALPHA', 'BLEND_FACTOR_ALPHA', 'BLEND_CURRENT_ALPHA',
                           'MODULATE_ALPHA_ADD_COLOR', 'MODULATE_INV_ALPHA_ADD_COLOR', 'MODULATE_INV_COLOR_ADD_ALPHA',
                           'DOT_PRODUCT_3'], textures=(SOFT, STRIPES), color='0.9 0.5 0.2', alpha='0.4')


def modes_of_colour_and_alpha():
    return layer_mode_row(['SELECT_ARG1', 'SELECT_ARG2', 'OFF', 'MODULATE,REPLACE', 'REPLACE,MODULATE', 'ADD,SUBTRACT',
                           'BLENDTEXTUREALPHA', 'MODULATEALPHA_ADDCOLOR'], textures=(SOFT, CHECKER))


def sources_and_functions():
    """Six boxes, each reading a source or a function on its second layer."""
    boxes = []
    for index, (source, function) in enumerate([('DIFFUSE', ''), ('SPECULAR', ''), ('FACTOR', ''), ('', 'COMPLEMENT'),
                                                 ('', 'ALPHA_REPLICATE'), ('FACTOR', 'COMPLEMENT')]):
        text = multitexture(SOFT, CHECKER, mode='MODULATE ADD', color='0.3 0.5 1.0', alpha='0.6')
        for key, value in (('source', source), ('function', function)):
            if value:
                text = text.replace(b"<MultiTexture ", b"<MultiTexture %s='\"\" \"%s\"' " % (key.encode(), value.encode()))
        placed = b"<Transform translation='%.1f %.1f 0'>" % (-2.0 + 2.0 * (index % 3), 0.95 - 1.9 * (index // 3))
        boxes.append(placed + shape(
            b"<Material diffuseColor='0.9 0.6 0.3' specularColor='0.2 0.8 0.5' shininess='0.3'/>" + text,
            b"<Box size='1.5 1.5 1.5'/>") + b'</Transform>')
    return document(b''.join(boxes), SUN)


def layer_transforms():
    transforms = (b"<MultiTextureTransform><TextureTransform scale='2 1'/>"
                  b"<TextureTransform translation='0.25 0' rotation='0.6' center='0.5 0.5'/></MultiTextureTransform>")
    return layered_sphere(multitexture(CHECKER, STRIPES, mode='MODULATE MODULATE'), extra=transforms)


def two_coordinate_sets():
    """Two layers, each on a coordinate set of its own: the second set is the first turned a quarter."""
    face = (b"<IndexedTriangleSet index='0 1 2 0 2 3' solid='false'><Coordinate point='-2 -2 0 2 -2 0 2 2 0 -2 2 0'/>"
            b"<MultiTextureCoordinate><TextureCoordinate point='0 0 1 0 1 1 0 1'/>"
            b"<TextureCoordinate point='0 1 0 0 1 0 1 1'/></MultiTextureCoordinate></IndexedTriangleSet>")
    return document(shape(b"<Material diffuseColor='0.9 0.9 0.9'/>" + multitexture(
        STRIPES, CHECKER, mode='MODULATE MODULATE'), face), SUN)


def one_layer_alone():
    return layered_sphere(multitexture(CHECKER, mode='MODULATE'))


def layers_beyond_four():
    return layered_sphere(multitexture(CHECKER, STRIPES, RAMP, SOFT, CHECKER, mode='MODULATE MODULATE MODULATE MODULATE'))


def generated_layer_sphere(generators):
    """A sphere whose layers each read a TextureCoordinateGenerator of ``generators`` (mode, parameters)."""
    coordinates = b'<MultiTextureCoordinate>' + b''.join(
        b"<TextureCoordinateGenerator mode='%s' parameter='%s'/>" % (mode.encode(), parameters.encode())
        for mode, parameters in generators) + b'</MultiTextureCoordinate>'
    geometry = (b"<IndexedFaceSet solid='true' coordIndex='%s'>" % _OCTAHEDRON_INDEX
                + b"<Coordinate point='" + _OCTAHEDRON_POINTS + b"'/>" + coordinates + b"</IndexedFaceSet>")
    return document(shape(b"<Material diffuseColor='0.9 0.9 0.9'/>" + multitexture(
        *([STRIPES, CHECKER, RAMP][:len(generators)]), mode=' '.join(['MODULATE'] * len(generators))), geometry), SUN)


_OCTAHEDRON_POINTS = b'2 0 0 -2 0 0 0 2 0 0 -2 0 0 0 2 0 0 -2 1 1 1 -1 1 1 1 -1 1 1 1 -1'
_OCTAHEDRON_INDEX = b'0 2 4 -1 2 1 4 -1 1 3 4 -1 3 0 4 -1 2 0 5 -1 1 2 5 -1 3 1 5 -1 0 3 5 -1'


def sphere_map_generators():
    return generated_layer_sphere([('SPHERE', ''), ('CAMERA_SPACE_NORMAL', '')])


def position_generators():
    return generated_layer_sphere([('COORD', ''), ('CAMERA_SPACE_POSITION', ''), ('COORD_EYE', '')])


def local_sphere_generators():
    return generated_layer_sphere([('SPHERE_LOCAL', ''), ('CAMERA_SPACE_REFLECTION_VECTOR', '')])


def noise_generators():
    return generated_layer_sphere([('NOISE', '2 2 2 0 0 0'), ('NOISE_EYE', '1 1 1 0.5 0 0')])


def refracting_generators():
    return generated_layer_sphere([('SPHERE_REFLECT', '1.5 0.3'), ('SPHERE_REFLECT_LOCAL', '1.2 0.0')])


def a_generator_for_the_first_set():
    """A plain texture on geometry whose coordinates are a generator's, with no MultiTexture."""
    geometry = (b"<IndexedFaceSet solid='true' coordIndex='%s'>" % _OCTAHEDRON_INDEX
                + b"<Coordinate point='" + _OCTAHEDRON_POINTS + b"'/>"
                + b"<TextureCoordinateGenerator mode='SPHERE'/></IndexedFaceSet>")
    return document(shape(b"<Material diffuseColor='0.9 0.9 0.9'/>" + STRIPES, geometry), SUN)


FACES = ('frontTexture', 'backTexture', 'leftTexture', 'rightTexture', 'topTexture', 'bottomTexture')


def cube_map(colours=(0xFF2020, 0x20FF20, 0x2020FF, 0xFFFF20, 0x20FFFF, 0xFF20FF)):
    """A ComposedCubeMapTexture of six 2 by 2 faces, each a colour in two brightnesses."""
    faces = b''.join(
        b"<PixelTexture containerField='%s' image='2 2 3 0x%06X 0x%06X 0x%06X 0x%06X'/>" % (
            name.encode(), colour, colour // 2 & 0x7F7F7F, colour // 2 & 0x7F7F7F, colour)
        for name, colour in zip(FACES, colours))
    return b'<ComposedCubeMapTexture>' + faces + b'</ComposedCubeMapTexture>'


#: A camera off the axes of the cube map: on them, the reflection of a sphere crosses the seams between faces exactly at
#: pixel centres, and GL and WebGPU choose a face differently where two are equally near.
OFF_AXIS = b"<Viewpoint position='0.37 0.23 6' orientation='0.3 0.4 1 0.2' fieldOfView='1.0'/>"


def cube_map_alone():
    return layered_sphere(cube_map(), viewpoint=OFF_AXIS)


def cube_map_layer():
    return layered_sphere(multitexture(CHECKER, cube_map(), mode='MODULATE MODULATE'), viewpoint=OFF_AXIS)


VOLUME = b"<PixelTexture3D image='3 2 2 2 0xFF0000 0x00FF00 0x0000FF 0xFFFF00 0xFF00FF 0x00FFFF 0xFFFFFF 0x404040'/>"


def volume_across_the_bounds():
    return layered_sphere(VOLUME)


def volume_in_a_multitexture():
    return layered_sphere(multitexture(CHECKER, VOLUME, mode='MODULATE MODULATE'))


def volume_coordinates():
    geometry = (b"<IndexedTriangleSet index='0 1 2 0 2 3' solid='false'><Coordinate point='-2 -2 0 2 -2 0 2 2 0 -2 2 0'/>"
                b"<TextureCoordinate3D point='0 0 0 1 0 0.5 1 1 1 0 1 0.5'/></IndexedTriangleSet>")
    return document(shape(b"<Material diffuseColor='0.9 0.9 0.9'/>" + VOLUME, geometry), SUN)


def layers_with_gouraud():
    return layered_sphere(multitexture(CHECKER, STRIPES, mode='MODULATE ADD'))


def layers_on_a_metal():
    return document(shape(b"<PhysicalMaterial baseColor='0.9 0.7 0.3' metallic='1' roughness='0.35'/>"
                          + multitexture(CHECKER, STRIPES, mode='MODULATE MODULATE')), SUN)


def layers_on_a_dielectric():
    return document(shape(b"<PhysicalMaterial baseColor='0.8 0.8 0.8' metallic='0' roughness='0.5'/>"
                          + multitexture(STRIPES, SOFT, mode='MODULATE BLEND_TEXTURE_ALPHA')), SUN)


def layers_of_an_unlit_surface():
    return document(shape(b"<UnlitMaterial emissiveColor='0.9 0.8 0.7'/>" + multitexture(CHECKER, STRIPES, mode='MODULATE ADD')), SUN)


def layers_with_a_cut_out():
    body = (b"<Shape><Appearance alphaMode='MASK' alphaCutoff='0.5'><PhysicalMaterial baseColor='0.8 0.8 0.8' metallic='0' "
            b"roughness='0.5'/>" + multitexture(SOFT, STRIPES, mode='MODULATE MODULATE') + b"</Appearance>" + SPHERE + b"</Shape>")
    return document(body, SUN)


def layers_with_vertex_colours():
    face = (b"<IndexedFaceSet solid='false' colorPerVertex='true' coordIndex='0 1 2 -1'>"
            b"<Coordinate point='-2 -2 0 2 -2 0 0 2 0'/><Color color='1 0.3 0.3 0.3 1 0.3 0.3 0.3 1'/>"
            b"<TextureCoordinate point='0 0 1 0 0.5 1'/></IndexedFaceSet>")
    return document(shape(b"<Material diffuseColor='1 1 1'/>" + multitexture(STRIPES, CHECKER, mode='MODULATE MODULATE'), face), SUN)


MULTITEXTURE_SCENES = {
    'two layers modulated': modulated_layers,
    'two layers added': added_layers,
    'the first eight modes': modes_of_the_first_half,
    'the blending modes': modes_of_the_second_half,
    'select, off and split modes': modes_of_colour_and_alpha,
    'sources and functions': sources_and_functions,
    'layer transforms': layer_transforms,
    'a coordinate set for each layer': two_coordinate_sets,
    'one layer': one_layer_alone,
    'more layers than are combined': layers_beyond_four,
    'sphere maps of a view': sphere_map_generators,
    'position generators': position_generators,
    'local sphere map and reflection vector': local_sphere_generators,
    'noise generators': noise_generators,
    'refracting sphere maps': refracting_generators,
    'a generator for the first set': a_generator_for_the_first_set,
    'a cube map': cube_map_alone,
    'a cube map layer': cube_map_layer,
    'a volume across the bounds': volume_across_the_bounds,
    'a volume in a multitexture': volume_in_a_multitexture,
    'volume coordinates': volume_coordinates,
    'layers under gouraud shading': layers_with_gouraud,
    'layers on a metal': layers_on_a_metal,
    'layers on a dielectric': layers_on_a_dielectric,
    'layers of an unlit surface': layers_of_an_unlit_surface,
    'layers with a cut out': layers_with_a_cut_out,
    'layers with vertex colours': layers_with_vertex_colours,
    'layers in linear light': modulated_layers,
}
DEFINITIONS['layers under gouraud shading'] = {'shading': 'gouraud'}
DEFINITIONS['layers in linear light'] = {'colorSpace': 'linear'}
SCENES.update(MULTITEXTURE_SCENES)


def projector_ground(projectors, ball_material=b"<Material diffuseColor='0.8 0.8 0.8'/>", appearance=b'', unlit=False):
    """A floor and a sphere seen from above and in front, with ``projectors`` (X3D text) over them and a weak light."""
    floor = (b"<Transform translation='0 -1.5 0'>" + shape(b"<Material diffuseColor='0.8 0.8 0.8'/>", b"<Box size='8 0.2 8'/>")
             + b"</Transform>")
    ball = b"<Transform translation='0 -0.5 0'>" + shape(ball_material + appearance, b"<Sphere radius='0.9'/>") + b"</Transform>"
    view = b"<Viewpoint position='0 5 5' orientation='1 0 0 -0.78' fieldOfView='1.1'/>"
    return document(floor + ball, SUN.replace(b"-1 -1 -1", b"0 -1 -0.3") + projectors, viewpoint=view)


def projector(texture=CHECKER, location='0 4 0', direction='0 -1 0', field='0.9', parallel=False, **fields):
    named = b''.join(b" %s='%s'" % (key.encode(), str(value).encode()) for key, value in fields.items())
    tag = b'TextureProjectorParallel' if parallel else b'TextureProjector'
    return (b'<' + tag + b" location='" + location.encode() + b"' direction='" + direction.encode()
            + b"' fieldOfView='" + field.encode() + b"'" + named + b'>' + texture + b'</' + tag + b'>')


def a_projector_on_the_ground():
    return projector_ground(projector())


def a_parallel_projector():
    return projector_ground(projector(parallel=True, field='-2 -2 2 2'))


def a_projector_with_alpha():
    return projector_ground(projector(SOFT, intensity='0.8', color='1 0.8 0.5'))


def two_projectors():
    return projector_ground(projector(location='-1.5 4 0', field='0.6') + projector(STRIPES, location='1.5 4 0', field='0.6'))


def a_projector_that_is_off():
    return projector_ground(projector(on='false'))


def a_projector_in_a_group():
    """A projector that is not global casts only on its group's shapes."""
    ball = shape(b"<Material diffuseColor='0.8 0.8 0.8'/>", b"<Sphere radius='0.9'/>")
    floor = (b"<Transform translation='0 -1.5 0'>" + shape(b"<Material diffuseColor='0.8 0.8 0.8'/>", b"<Box size='8 0.2 8'/>")
             + b"</Transform>")
    view = b"<Viewpoint position='0 5 5' orientation='1 0 0 -0.78' fieldOfView='1.1'/>"
    body = floor + b"<Group>" + projector(global_='false').replace(b'global_', b'global') + ball + b"</Group>"
    return document(body, SUN.replace(b"-1 -1 -1", b"0 -1 -0.3"), viewpoint=view)


def a_projector_with_a_near_bound():
    return projector_ground(projector(nearDistance='4.5', farDistance='6'))


def a_projector_on_a_metal():
    return projector_ground(projector(), ball_material=b"<PhysicalMaterial baseColor='0.9 0.7 0.3' metallic='1' roughness='0.3'/>")


def a_projector_on_a_layered_surface():
    return projector_ground(projector(), appearance=multitexture(STRIPES, RAMP, mode='MODULATE MODULATE'))


def a_projector_on_a_textured_surface():
    return projector_ground(projector(), appearance=CHECKER)


def a_projector_on_an_unlit_surface():
    return projector_ground(projector(), ball_material=b"<UnlitMaterial emissiveColor='0.9 0.9 0.9'/>")


def a_turned_projector():
    return projector_ground(projector(upVector='1 0 0', location='0.5 4 0.5', direction='0 -1 -0.2'))


def a_projector_without_a_picture():
    return projector_ground(projector(texture=b''))


PROJECTOR_SCENES = {
    'a projector on the ground': a_projector_on_the_ground,
    'a parallel projector': a_parallel_projector,
    'a projector with alpha': a_projector_with_alpha,
    'two projectors': two_projectors,
    'a projector that is off': a_projector_that_is_off,
    'a projector that is not global': a_projector_in_a_group,
    'a projector with a near bound': a_projector_with_a_near_bound,
    'a projector on a metal': a_projector_on_a_metal,
    'a projector on a layered surface': a_projector_on_a_layered_surface,
    'a projector on a textured surface': a_projector_on_a_textured_surface,
    'a projector on an unlit surface': a_projector_on_an_unlit_surface,
    'a turned projector': a_turned_projector,
    'a projector without a picture': a_projector_without_a_picture,
}
SCENES.update(PROJECTOR_SCENES)


def glossy(material, geometry=SPHERE, lights=b"<PointLight location='3 3 4' intensity='1.5' global='true'/>"):
    return document(shape(material, geometry), lights, head=b"<head><component name='X_ITE' level='1'/></head>")


def specular_glossiness_sphere():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0.2 0.3 0.8' specularColor='0.9 0.6 0.3' glossiness='0.7'/>")


def rough_specular_glossiness_sphere():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0.7 0.2 0.2' specularColor='0.3 0.3 0.3' glossiness='0.25'/>")


def specular_glossiness_metal():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0 0 0' specularColor='1 0.8 0.3' glossiness='0.85'/>")


def specular_glossiness_map():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0.8 0.8 0.8' specularColor='1 1 1' glossiness='1'>" + SOFT_MAP
                  + b"</SpecularGlossinessMaterial>")


SOFT_MAP = pixels([[0xFF8040FF, 0x40FF80C0, 0x4080FF60, 0xFFFFFF20]] * 2).replace(
    b"<PixelTexture ", b"<PixelTexture containerField='specularGlossinessTexture' ")


def specular_glossiness_diffuse_map():
    return glossy(b"<SpecularGlossinessMaterial specularColor='0.5 0.5 0.5' glossiness='0.6'>"
                  + CHECKER.replace(b"<PixelTexture ", b"<PixelTexture containerField='diffuseTexture' ")
                  + b"</SpecularGlossinessMaterial>")


def specular_glossiness_emissive():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0.4 0.4 0.4' specularColor='0.5 0.5 0.5' glossiness='0.5' "
                  b"emissiveColor='0.3 0.05 0.0' transparency='0.3'/>")


SPECULAR_GLOSSINESS_SCENES = {
    'specular glossiness': specular_glossiness_sphere,
    'rough specular glossiness': rough_specular_glossiness_sphere,
    'specular glossiness as a metal': specular_glossiness_metal,
    'a specular glossiness map': specular_glossiness_map,
    'a specular glossiness diffuse map': specular_glossiness_diffuse_map,
    'specular glossiness emissive and transparent': specular_glossiness_emissive,
    'specular glossiness with image based light': specular_glossiness_sphere,
}
DEFINITIONS['specular glossiness with image based light'] = {'ibl': 'analytic'}
SCENES.update(SPECULAR_GLOSSINESS_SCENES)


# --- KHR_materials_volume_scatter -----------------------------------------------------------------

def scattering_sphere(extension=b"<VolumeScatterMaterialExtension multiscatterColor='0.8 0.4 0.3'/>", transmission=0.0,
                      geometry=SPHERE, light=b"<DirectionalLight direction='-1 0 -0.3' intensity='2' global='true'/>", **material):
    """A sphere of diffuse transmission, with the volume of attenuation distance 0.3, scattering light under ``extension``."""
    fields = {'baseColor': '0.9 0.8 0.7', 'metallic': '0', 'roughness': '0.5', **{k: str(v) for k, v in material.items()}}
    named = b''.join(b" %s='%s'" % (k.encode(), v.encode()) for k, v in fields.items())
    return document(
        shape(b"<PhysicalMaterial" + named + b">"
              b"<DiffuseTransmissionMaterialExtension diffuseTransmission='0.8'/>"
              b"<VolumeMaterialExtension thickness='1' attenuationDistance='0.3' attenuationColor='0.9 0.3 0.2'/>"
              + extension + b"</PhysicalMaterial>", geometry), light,
        head=b"<head><component name='X_ITE' level='1'/></head>")


def sphere_without_scatter():
    return scattering_sphere(extension=b'')


def sphere_that_scatters():
    return scattering_sphere()


def sphere_that_scatters_a_long_way():
    return scattering_sphere(b"<VolumeScatterMaterialExtension multiscatterColor='0.9 0.7 0.5'/>",
                             light=b"<PointLight location='3 2 -2' intensity='6' global='true'/>")


def two_scattering_spheres():
    inner = (b"<PhysicalMaterial baseColor='0.7 0.9 0.8' metallic='0' roughness='0.4'>"
             b"<DiffuseTransmissionMaterialExtension diffuseTransmission='0.9'/>"
             b"<VolumeMaterialExtension thickness='1' attenuationDistance='0.4' attenuationColor='0.4 0.9 0.5'/>"
             b"<VolumeScatterMaterialExtension multiscatterColor='0.3 0.8 0.6'/></PhysicalMaterial>")
    spheres = (b"<Transform translation='-1.3 0 0'>" + shape(inner, b"<Sphere radius='1.1'/>") + b"</Transform>"
               b"<Transform translation='1.3 0 0'>" + shape(inner, b"<Sphere radius='1.1'/>") + b"</Transform>")
    return document(spheres, b"<DirectionalLight direction='-1 0 -0.5' intensity='2' global='true'/>",
                    head=b"<head><component name='X_ITE' level='1'/></head>")


def scattering_sphere_under_the_sky():
    """Built in code, so that the engine's lighting rules give it the studio sky."""
    material = basenodes.PhysicalMaterial(
        baseColor=(0.9, 0.8, 0.7), metallic=0.0, roughness=0.5, diffuseTransmission=0.8, thickness=1.0,
        attenuationDistance=0.3, attenuationColor=(0.9, 0.3, 0.2), multiscatterColor=(0.8, 0.4, 0.3))
    return [basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=basenodes.Sphere(radius=1.8))]


def scattering_sphere_behind_glass():
    scene = b"<Transform translation='0 0 2'>" + shape(
        b"<PhysicalMaterial baseColor='1 1 1' metallic='0' roughness='0.1'><TransmissionMaterialExtension transmission='0.9'/>"
        b"</PhysicalMaterial>", b"<Sphere radius='0.8'/>") + b"</Transform>"
    return document(scene + shape(
        b"<PhysicalMaterial baseColor='0.9 0.8 0.7' metallic='0' roughness='0.5'>"
        b"<DiffuseTransmissionMaterialExtension diffuseTransmission='0.8'/>"
        b"<VolumeMaterialExtension thickness='1' attenuationDistance='0.3' attenuationColor='0.9 0.3 0.2'/>"
        b"<VolumeScatterMaterialExtension multiscatterColor='0.8 0.4 0.3'/></PhysicalMaterial>", SPHERE),
        b"<DirectionalLight direction='-1 0 -0.3' intensity='2' global='true'/>",
        head=b"<head><component name='X_ITE' level='1'/></head>")


VOLUME_SCATTER_SCENES = {
    'a volume with no scatter': sphere_without_scatter,
    'volume scatter': sphere_that_scatters,
    'volume scatter far': sphere_that_scatters_a_long_way,
    'two spheres that scatter': two_scattering_spheres,
    'volume scatter in the sky': scattering_sphere_under_the_sky,
    'volume scatter behind glass': scattering_sphere_behind_glass,
}
DEFINITIONS['volume scatter in the sky'] = {'ibl': 'analytic'}
SCENES.update(VOLUME_SCATTER_SCENES)


# --- X3D layer stacks and several views -------------------------------------------------------------

LAYER_RED, LAYER_GREEN, LAYER_BLUE = (255, 0, 0), (0, 255, 0), (0, 0, 255)


def glowing_layer_shape(colour, geometry=b"<Box size='4 4 4'/>"):
    """A shape lit by its own emissive colour alone."""
    red, green, blue = (value / 255.0 for value in colour)
    return (b"<Shape><Appearance><Material diffuseColor='0 0 0' emissiveColor='%g %g %g'/></Appearance>" % (red, green, blue)
            + geometry + b"</Shape>")


def layers_document(body):
    from OpenGLContext.loaders.loader import Loader

    return Loader.loads(b"<X3D version='4.0'><Scene>" + body + b"</Scene></X3D>", 'layers.x3d')


NEAR_RED = b"<Viewpoint position='0 0 10'/><Transform translation='0 0 5'>" + glowing_layer_shape(LAYER_RED) + b"</Transform>"
FAR_GREEN = b"<Transform translation='0 0 -20'>" + glowing_layer_shape(LAYER_GREEN) + b"</Transform>"


def layer_over_the_one_beneath():
    return layers_document(b"<LayerSet order='0 1'><Layer>" + FAR_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


def layer_zero_on_top():
    return layers_document(b"<LayerSet order='1 0'><Layer>" + FAR_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


def layer_left_out_of_the_order():
    return layers_document(b"<LayerSet order='0'><Layer>" + FAR_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


def hidden_layer():
    return layers_document(b"<LayerSet order='0 1'><Layer visible='false'>" + FAR_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


BIG_GREEN = b"<Transform translation='0 0 -20'>" + glowing_layer_shape(LAYER_GREEN, b"<Box size='100 100 1'/>") + b"</Transform>"


def layer_in_its_viewport():
    return layers_document(b"<LayerSet order='0 1'><Layer><Viewport containerField='viewport' clipBoundary='0.5 1 0.5 1'/>"
                           + BIG_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


def viewport_group():
    return layers_document(b"<Viewpoint position='0 0 10'/><Viewport clipBoundary='0 0.5 0 1'>" + BIG_GREEN + b"</Viewport>")


def layer_background_in_its_viewport():
    return layers_document(b"<LayerSet order='0 1'><Layer><Viewport containerField='viewport' clipBoundary='0 0.5 0 0.5'/>"
                           b"<Background skyColor='0 0 1'/></Layer></LayerSet>" + NEAR_RED)


def layer_with_its_own_viewpoint():
    aside = b"<Transform translation='100 0 0'>" + glowing_layer_shape(LAYER_GREEN) + b"</Transform>"
    return layers_document(b"<LayerSet order='0 1'><Layer><Viewpoint position='100 0 10'/>" + aside
                           + b"</Layer></LayerSet><Viewpoint position='0 0 10'/>")


def layer_with_the_default_viewpoint():
    return layers_document(b"<LayerSet order='0 1'><Layer>" + glowing_layer_shape(LAYER_GREEN) + b"</Layer></LayerSet>"
                           b"<Viewpoint position='100 100 100'/>")


def two_layers_with_two_viewpoints():
    small = b"<Box size='2 2 2'/>"
    return layers_document(
        b"<LayerSet order='0 1' activeLayer='1'><Layer><Viewpoint position='0 0 10'/><Transform translation='0 2 0'>"
        + glowing_layer_shape(LAYER_GREEN, small) + b"</Transform></Layer></LayerSet><Viewpoint position='0 0 10'/>"
        b"<Transform translation='0 -2 0'>" + glowing_layer_shape(LAYER_RED, small) + b"</Transform>")


def a_light_lights_only_its_layer():
    lit = b"<Shape><Appearance><Material diffuseColor='1 1 1'/></Appearance><Box size='4 4 4'/></Shape>"
    return layers_document(
        b"<NavigationInfo headlight='false'/><Viewpoint position='0 0 10'/><Transform translation='-3 0 0'>" + lit
        + b"</Transform><LayerSet order='0 1'><Layer><NavigationInfo headlight='false'/>"
        b"<PointLight location='0 0 10' radius='1000' global='true'/><Transform translation='3 0 0'>" + lit
        + b"</Transform></Layer></LayerSet>")


def lit_layers_with_a_headlight_each():
    sphere = b"<Shape><Appearance><Material diffuseColor='0.8 0.4 0.2' specularColor='0.5 0.5 0.5'/></Appearance><Sphere radius='1.5'/></Shape>"
    box = b"<Shape><Appearance><Material diffuseColor='0.2 0.5 0.8'/></Appearance><Box size='2 2 2'/></Shape>"
    return layers_document(
        b"<Viewpoint position='0 0 8'/><Transform translation='-1.5 0 0'>" + sphere + b"</Transform>"
        b"<LayerSet order='0 1'><Layer><NavigationInfo headlight='false'/><DirectionalLight direction='-1 -1 -1' global='true'/>"
        b"<Viewpoint position='0 0 8'/><Transform translation='1.5 0 0'>" + box + b"</Transform></Layer></LayerSet>")


def a_layer_with_fog():
    return layers_document(
        b"<Viewpoint position='0 0 10'/><Transform translation='-3 0 0'>" + glowing_layer_shape(LAYER_RED, b"<Box size='3 3 3'/>")
        + b"</Transform><LayerSet order='0 1'><Layer><Fog color='0.2 0.2 0.8' visibilityRange='15' fogType='LINEAR'/>"
        b"<Viewpoint position='0 0 10'/><Transform translation='3 0 0'>" + glowing_layer_shape(LAYER_GREEN, b"<Box size='3 3 3'/>")
        + b"</Transform></Layer></LayerSet>")


def a_transparent_layer_over_another():
    veil = (b"<Shape><Appearance><Material diffuseColor='0 0 1' transparency='0.5'/></Appearance><Box size='5 5 5'/></Shape>")
    return layers_document(b"<LayerSet order='0 1'><Layer><NavigationInfo headlight='true'/><Viewpoint position='0 0 10'/>" + veil
                           + b"</Layer></LayerSet>" + NEAR_RED)


def a_hud_over_the_scene():
    hud = glowing_layer_shape(LAYER_BLUE, b"<Rectangle2D size='20 10'/>")
    return layers_document(
        b"<LayerSet order='0 1'><LayoutLayer><Layout containerField='layout' size='20 10' sizeUnits='\"PIXEL\"' "
        b"align='\"LEFT\" \"BOTTOM\"' scaleMode='\"PIXEL\"'/>" + hud + b"</LayoutLayer></LayerSet>" + NEAR_RED)


def a_screen_group_in_pixels():
    square = glowing_layer_shape(LAYER_BLUE, b"<Rectangle2D size='10 10'/>")
    return layers_document(b"<Viewpoint position='0 0 10'/><Transform translation='0 0 -50'><ScreenGroup>" + square
                           + b"</ScreenGroup></Transform>")


def layers_of_lit_pbr_shapes():
    metal = (b"<Shape><Appearance><PhysicalMaterial baseColor='0.9 0.7 0.3' metallic='1' roughness='0.3'/></Appearance>"
             b"<Sphere radius='1.5'/></Shape>")
    return layers_document(
        b"<Viewpoint position='0 0 8'/><DirectionalLight direction='-1 -1 -1' global='true'/>"
        b"<LayerSet order='0 1'><Layer><DirectionalLight direction='1 -1 -1' global='true'/><Viewpoint position='0 0 8'/>"
        b"<Transform translation='1.5 0 0'>" + metal + b"</Transform></Layer></LayerSet>"
        b"<Transform translation='-1.5 0 0'>" + metal + b"</Transform>")


LAYER_SCENES = {
    'a layer over the one beneath': layer_over_the_one_beneath,
    'layer zero on top': layer_zero_on_top,
    'a layer left out of the order': layer_left_out_of_the_order,
    'a hidden layer': hidden_layer,
    'a layer in its viewport': layer_in_its_viewport,
    'a viewport group': viewport_group,
    'a layer background in its viewport': layer_background_in_its_viewport,
    'a layer with its own viewpoint': layer_with_its_own_viewpoint,
    'a layer with the default viewpoint': layer_with_the_default_viewpoint,
    'two layers with two viewpoints': two_layers_with_two_viewpoints,
    'a light lights only its layer': a_light_lights_only_its_layer,
    'lit layers with lights of their own': lit_layers_with_a_headlight_each,
    'a layer with fog': a_layer_with_fog,
    'a transparent layer over another': a_transparent_layer_over_another,
    'a hud over the scene': a_hud_over_the_scene,
    'a screen group in pixels': a_screen_group_in_pixels,
    'layers of lit pbr shapes': layers_of_lit_pbr_shapes,
}
SCENES.update(LAYER_SCENES)


def pickable_layer(pickable='true'):
    """A green box in a layer over a red box that fills the view: a click at the middle is on the layer, one at a corner is not."""
    return layers_document(
        b"<LayerSet order='0 1'><Layer pickable='" + pickable.encode() + b"'><Group>"
        + glowing_layer_shape(LAYER_GREEN, b"<Box size='2 2 2'/>") + b"</Group></Layer></LayerSet>"
        b"<Viewpoint position='0 0 10'/><Group><Transform translation='0 0 5'>" + glowing_layer_shape(LAYER_RED)
        + b"</Transform></Group>")


LAYER_PICK_SCENES = {
    'a pickable layer over the world': lambda: pickable_layer('true'),
    'a layer that is not pickable': lambda: pickable_layer('false'),
}


# --- Several views ---------------------------------------------------------------------------------

def quad_views_context(arrangement='quad', unlayered=False, wireframe=False):
    """A context class whose window is split into views (three along the axes and one perspective for ``quad``).

    ``unlayered`` styles the three orthographic views without layers, and ``wireframe`` draws them as edges.
    """
    import dataclasses

    from OpenGLContext.context import MultiViewContext

    class Views(MultiViewContext):
        def setupViews(self):
            for view in self.startViews(arrangement=arrangement, chrome=False).views:
                if unlayered and not view.windowView:
                    view.style = dataclasses.replace(view.style, layers=False)
                if wireframe and not view.windowView:
                    view.style = dataclasses.replace(view.style, wireframe=True)

    return Views


def views_of_a_lit_scene():
    return [sun(), basenodes.Transform(translation=(-1.2, 0, 0), children=[lit(basenodes.Box(size=(1.6, 1.6, 1.6)))]),
            basenodes.Transform(translation=(1.2, 0.4, 0), children=[lit(basenodes.Sphere(radius=0.9), (0.2, 0.6, 0.9))]),
            basenodes.Viewpoint(position=(0, 0, 8), fieldOfView=0.9)]


def views_of_a_screen_group():
    return layers_document(b"<Viewpoint position='0 0 10'/><ScreenGroup>" + glowing_layer_shape(
        LAYER_BLUE, b"<Rectangle2D size='6 6'/>") + b"</ScreenGroup>")


def views_with_a_hud_layer():
    hud = glowing_layer_shape(LAYER_BLUE, b"<Rectangle2D size='20 10'/>")
    return layers_document(
        b"<LayerSet order='0 1'><LayoutLayer><Layout containerField='layout' size='20 10' sizeUnits='\"PIXEL\"' "
        b"align='\"LEFT\" \"BOTTOM\"' scaleMode='\"PIXEL\"'/>" + hud + b"</LayoutLayer></LayerSet>" + NEAR_RED)


def views_of_glass_and_a_veil():
    """A blended sphere in front of a box that is behind it along the z axis."""
    return [sun(), basenodes.Viewpoint(position=(0, 0, 8), fieldOfView=0.9),
            basenodes.Transform(translation=(0, 0, -2), children=[lit(basenodes.Box(size=(3.0, 3.0, 1.0)), (0.1, 0.6, 0.2))]),
            lit(basenodes.Sphere(radius=1.2), (0.9, 0.1, 0.1), transparency=0.5)]


def views_of_a_shadow():
    floor = basenodes.Transform(translation=(0, -1.5, 0), children=[lit(basenodes.Box(size=(9, 0.2, 9)), (0.7, 0.7, 0.7))])
    return [basenodes.DirectionalLight(direction=(0, -1, 0), intensity=1.5, shadowMapResolution=256), floor,
            basenodes.Transform(translation=(0, 0, 0), children=[lit(basenodes.Sphere(radius=0.9), (0.8, 0.3, 0.2))]),
            basenodes.Viewpoint(position=(0, 3, 7), orientation=(1, 0, 0, -0.4), fieldOfView=1.0)]


#: A blended sphere over a box in each view.  Desktop GL draws the sphere black in a window of several views, which the parity scenes leave out.
BLENDED_VIEW_SCENE = views_of_glass_and_a_veil

VIEW_SCENES = {
    'quad views in wireframe': views_of_a_lit_scene,
    'quad views of a lit scene': views_of_a_lit_scene,
    'quad views of a screen group': views_of_a_screen_group,
    'quad views of a hud layer': views_with_a_hud_layer,
    'quad views without layers': views_with_a_hud_layer,
    'quad views of a shadow': views_of_a_shadow,
}
CONTEXTS = {
    'quad views in wireframe': lambda: quad_views_context(wireframe=True),
    'quad views of a lit scene': quad_views_context,
    'quad views of a screen group': quad_views_context,
    'quad views of a hud layer': quad_views_context,
    'quad views without layers': lambda: quad_views_context(unlayered=True),
    'quad views of a shadow': quad_views_context,
}
SIZES = {name: (128, 128) for name in VIEW_SCENES}
WIRE_SCENES['quad views in wireframe'] = views_of_a_lit_scene
SCENES.update(VIEW_SCENES)


# --- GeneratedCubeMapTexture and RenderedTexture ----------------------------------------------------

def generated_document(body, camera=b"<Viewpoint position='0 0 2.4'/>", headlight=b'false'):
    from OpenGLContext.loaders.loader import Loader

    return Loader.loads(b"<X3D version='4.1'><Scene><Background skyColor='0 0 0'/>" + camera + b"<NavigationInfo headlight='" + headlight + b"'/>"
                        + body + b"</Scene></X3D>", 'generated.x3d')


SQUARE_SHEET = (b"<IndexedTriangleSet index='0 1 2 0 2 3' solid='false'><Coordinate point='-1 -1 0 1 -1 0 1 1 0 -1 1 0'/>"
                b"<TextureCoordinate point='0 0 1 0 1 1 0 1'/></IndexedTriangleSet>")


def backdrop_wall(colour, z, name=b'Wall'):
    return (b"<Transform translation='0 0 %s'><Shape><Appearance><UnlitMaterial DEF='%s' emissiveColor='%s'/></Appearance>"
            b"<Box size='40 40 0.1'/></Shape></Transform>" % (z, name, colour))


def cube_mirror(update=b'ALWAYS', size=b'64'):
    return (b"<Shape><Appearance><UnlitMaterial emissiveColor='1 1 1'/><GeneratedCubeMapTexture DEF='Cube' size='" + size
            + b"' update='" + update + b"'/></Appearance>" + SQUARE_SHEET + b"</Shape>")


def a_generated_cube_reflects_the_scene():
    return generated_document(cube_mirror() + backdrop_wall(b'0 1 0', b'6'))


def a_generated_cube_that_stays_at_none():
    return generated_document(cube_mirror(b'NONE') + backdrop_wall(b'0 1 0', b'6'))


def a_generated_cube_on_a_sphere():
    """A sphere that reflects the walls around it: red behind the camera, blue to the left, green ahead."""
    sphere = (b"<Shape><Appearance><UnlitMaterial emissiveColor='1 1 1'/><GeneratedCubeMapTexture size='64' update='ALWAYS'/>"
              b"</Appearance><Sphere radius='0.8'/></Shape>")
    walls = (b"<Transform translation='0 0 6'><Shape><Appearance><UnlitMaterial emissiveColor='1 0 0'/></Appearance>"
             b"<Box size='40 40 0.1'/></Shape></Transform>"
             b"<Transform translation='-6 0 0'><Shape><Appearance><UnlitMaterial emissiveColor='0 0 1'/></Appearance>"
             b"<Box size='0.1 40 40'/></Shape></Transform>"
             b"<Transform translation='0 0 -6'><Shape><Appearance><UnlitMaterial emissiveColor='0 1 0'/></Appearance>"
             b"<Box size='40 40 0.1'/></Shape></Transform>"
             b"<Transform translation='0 6 0'><Shape><Appearance><UnlitMaterial emissiveColor='1 1 0'/></Appearance>"
             b"<Box size='40 0.1 40'/></Shape></Transform>")
    return generated_document(sphere + walls, camera=b"<Viewpoint position='0 0 3' fieldOfView='1.0'/>")


def a_generated_cube_on_a_lit_sphere():
    sphere = (b"<Shape><Appearance><PhysicalMaterial baseColor='0.9 0.9 0.9' metallic='0' roughness='0.5'/>"
              b"<GeneratedCubeMapTexture size='32' update='ALWAYS'/></Appearance><Sphere radius='0.8'/></Shape>")
    walls = (b"<Transform translation='0 0 6'><Shape><Appearance><UnlitMaterial emissiveColor='1 0.3 0.1'/></Appearance>"
             b"<Box size='40 40 0.1'/></Shape></Transform>")
    return generated_document(b"<DirectionalLight direction='-1 -1 -1' global='true'/>" + sphere + walls,
                              camera=b"<Viewpoint position='0 0 3' fieldOfView='1.0'/>")


def picture_sheet(fields=b'', children=b'', material=b"<UnlitMaterial emissiveColor='1 1 1'/>", width=b'32'):
    return (b"<Shape><Appearance>" + material + b"<RenderedTexture width='" + width + b"' height='" + width
            + b"' update='ALWAYS' " + fields + b">" + children + b"</RenderedTexture></Appearance>" + SQUARE_SHEET + b"</Shape>")


def a_rendered_texture_from_a_viewpoint():
    body = (picture_sheet(children=b"<Viewpoint containerField='viewpoint' position='0 0 1' orientation='0 1 0 3.14159'/>")
            + backdrop_wall(b'0 0 1', b'6') + backdrop_wall(b'1 0 0', b'-6', b'Back'))
    return generated_document(body)


def a_rendered_texture_of_its_own_scene():
    inner = (b"<Group containerField='scene'><Transform translation='0 0 -3'><Shape><Appearance><UnlitMaterial emissiveColor='1 1 0'/>"
             b"</Appearance><Box size='40 40 0.1'/></Shape></Transform></Group>")
    return generated_document(picture_sheet(children=inner) + backdrop_wall(b'1 0 0', b'-6'))


def a_rendered_texture_with_its_own_background():
    return generated_document(picture_sheet(children=b"<Background containerField='background' skyColor='0 0 1'/>"))


def a_rendered_texture_of_the_camera_view():
    """A picture of the scene from the camera's place, on a sheet that is left out of it."""
    return generated_document(picture_sheet() + backdrop_wall(b'0.2 0.8 0.4', b'-4') + b"<Transform translation='0.5 0.5 -2'>"
                              + glowing_layer_shape(LAYER_RED, b"<Sphere radius='0.7'/>") + b"</Transform>")


def a_minified_rendered_texture():
    """A 64 pixel picture of thin stripes on a sheet ten pixels across: the picture's mip levels are read."""
    stripes = b''.join(
        b"<Transform translation='%g 0 -3'>" % (-1.4 + 0.2 * index) + glowing_layer_shape(
            LAYER_GREEN if index % 2 else LAYER_RED, b"<Box size='0.1 4 0.1'/>") + b"</Transform>" for index in range(15))
    return generated_document(
        b"<Transform scale='0.35 0.35 1'>" + picture_sheet(
            children=b"<Viewpoint containerField='viewpoint' position='0 0 0'/>", width=b'64') + b"</Transform>"
        b"<Transform translation='0 0 -8'>" + glowing_layer_shape(LAYER_BLUE, b"<Box size='60 60 0.1'/>") + b"</Transform>" + stripes,
        camera=b"<Viewpoint position='0 0 4' fieldOfView='0.8'/>")


GENERATED_SCENES = {
    'a generated cube map reflects the scene': a_generated_cube_reflects_the_scene,
    'a generated cube map left at none': a_generated_cube_that_stays_at_none,
    'a generated cube map on a sphere': a_generated_cube_on_a_sphere,
    'a generated cube map on a lit sphere': a_generated_cube_on_a_lit_sphere,
    'a rendered texture from a viewpoint': a_rendered_texture_from_a_viewpoint,
    'a rendered texture of its own scene': a_rendered_texture_of_its_own_scene,
    'a rendered texture with its own background': a_rendered_texture_with_its_own_background,
    'a rendered texture of the camera view': a_rendered_texture_of_the_camera_view,
    'a minified rendered texture': a_minified_rendered_texture,
}
SCENES.update(GENERATED_SCENES)


def environment_walls():
    """Three walls round the origin in three colours, in front of, to the right of and above the camera's view of the middle."""
    return b''.join(
        b"<Transform translation='%s'><Shape><Appearance><UnlitMaterial emissiveColor='%s'/></Appearance><Box size='%s'/></Shape></Transform>"
        % (place, colour, size) for place, colour, size in (
            (b'0 0 8', b'1 0.2 0.1', b'30 30 0.1'), (b'8 0 0', b'0.1 0.3 1', b'0.1 30 30'), (b'0 8 0', b'0.9 0.9 0.2', b'30 0.1 30')))


def generated_environment(light_fields=b'', material=b"<PhysicalMaterial baseColor='1 1 1' roughness='0.6' metallic='0'/>"):
    """A sphere among three coloured walls, lit by an EnvironmentLight whose environment is a cube drawn from the middle."""
    light = (b"<EnvironmentLight " + light_fields + b"><GeneratedCubeMapTexture containerField='specularTexture' "
             b"update='ALWAYS' size='32'/></EnvironmentLight>")
    sphere = b"<Shape><Appearance>" + material + b"</Appearance><Sphere/></Shape>"
    return generated_document(light + environment_walls() + sphere, camera=b"<Viewpoint position='0 0 4'/>")


def generated_environment_turned_and_scaled():
    return generated_environment(b"intensity='0.5' rotation='0 1 0 1.2'")


def generated_environment_of_a_metal():
    return generated_environment(material=b"<PhysicalMaterial baseColor='0.9 0.9 0.9' roughness='0.2' metallic='1'/>")


GENERATED_ENVIRONMENT_SCENES = {
    'a generated cube map as the environment': generated_environment,
    'a generated environment turned and scaled': generated_environment_turned_and_scaled,
    'a generated environment of a metal': generated_environment_of_a_metal,
}
for _name in GENERATED_ENVIRONMENT_SCENES:
    DEFINITIONS[_name] = {'ibl': 'full'}
SCENES.update(GENERATED_ENVIRONMENT_SCENES)


# --- Skinned meshes -----------------------------------------------------------------------------------

def skinned_bar(pose=None, material=None, rings=9, height=4.0, three_joints=False):
    """A square bar standing on the y axis, skinned to joints at its base, middle and top.

    The vertices of the lower third follow joint 0, the upper third joint 1, and the rings between
    blend the two; ``pose`` is the list of joint matrices (row-vector, 4 by 4) the mesh is posed
    with, or None to leave it unposed.  With ``three_joints`` the top third follows joint 2 and the
    bar blends through the middle.
    """
    half = 0.6
    corners = [(-half, -half), (half, -half), (half, half), (-half, half)]
    outward = [(0, -1), (1, 0), (0, 1), (-1, 0)]
    positions, normals, tangents, texcoords, joints, weights = [], [], [], [], [], []
    for ring in range(rings):
        along = ring / (rings - 1)
        y = (along - 0.5) * height
        blend = float(np.clip((along - 0.35) / 0.3, 0.0, 1.0))
        for side in range(4):
            for corner, (x, z) in enumerate((corners[side], corners[(side + 1) % 4])):
                positions.append((x, y, z))
                normals.append((outward[side][0], 0.0, outward[side][1]))
                tangents.append((-outward[side][1], 0.0, outward[side][0], -1.0))
                texcoords.append((corner, along))
                if three_joints:
                    joints.append((0, 1, 2, 0))
                    weights.append((max(0.0, 1.0 - 2.0 * along), 1.0 - abs(2.0 * along - 1.0), max(0.0, 2.0 * along - 1.0), 0.0))
                else:
                    joints.append((0, 1, 0, 0))
                    weights.append((1.0 - blend, blend, 0.0, 0.0))
    indices = []
    for ring in range(rings - 1):
        for side in range(4):
            a = ring * 8 + side * 2
            b = (ring + 1) * 8 + side * 2
            indices += [a, b + 1, a + 1, a, b, b + 1]
    mesh = PBRMesh(
        positions=np.array(positions, 'f'), normals=np.array(normals, 'f'), tangents=np.array(tangents, 'f'),
        texcoords=np.array(texcoords, 'f'),
        indices=np.array(indices, 'u4'), skin_joints=np.array(joints, 'u4'), skin_weights=np.array(weights, 'f'))
    if pose is not None:
        mesh.set_skin_matrices(np.array(pose, dtype=np.float64))
    material = material or basenodes.PhysicalMaterial(baseColor=(0.8, 0.5, 0.2), metallic=0.0, roughness=0.5)
    return basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=mesh)


def bar_camera():
    """A view that fills the picture with a bar four units tall."""
    return basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=0.8)


def bend(angle, about=(0.0, 0.0, 0.0), slide=(0.0, 0.0, 0.0)):
    """A row-vector joint matrix that turns by ``angle`` about the z axis through ``about`` and then slides."""
    cos, sin = np.cos(angle), np.sin(angle)
    turn = np.eye(4)
    turn[:2, :2] = ((cos, sin), (-sin, cos))
    before = np.eye(4)
    before[3, :3] = -np.asarray(about)
    after = np.eye(4)
    after[3, :3] = np.asarray(about) + np.asarray(slide)
    return before @ turn @ after


def a_skinned_bar_bent_at_the_middle():
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)])]


def a_skinned_bar_before_it_is_posed():
    return [bar_camera(), sun(), skinned_bar(None)]


def a_skinned_bar_in_the_rest_pose():
    return [bar_camera(), sun(), skinned_bar([np.eye(4), np.eye(4)])]


def a_skinned_bar_with_three_joints():
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.5, slide=(0.3, 0.0, 0.0)), bend(-0.7, about=(0.0, 1.0, 0.0))], three_joints=True)]


def a_moved_skinned_bar():
    return [bar_camera(), sun(), basenodes.Transform(translation=(0.8, -0.3, 0), rotation=(0, 1, 0, 0.7), scale=(1.2, 0.8, 1.0), children=[
        skinned_bar([np.eye(4), bend(-0.8, slide=(0, 0.2, 0))])])]


def two_skinned_bars_in_two_poses():
    """One shape's mesh posed twice over: two bars of their own meshes beside each other."""
    left = basenodes.Transform(translation=(-1.2, 0, 0), children=[skinned_bar([np.eye(4), bend(0.9)])])
    right = basenodes.Transform(translation=(1.2, 0, 0), children=[skinned_bar([np.eye(4), bend(-0.5)])])
    return [bar_camera(), sun(), left, right]


def a_skinned_bar_with_a_normal_map():
    texture = basenodes.PixelTexture(image=[2, 2, 3, 0x8080FF, 0xB0B0FF, 0x5050FF, 0x8080FF])
    material = basenodes.PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.5, normalTexture=texture)
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)], material=material)]


def a_skinned_bar_with_a_texture():
    texture = basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    material = basenodes.PhysicalMaterial(baseColor=(1, 1, 1), metallic=0.0, roughness=0.5, baseTexture=texture)
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)], material=material)]


def a_skinned_bar_in_glass():
    material = basenodes.PhysicalMaterial(baseColor=(0.2, 0.7, 0.9), metallic=0.0, roughness=0.3, transparency=0.5)
    return [bar_camera(), sun(), lit(basenodes.Box(size=(3, 3, 3)), (0.1, 0.6, 0.2)), skinned_bar([np.eye(4), bend(0.9)], material=material)]


def the_shadow_of_a_skinned_bar():
    bar = skinned_bar([np.eye(4), bend(1.1, about=(0.0, 0.0, 0.0))])
    bar.castShadow = True
    return shadow_ground(basenodes.Transform(translation=(0, -0.5, 0), children=[bar]))


def skinned_bars_of_their_own(count=6):
    """``count`` bars, each its own geometry with the same vertices, joints and weights, each in a pose of its own."""
    shapes = [basenodes.Transform(translation=(-3.0 + 1.2 * index, 0.0, 0.0), scale=(0.5, 0.5, 0.5), children=[
        skinned_bar([np.eye(4), bend(0.2 * index)])]) for index in range(count)]
    return [basenodes.Viewpoint(position=(0, 0, 9), fieldOfView=0.8), sun(), *shapes]


def the_shadows_of_skinned_bars_of_their_own(count=5):
    """Bars of one build, each in a pose of its own, casting onto a floor."""
    bars = []
    for index in range(count):
        bar = skinned_bar([np.eye(4), bend(0.25 * index - 0.4)])
        bar.castShadow = True
        bars.append(basenodes.Transform(translation=(-3.0 + 1.5 * index, -0.5, 0.2 * index), scale=(0.5, 0.5, 0.5), children=[bar]))
    return shadow_ground(*bars)


SKIN_SCENES = {
    'six skinned bars of their own in six poses': skinned_bars_of_their_own,
    'the shadows of skinned bars of their own': the_shadows_of_skinned_bars_of_their_own,
    'a skinned bar bent at the middle': a_skinned_bar_bent_at_the_middle,
    'a skinned bar before it is posed': a_skinned_bar_before_it_is_posed,
    'a skinned bar in the rest pose': a_skinned_bar_in_the_rest_pose,
    'a skinned bar of three joints': a_skinned_bar_with_three_joints,
    'a moved skinned bar': a_moved_skinned_bar,
    'two skinned bars in two poses': two_skinned_bars_in_two_poses,
    'a skinned bar with a normal map': a_skinned_bar_with_a_normal_map,
    'a skinned bar with a texture': a_skinned_bar_with_a_texture,
    'a skinned bar of glass': a_skinned_bar_in_glass,
    'the shadow of a skinned bar': the_shadow_of_a_skinned_bar,
}
SCENES.update(SKIN_SCENES)


def a_skinned_bar_in_wireframe():
    """A bar bent at the middle drawn as the edges of its triangles, in its pose."""
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)])]


def a_skinned_bar_as_points():
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)])]


def a_skinned_bar_in_wireframe_of_two_poses():
    """Two bars sharing the pose of one palette range each, drawn as edges: each in its own pose."""
    first = basenodes.Transform(translation=(-1.6, 0, 0), children=[skinned_bar([np.eye(4), bend(0.9)])])
    second = basenodes.Transform(translation=(1.6, 0, 0), children=[skinned_bar([np.eye(4), bend(-0.6)])])
    return [bar_camera(), sun(), first, second]


def skinned_placements(pose, count=3):
    """One skinned bar put down ``count`` times along x, a little smaller each time."""
    from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices

    bar = skinned_bar(pose)
    where = np.stack([np.linspace(-2.4, 2.4, count), np.zeros(count), np.linspace(0.0, -1.0, count)], axis=1)
    scale = np.linspace(1.0, 0.7, count)[:, None].repeat(3, 1)
    return InstancedShape(geometry=bar.geometry, appearance=bar.appearance, placements=placement_matrices(translations=where, scales=scale))


def a_skinned_bar_at_three_placements():
    return [basenodes.Viewpoint(position=(0, 0, 9), fieldOfView=0.8), sun(), skinned_placements([np.eye(4), bend(0.9)])]


def a_skinned_bar_at_three_placements_before_it_is_posed():
    return [basenodes.Viewpoint(position=(0, 0, 9), fieldOfView=0.8), sun(), skinned_placements(None)]


def five_skinned_bars_of_one_mesh():
    """Five shapes that share one posed mesh: one instanced draw, each bar in the one pose."""
    bar = skinned_bar([np.eye(4), bend(0.9)])
    shapes = [basenodes.Transform(translation=(-2.4 + 1.2 * index, 0.0, -0.4 * index), scale=(0.6, 0.6, 0.6), children=[
        basenodes.Shape(appearance=bar.appearance, geometry=bar.geometry)]) for index in range(5)]
    return [basenodes.Viewpoint(position=(0, 0, 9), fieldOfView=0.8), sun(), *shapes]


def the_shadow_of_a_skinned_bar_at_three_placements():
    ground = basenodes.Transform(translation=(0, -2.5, 0), children=[skinned_placements([np.eye(4), bend(0.9)])])
    return shadow_ground(ground)


SKIN_PLACEMENT_SCENES = {
    'a skinned bar in wireframe': a_skinned_bar_in_wireframe,
    'points of a skinned bar': a_skinned_bar_as_points,
    'a skinned bar in wireframe of two poses': a_skinned_bar_in_wireframe_of_two_poses,
    'a skinned bar at three placements': a_skinned_bar_at_three_placements,
    'a skinned bar at three placements before it is posed': a_skinned_bar_at_three_placements_before_it_is_posed,
    'the shadow of a skinned bar at three placements': the_shadow_of_a_skinned_bar_at_three_placements,
    'five skinned bars of one mesh': five_skinned_bars_of_one_mesh,
}
SCENES.update(SKIN_PLACEMENT_SCENES)
DEFINITIONS['a skinned bar in wireframe'] = {'shading': 'wireframe'}
DEFINITIONS['points of a skinned bar'] = {'shading': 'point'}
DEFINITIONS['a skinned bar in wireframe of two poses'] = {'shading': 'wireframe'}
DEFINITIONS['the shadow of a skinned bar at three placements'] = {'shadowCascades': 2}
WIRE_SCENES['a skinned bar in wireframe'] = a_skinned_bar_in_wireframe
WIRE_SCENES['points of a skinned bar'] = a_skinned_bar_as_points
WIRE_SCENES['a skinned bar in wireframe of two poses'] = a_skinned_bar_in_wireframe_of_two_poses


def pick_a_skinned_bar():
    """A bar bent at its middle in front of a wall: the points over the bent bar find it, and those over where it stood at rest find the wall."""
    wall = basenodes.Transform(translation=(0.0, 0.0, -3.0), children=[lit(basenodes.Box(size=(14.0, 10.0, 0.2)), (0.5, 0.5, 0.6))])
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)]), wall]


PICK_SCENES['a skinned bar'] = pick_a_skinned_bar
PICK_POINTS['a skinned bar'] = [(x, y) for y in range(6, 96, 12) for x in range(6, 96, 12)]


# --- FogCoordinate, LocalFog, ClipPlane, LightGrid and Billboard -------------------------------------

SUN_DOCUMENT = b"<DirectionalLight direction='-1 -1 -1' global='true'/>"


def document_ball(place=b'0 0 0', radius=b'1.2', material=b"<Material diffuseColor='0.8 0.8 0.8'/>"):
    return (b"<Transform translation='" + place + b"'><Shape><Appearance>" + material + b"</Appearance><Sphere radius='"
            + radius + b"'/></Shape></Transform>")


def a_local_fog_fogs_its_group():
    """A red local fog over the left ball, the scene's blue fog over the right one."""
    body = (SUN_DOCUMENT + b"<Fog color='0 0 1' visibilityRange='14'/>"
            + b"<Group><LocalFog color='1 0 0' visibilityRange='9'/>" + document_ball(b'-2.2 0 0') + b"</Group>" + document_ball(b'2.2 0 -2'))
    return generated_document(body, camera=b"<Viewpoint position='0 0 8'/>")


def a_local_fog_of_no_range_clears_the_fog():
    body = (SUN_DOCUMENT + b"<Fog color='0 0 1' visibilityRange='10'/>"
            + b"<Group><LocalFog color='1 0 0' visibilityRange='0'/>" + document_ball(b'-2.2 0 0') + b"</Group>" + document_ball(b'2.2 0 0'))
    return generated_document(body, camera=b"<Viewpoint position='0 0 6'/>")


def nested_local_fogs():
    body = (SUN_DOCUMENT + b"<Group><LocalFog color='1 0 0' visibilityRange='9'/>" + document_ball(b'-2.2 0 0')
            + b"<Group><LocalFog color='0 1 0' fogType='EXPONENTIAL' visibilityRange='9'/>" + document_ball(b'2.2 0 0') + b"</Group></Group>")
    return generated_document(body, camera=b"<Viewpoint position='0 0 6'/>")


def a_disabled_local_fog():
    body = (SUN_DOCUMENT + b"<Group><LocalFog color='1 0 0' visibilityRange='6' enabled='false'/>" + document_ball(b'-2.2 0 0') + b"</Group>"
            + b"<Fog color='0 0 1' fogType='EXPONENTIAL' visibilityRange='12'/>" + document_ball(b'2.2 0 0'))
    return generated_document(body, camera=b"<Viewpoint position='0 0 6'/>")


def a_local_fog_on_a_physical_material():
    metal = b"<PhysicalMaterial baseColor='0.9 0.8 0.5' metallic='1' roughness='0.3'/>"
    body = (SUN_DOCUMENT + b"<Group><LocalFog color='0.8 0.8 0.9' visibilityRange='10'/>" + document_ball(b'-2.2 0 0', material=metal) + b"</Group>"
            + document_ball(b'2.2 0 0', material=metal))
    return generated_document(body, camera=b"<Viewpoint position='0 0 6'/>")


def a_local_fog_over_a_moved_group():
    """A group's scale is the fog's: the range 3 under a scale of 4 is 12 units."""
    cube = b"<Shape><Appearance><Material diffuseColor='0.8 0.8 0.8'/></Appearance><Box size='0.5 0.5 0.5'/></Shape>"
    body = (SUN_DOCUMENT + b"<Transform scale='4 4 4' translation='-2.2 0 0'><LocalFog color='1 0.5 0' visibilityRange='3'/>"
            + cube + b"</Transform>" + document_ball(b'2.2 0 0'))
    return generated_document(body, camera=b"<Viewpoint position='0 0 6'/>")


FOG_SCENES = {
    'a local fog fogs its group': a_local_fog_fogs_its_group,
    'a local fog of no range': a_local_fog_of_no_range_clears_the_fog,
    'nested local fogs': nested_local_fogs,
    'a disabled local fog': a_disabled_local_fog,
    'a local fog on a metal': a_local_fog_on_a_physical_material,
    'a local fog under a scale': a_local_fog_over_a_moved_group,
}
SCENES.update(FOG_SCENES)


def fogged_sheet(coordinates=b'0 1 1 0', geometry=None, material=b"<Material diffuseColor='0 0 0' emissiveColor='1 0 0'/>"):
    sheet = geometry or (b"<IndexedTriangleSet index='0 1 2 0 2 3' solid='false'><Coordinate point='-2 -2 0 2 -2 0 2 2 0 -2 2 0'/>"
                         b"<FogCoordinate depth='" + coordinates + b"'/></IndexedTriangleSet>")
    return b"<Shape><Appearance>" + material + b"</Appearance>" + sheet + b"</Shape>"


def a_fog_coordinate_fogs_the_surface():
    return generated_document(b"<Fog color='0 0 1' visibilityRange='1000'/>" + fogged_sheet(), camera=b"<Viewpoint position='0 0 5'/>")


def a_fog_coordinate_of_a_face_set():
    faces = (b"<IndexedFaceSet coordIndex='0 1 4 3 -1 1 2 5 4 -1' solid='false'><Coordinate point='-3 -2 0 0 -2 0 3 -2 0 -3 2 0 0 2 0 3 2 0'/>"
             b"<FogCoordinate depth='0 0.5 1 0 0.5 1'/></IndexedFaceSet>")
    return generated_document(b"<Fog color='0 0.6 0.2' visibilityRange='1000'/>" + fogged_sheet(geometry=faces),
                              camera=b"<Viewpoint position='0 0 6'/>")


def a_fog_coordinate_with_a_depth_for_a_few():
    """Three depths for four coordinates: the last is the fourth coordinate's."""
    return generated_document(b"<Fog color='0 0 1' fogType='EXPONENTIAL' visibilityRange='1000'/>" + fogged_sheet(b'0 0.6 1'),
                              camera=b"<Viewpoint position='0 0 5'/>")


def a_fog_coordinate_with_no_fog():
    """The depths fog nothing where the scene has no fog."""
    return generated_document(fogged_sheet(), camera=b"<Viewpoint position='0 0 5'/>")


def a_fog_coordinate_under_a_local_fog():
    body = b"<Group><LocalFog color='1 1 0' visibilityRange='1000'/>" + fogged_sheet() + b"</Group>"
    return generated_document(b"<Fog color='0 0 1' visibilityRange='1000'/>" + body, camera=b"<Viewpoint position='0 0 5'/>")


def a_lit_fog_coordinate():
    return generated_document(SUN_DOCUMENT + b"<Fog color='0.2 0.2 1' visibilityRange='1000'/>"
                              + fogged_sheet(b'1 0.3 0.3 1', material=b"<Material diffuseColor='0.8 0.4 0.2'/>"),
                              camera=b"<Viewpoint position='0 0 5'/>")


FOG_COORDINATE_SCENES = {
    'a fog coordinate fogs the surface': a_fog_coordinate_fogs_the_surface,
    'a fog coordinate of a face set': a_fog_coordinate_of_a_face_set,
    'a fog coordinate with a depth for a few': a_fog_coordinate_with_a_depth_for_a_few,
    'a fog coordinate with no fog': a_fog_coordinate_with_no_fog,
    'a fog coordinate under a local fog': a_fog_coordinate_under_a_local_fog,
    'a lit fog coordinate': a_lit_fog_coordinate,
}
SCENES.update(FOG_COORDINATE_SCENES)


def clipped_group(plane, body, attributes=b'', plane_fields=b''):
    return b"<Group><ClipPlane plane='" + plane + b"' " + plane_fields + b"/>" + body + b"</Group>"


def a_clip_plane_cuts_its_group():
    """The left half of a ball is cut away; a box beside the group is not."""
    body = (SUN_DOCUMENT + clipped_group(b'1 0 0 0', document_ball(b'0 0 0', b'1.6'))
            + b"<Transform translation='0 -2.4 0'><Shape><Appearance><Material diffuseColor='0.3 0.7 0.3'/></Appearance>"
              b"<Box size='3 0.6 1'/></Shape></Transform>")
    return generated_document(body, camera=b"<Viewpoint position='0 0 6'/>")


def a_clip_plane_in_a_moved_group():
    """The plane is in the group's own frame, which is turned, moved and scaled."""
    inner = (b"<Transform translation='0.5 0 0' rotation='0 0 1 0.6' scale='1.0 1.5 1.0'><ClipPlane plane='0 1 0 0.3'/>"
             + document_ball(b'0 0 0', b'1.2') + b"</Transform>")
    return generated_document(SUN_DOCUMENT + inner, camera=b"<Viewpoint position='0 0 6'/>")


def two_nested_clip_planes():
    nested = (b"<Group><ClipPlane plane='1 0 0 0.2'/><Group><ClipPlane plane='0 1 0 0.2'/>"
              + document_ball(b'0 0 0', b'1.6') + b"</Group></Group>")
    return generated_document(SUN_DOCUMENT + nested, camera=b"<Viewpoint position='0 0 6'/>")


def a_disabled_clip_plane():
    body = clipped_group(b'1 0 0 0', document_ball(b'0 0 0', b'1.6'), plane_fields=b"enabled='false'")
    return generated_document(SUN_DOCUMENT + body, camera=b"<Viewpoint position='0 0 6'/>")


def a_clipped_physical_material():
    metal = b"<PhysicalMaterial baseColor='0.9 0.8 0.5' metallic='1' roughness='0.3'/>"
    body = clipped_group(b'0.6 0.8 0 0.1', document_ball(b'0 0 0', b'1.6', material=metal))
    return generated_document(SUN_DOCUMENT + body, camera=b"<Viewpoint position='0 0 6'/>")


def a_clipped_glass_ball():
    glass = b"<PhysicalMaterial baseColor='0.8 0.9 1' metallic='0' roughness='0.1' transparency='0.6'/>"
    body = (b"<Transform translation='0 0 -2'><Shape><Appearance><Material diffuseColor='0.9 0.2 0.2'/></Appearance>"
            b"<Box size='6 6 0.2'/></Shape></Transform>" + clipped_group(b'1 0 0 0', document_ball(b'0 0 0', b'1.6', material=glass)))
    return generated_document(SUN_DOCUMENT + body, camera=b"<Viewpoint position='0 0 6'/>")


def a_clipped_shadow():
    """A ball with its left half clipped away above a floor: the shadow is of the half that is left."""
    floor = (b"<Transform translation='0 -2 0'><Shape><Appearance><Material diffuseColor='0.7 0.7 0.7'/></Appearance>"
             b"<Box size='9 0.2 9'/></Shape></Transform>")
    sun_light = b"<DirectionalLight direction='0 -1 0' intensity='1.5' global='true' shadows='true' shadowMapResolution='256'/>"
    body = sun_light + floor + clipped_group(b'1 0 0 0', document_ball(b'0 0 0', b'1.2'))
    return generated_document(body, camera=b"<Viewpoint position='0 6 6' orientation='1 0 0 -0.78' fieldOfView='1.0'/>")


CLIP_SCENES = {
    'a clip plane cuts its group': a_clip_plane_cuts_its_group,
    'a clip plane in a moved group': a_clip_plane_in_a_moved_group,
    'two nested clip planes': two_nested_clip_planes,
    'a disabled clip plane': a_disabled_clip_plane,
    'a clipped metal': a_clipped_physical_material,
    'a clipped glass ball': a_clipped_glass_ball,
    'a clipped shadow': a_clipped_shadow,
}
SCENES.update(CLIP_SCENES)
DEFINITIONS['a clipped glass ball'] = {'transmission': 'full'}
DEFINITIONS['a clipped shadow'] = {'shadowCascades': 2}


def baked_grid(**fields):
    """A 3 by 3 by 3 grid of samples three units apart centred on the origin: dark to the left and bright to the right, lit from above."""
    from OpenGLContext.scenegraph.lightgrid import LightGrid

    coordinates = np.array([(x, y, z) for z in range(3) for y in range(3) for x in range(3)], dtype=np.float32)
    ambient = np.stack([0.1 + 0.4 * coordinates[:, 0] / 2.0, 0.2 + 0.0 * coordinates[:, 0], 0.5 - 0.2 * coordinates[:, 0] / 2.0], axis=1)
    directional = np.stack([0.6 + 0.0 * coordinates[:, 0], 0.5 * coordinates[:, 1] / 2.0, 0.1 * coordinates[:, 2]], axis=1)
    direction = np.tile((0.0, 0.8, 0.6), (27, 1)).astype(np.float32)
    return LightGrid(origin=(-3, -3, -3), spacing=(3, 3, 3), counts=[3, 3, 3], ambient=ambient.astype(np.float32),
                     directional=directional.astype(np.float32), direction=direction, **fields)


def physical_ball(place, colour=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.5, **material):
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(
        baseColor=colour, metallic=metallic, roughness=roughness, **material)), geometry=basenodes.Sphere(radius=1.0))
    return basenodes.Transform(translation=place, children=[shape])


def no_headlight():
    return basenodes.NavigationInfo(headlight=False)


def a_light_grid_lights_the_balls():
    return [no_headlight(), baked_grid(), physical_ball((-2.5, 0, 0)), physical_ball((0, 0, 0), roughness=0.2),
            physical_ball((2.5, 0, 0), (0.9, 0.7, 0.3), metallic=1.0, roughness=0.3)]


def a_light_grid_beside_a_lamp():
    return [no_headlight(), baked_grid(intensity=0.5), sun(), physical_ball((-1.5, 0, 0)), physical_ball((1.5, 0, 0), roughness=0.2)]


def a_light_grid_with_a_ball_outside_it():
    """A ball past the last sample is lit by the nearest one."""
    return [no_headlight(), baked_grid(), physical_ball((3.6, 0, 0)), physical_ball((-3.6, 0, 0))]


def a_light_grid_and_a_lightmap():
    """A surface with a lightmap is left to it, and the grid lights the other."""
    from PIL import Image

    picture = Image.fromarray(np.full((4, 4, 3), (60, 30, 150), np.uint8))
    picture.info['url'] = 'memory:webgpu-parity-lightmap'
    texture = basenodes.ImageTexture()
    texture.setImage(picture)
    ball_with_a_map = physical_ball((-1.5, 0, 0))
    ball_with_a_map.children[0].appearance.material.lightmapTexture = texture
    return [no_headlight(), baked_grid(), ball_with_a_map, physical_ball((1.5, 0, 0))]


def a_light_grid_and_a_lightmap_with_no_picture_yet():
    """A lightmap whose image has not loaded is bound by neither API: its ball takes no grid light, and the ball drawn after it takes none of the one before."""
    ball_with_no_picture = physical_ball((1.5, 0, 0))
    ball_with_no_picture.children[0].appearance.material.lightmapTexture = basenodes.ImageTexture()
    return [no_headlight(), baked_grid(), physical_ball((-1.5, 0, 0)), ball_with_no_picture]


def a_light_grid_without_samples():
    from OpenGLContext.scenegraph.lightgrid import LightGrid

    return [no_headlight(), LightGrid(), sun(), physical_ball((0, 0, 0))]


GRID_SCENES = {
    'a light grid lights the balls': a_light_grid_lights_the_balls,
    'a light grid beside a lamp': a_light_grid_beside_a_lamp,
    'a ball outside a light grid': a_light_grid_with_a_ball_outside_it,
    'a light grid and a lightmap': a_light_grid_and_a_lightmap,
    'a light grid and a lightmap with no picture yet': a_light_grid_and_a_lightmap_with_no_picture_yet,
    'a light grid with no samples': a_light_grid_without_samples,
}
SCENES.update(GRID_SCENES)


def card(colour=b'1 0.2 0.1', place=b'0 0 0', size=b'1.6 1.6'):
    """A flat square card with a lit face, an ink on one half so a turn can be told."""
    return (b"<Transform translation='" + place + b"'><Shape><Appearance><Material diffuseColor='0.1 0.1 0.1' emissiveColor='" + colour
            + b"'/></Appearance><IndexedTriangleSet index='0 1 2 0 2 3' solid='false'><Coordinate point='-1 -1 0 1 -1 0 1 1 0 -1 0.2 0'/>"
              b"</IndexedTriangleSet></Shape></Transform>")


def a_billboard_about_the_y_axis():
    return generated_document(b"<Billboard axisOfRotation='0 1 0'>" + card() + b"</Billboard>",
                              camera=b"<Viewpoint position='4 1 4' orientation='0 1 0 0.78'/>")


def a_billboard_facing_the_viewer():
    return generated_document(b"<Billboard axisOfRotation='0 0 0'>" + card() + b"</Billboard>",
                              camera=b"<Viewpoint position='3 4 4' orientation='-0.8 0.6 0.1 0.9'/>")


def billboards_in_a_moved_group():
    body = (b"<Transform translation='1.5 0 -1' rotation='0 1 0 0.9' scale='1 1.4 1'><Billboard axisOfRotation='0 1 0'>"
            + card(b'0.2 1 0.2') + b"</Billboard></Transform>"
            + b"<Transform translation='-1.5 0 0'><Billboard axisOfRotation='0 0 0'>" + card(b'0.2 0.4 1') + b"</Billboard></Transform>")
    return generated_document(body, camera=b"<Viewpoint position='1 2 6' orientation='1 0 0 -0.2'/>")


def a_billboard_beside_a_shadow_caster():
    """A turned billboard that casts a shadow on a floor."""
    floor = (b"<Transform translation='0 -1.5 0'><Shape><Appearance><Material diffuseColor='0.7 0.7 0.7'/></Appearance>"
             b"<Box size='9 0.2 9'/></Shape></Transform>")
    sun_light = b"<DirectionalLight direction='0 -1 0' intensity='1.5' global='true' shadows='true' shadowMapResolution='256'/>"
    return generated_document(sun_light + floor + b"<Billboard axisOfRotation='0 1 0'>" + card(b'1 1 0') + b"</Billboard>",
                              camera=b"<Viewpoint position='4 5 4' orientation='-0.6 0.8 0.2 0.9' fieldOfView='1.0'/>")


BILLBOARD_SCENES = {
    'a billboard about the y axis': a_billboard_about_the_y_axis,
    'a billboard facing the viewer': a_billboard_facing_the_viewer,
    'billboards in a moved group': billboards_in_a_moved_group,
    'a turned billboard casts a shadow': a_billboard_beside_a_shadow_caster,
}
SCENES.update(BILLBOARD_SCENES)
DEFINITIONS['a turned billboard casts a shadow'] = {'shadowCascades': 2}


def billboards_in_two_layers():
    """Each layer turns its billboard toward the camera of its own: the world's from the side, the upper layer's from above."""
    upper = (b"<LayerSet order='0 1'><Layer><Viewpoint position='0 6 0.5' orientation='1 0 0 -1.45'/>"
             b"<Billboard axisOfRotation='0 0 0'>" + card(b'1 1 0', b'1.5 0 0') + b"</Billboard></Layer></LayerSet>")
    world = (b"<Viewpoint position='5 0 5' orientation='0 1 0 0.78'/><Billboard axisOfRotation='0 1 0'>" + card(b'0.2 1 0.4', b'-1.5 0 0')
             + b"</Billboard>")
    return layers_document(upper + world)


def a_local_fog_and_a_clip_plane_in_layers():
    """A LocalFog and a ClipPlane inside a layer reach that layer's shapes alone."""
    inside = (b"<Layer><Viewpoint position='0 0 6'/><Group><LocalFog color='1 0 0' visibilityRange='9'/><ClipPlane plane='1 0 0 0'/>"
              + glowing_layer_shape(LAYER_GREEN, b"<Sphere radius='1.5'/>") + b"</Group></Layer>")
    return layers_document(b"<LayerSet order='0 1'>" + inside + b"</LayerSet><Viewpoint position='0 0 6'/><Fog color='0 0 1' visibilityRange='9'/>"
                           + b"<Transform translation='0 -2.5 0'>" + glowing_layer_shape(LAYER_RED, b"<Box size='3 0.5 1'/>") + b"</Transform>")


STACK_SCENES = {
    'billboards in two layers': billboards_in_two_layers,
    'a local fog and a clip plane in a layer': a_local_fog_and_a_clip_plane_in_layers,
}
SCENES.update(STACK_SCENES)


#: What a layer set adds to a scene that draws generated textures: a second layer with a shape of its own.
ANOTHER_LAYER = (b"<LayerSet order='0 1'><Layer><Viewpoint position='0 0 6'/><Transform translation='-3 -2.4 0'>"
                 + glowing_layer_shape(LAYER_RED, b"<Box size='0.6 0.6 0.6'/>") + b"</Transform></Layer></LayerSet>")
EYE = b"<Viewpoint position='0 1 6'/>"
#: Where the camera of the scenes below is moved to (position, orientation, set on the context's view platform), turning the Billboards toward it.
EYE_MOVED = ((3.5, 1.0, 4.8), (0.0, 1.0, 0.0, 0.63))


def a_billboard_in_a_picture_in_a_layer_set():
    """A card that turns toward the camera, in the picture a sheet shows of the camera's view, in a scene with a layer set."""
    sheet = b"<Transform translation='1.8 0 0'><Transform scale='1.5 1.5 1'>" + picture_sheet() + b"</Transform></Transform>"
    card_ = b"<Billboard axisOfRotation='0 1 0'>" + card(b'1 1 0', b'-1.6 0 0') + b"</Billboard>"
    return generated_document(ANOTHER_LAYER + card_ + sheet + backdrop_wall(b'0.1 0.2 0.5', b'-4'), camera=EYE)


def billboards_in_a_generated_cube_in_a_layer_set():
    """Cards that turn toward the camera, in the cube a sphere reflects, in a scene with a layer set."""
    sphere = (b"<Shape><Appearance><UnlitMaterial emissiveColor='1 1 1'/><GeneratedCubeMapTexture size='96' update='ALWAYS'/></Appearance>"
              b"<Sphere radius='1.0'/></Shape>")
    cards = b''.join(b"<Billboard axisOfRotation='0 1 0'>" + card(colour, place) + b"</Billboard>" for colour, place in (
        (b'1 1 0', b'0 0 3'), (b'0 1 1', b'3 0 0'), (b'1 0 1', b'-3 0 0'), (b'0.3 1 0.3', b'0 0 -3')))
    return generated_document(ANOTHER_LAYER + sphere + cards, camera=EYE)


LAYERED_DRAWINGS = {
    'a billboard in a picture in a layer set': a_billboard_in_a_picture_in_a_layer_set,
    'billboards in a generated cube in a layer set': billboards_in_a_generated_cube_in_a_layer_set,
}
SCENES.update(LAYERED_DRAWINGS)


def pick_past_a_clipped_ball():
    """A ball with its left half clipped away in front of a wall: the points over the clipped half find the wall."""
    from vrml.x3d import nodes as x3dnodes

    wall = basenodes.Transform(translation=(0.0, 0.0, -3.0), children=[lit(basenodes.Box(size=(14.0, 10.0, 0.2)), (0.5, 0.5, 0.6))])
    ball_group = basenodes.Group(children=[x3dnodes.ClipPlane(plane=(1, 0, 0, 0)), lit(basenodes.Sphere(radius=1.6))])
    return [bar_camera(), sun(), ball_group, wall]


PICK_SCENES['a clipped ball'] = pick_past_a_clipped_ball
PICK_POINTS['a clipped ball'] = [(x, y) for y in range(6, 96, 12) for x in range(6, 96, 12)]


# --- The rest of the generated textures: depth, the mips of a cube, glass inside one ------------------

def depth_world():
    """Surfaces 0.15, 0.3 and 1 unit ahead of a picture's viewpoint, which is at z of 20 and looks along +z: a bar, a ball and a wall.

    Behind the camera, which looks along -z, so that the main picture shows none of it.
    """
    near = (b"<Transform translation='-0.04 0 20.15'><Shape><Appearance><UnlitMaterial emissiveColor='1 1 1'/></Appearance>"
            b"<Box size='0.05 0.3 0.02'/></Shape></Transform>")
    middle = (b"<Transform translation='0.05 0 20.3'><Shape><Appearance><UnlitMaterial emissiveColor='1 1 1'/></Appearance>"
              b"<Sphere radius='0.06'/></Shape></Transform>")
    return near + middle + backdrop_wall(b'0 0 1', b'21')


def depth_sheet(width=b'32'):
    viewpoint = b"<Viewpoint containerField='viewpoint' position='0 0 20' orientation='0 1 0 3.14159'/>"
    return picture_sheet(fields=b"DEF='Depth' depthMap='true'", children=viewpoint, width=width)


def a_rendered_texture_of_its_depth():
    """The depth of a scene drawn from a viewpoint, as a grey picture on a sheet."""
    return generated_document(depth_world() + depth_sheet())


def a_rendered_texture_of_its_depth_minified():
    """A 64 texel depth picture on a sheet ten pixels across, filtered between its texels."""
    return generated_document(depth_world() + b"<Transform scale='0.35 0.35 1'>" + depth_sheet(b'64') + b"</Transform>",
                              camera=b"<Viewpoint position='0 0 4' fieldOfView='0.8'/>")


def striped_walls():
    """Walls in thin stripes round the origin, so that a cube drawn from the middle holds detail finer than a texel of its lower mips."""
    walls = []
    for index in range(24):
        colour = b'1 0.1 0.1' if index % 2 else b'0.1 0.1 1'
        for place, size in ((b'%g 0 8' % (-4.6 + 0.4 * index), b'0.2 30 0.1'), (b'8 0 %g' % (-4.6 + 0.4 * index), b'0.1 30 0.2'),
                            (b'%g 0 -8' % (-4.6 + 0.4 * index), b'0.2 30 0.1')):
            walls.append(b"<Transform translation='" + place + b"'><Shape><Appearance><UnlitMaterial emissiveColor='" + colour
                         + b"'/></Appearance><Box size='" + size + b"'/></Shape></Transform>")
    return b''.join(walls)


def a_generated_cube_read_from_far_away():
    """A 128 texel cube of stripes on a sphere a few pixels wide: the cube's mip levels are read."""
    sphere = (b"<Transform translation='0 0 2'><Shape><Appearance><UnlitMaterial emissiveColor='1 1 1'/>"
              b"<GeneratedCubeMapTexture size='128' update='ALWAYS'/></Appearance><Sphere radius='0.5'/></Shape></Transform>")
    return generated_document(sphere + striped_walls(), camera=b"<Viewpoint position='0 0 12' fieldOfView='0.5'/>")


GLASS_BALL = (b"<Transform translation='0 0 -1'><Shape><Appearance><PhysicalMaterial baseColor='0.8 0.9 1' metallic='0' roughness='0.1'>"
              b"<TransmissionMaterialExtension transmission='0.9'/></PhysicalMaterial></Appearance><Sphere radius='0.5'/></Shape></Transform>")


def glass_in_a_rendered_texture():
    """A glass ball in front of a red wall, drawn into a picture."""
    inner = (b"<Group containerField='scene'>" + SUN_DOCUMENT + GLASS_BALL + backdrop_wall(b'1 0.2 0.1', b'-3') + b"</Group>")
    return generated_document(picture_sheet(children=inner + b"<Viewpoint containerField='viewpoint' position='0 0 1'/>"))


def lit_shapes_for_a_picture():
    """A Phong ball, a physical ball and a glass ball in front of a coloured wall, seen by a picture of the camera's view on a sheet beside them."""
    glass = b"<PhysicalMaterial baseColor='0.8 0.9 1' metallic='0' roughness='0.1'><TransmissionMaterialExtension transmission='0.9'/></PhysicalMaterial>"
    balls = (document_ball(b'-1.2 0.8 -2', b'0.7') + document_ball(b'0 0.8 -2', b'0.7', material=b"<PhysicalMaterial baseColor='0.9 0.5 0.2' metallic='0' roughness='0.4'/>")
             + document_ball(b'1.2 0.8 -2', b'0.7', material=glass))
    return SUN_DOCUMENT + balls + backdrop_wall(b'0.2 0.3 0.9', b'-4')


def lit_shapes_in_a_rendered_texture():
    """The picture's balls are lit by the scene's sun alone: the NavigationInfo has no headlight."""
    sheet = b"<Transform translation='0 -1.0 0.5'><Transform scale='1.5 0.9 1'>" + picture_sheet(width=b'64') + b"</Transform></Transform>"
    return generated_document(lit_shapes_for_a_picture() + sheet, camera=b"<Viewpoint position='0 0 3'/>")


def lit_shapes_in_a_rendered_texture_with_a_headlight():
    sheet = b"<Transform translation='0 -1.0 0.5'><Transform scale='1.5 0.9 1'>" + picture_sheet(width=b'64') + b"</Transform></Transform>"
    return generated_document(lit_shapes_for_a_picture() + sheet, camera=b"<Viewpoint position='0 0 3'/>", headlight=b'true')


def a_veil_in_a_rendered_texture():
    """A half transparent green veil over a red wall, drawn into a picture, blended in order."""
    veil = (b"<Transform translation='0.3 0 -1'><Shape><Appearance><Material diffuseColor='0 0 0' emissiveColor='0 1 0' transparency='0.5'/>"
            b"</Appearance><Box size='1.2 2 0.1'/></Shape></Transform>")
    return generated_document(veil + backdrop_wall(b'1 0.2 0.1', b'-3') + b"<Transform translation='0 0 2'>" + picture_sheet() + b"</Transform>",
                              camera=b"<Viewpoint position='0 0 4.4' fieldOfView='0.5'/>")


def three_veils(zs, size=b'1.4 2 0.1'):
    """Red, green and blue veils, half transparent, side by side and overlapping, at the depths ``zs``."""
    return b''.join(
        b"<Transform translation='%g 0 %g'><Shape><Appearance><Material diffuseColor='0 0 0' emissiveColor='%s' transparency='0.5'/></Appearance>"
        b"<Box size='%s'/></Shape></Transform>" % (0.2 * index - 0.2, z, colour, size)
        for index, (z, colour) in enumerate(zip(zs, (b'1 0 0', b'0 1 0', b'0 0 1'))))


def weighted_veils_in_a_rendered_texture(near_first=True):
    """Three veils drawn into a picture of the camera's view: order-independently where the definition has it on."""
    zs = [-1, -1.5, -2] if near_first else [-2, -1.5, -1]
    return generated_document(three_veils(zs) + backdrop_wall(b'0.9 0.9 0.2', b'-4') + b"<Transform translation='0 0 2'>" + picture_sheet() + b"</Transform>",
                              camera=b"<Viewpoint position='0 0 4.4' fieldOfView='0.5'/>")


def weighted_veils_in_a_generated_cube():
    """Veils and a wall in the room a cube is drawn from, on a sphere that reflects it."""
    sphere = (b"<Shape><Appearance><UnlitMaterial emissiveColor='1 1 1'/><GeneratedCubeMapTexture size='64' update='ALWAYS'/></Appearance>"
              b"<Sphere radius='0.9'/></Shape>")
    return generated_document(sphere + three_veils([5, 6, 7], b'4 4 0.1') + backdrop_wall(b'0.9 0.9 0.2', b'9'), camera=b"<Viewpoint position='0 0 3'/>")


def shadows_in_a_rendered_texture():
    """A sheet that shows the camera's view: the shadow of the ball on the floor is in its picture, as the frame's maps give it."""
    light = basenodes.DirectionalLight(direction=(-0.4, -1, -0.3), intensity=1.5, shadows=True)
    floor_ = basenodes.Transform(translation=(0, -1.0, 0), children=[lit(basenodes.Box(size=(14, 0.2, 14)), (0.7, 0.7, 0.7))])
    ball_ = basenodes.Transform(translation=(0, 0.2, -2), children=[lit(basenodes.Sphere(radius=1.0), (0.9, 0.3, 0.2))])
    texture = basenodes.RenderedTexture(width=96, height=96, update='ALWAYS')
    sheet = basenodes.Transform(translation=(2.6, 1.5, 1.0), children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.UnlitMaterial(emissiveColor=(1, 1, 1)), texture=texture),
        geometry=basenodes.Box(size=(2.2, 2.2, 0.05)))])
    return [basenodes.Viewpoint(position=(0, 2.5, 8), orientation=(1, 0, 0, -0.3), fieldOfView=0.9), light, floor_, ball_, sheet]


def shadows_in_a_generated_cube():
    """A mirror ball that reflects the room with the shadow of a box on its floor."""
    light = basenodes.DirectionalLight(direction=(-0.3, -1, -0.2), intensity=1.5, shadows=True)
    floor_ = basenodes.Transform(translation=(0, -1.5, 0), children=[lit(basenodes.Box(size=(14, 0.2, 14)), (0.7, 0.7, 0.7))])
    block = basenodes.Transform(translation=(2.0, -0.4, 0.5), children=[lit(basenodes.Box(size=(1.6, 2.0, 1.6)), (0.3, 0.7, 0.3))])
    texture = basenodes.GeneratedCubeMapTexture(size=96, update='ALWAYS')
    mirror = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.UnlitMaterial(emissiveColor=(1, 1, 1)), texture=texture),
                             geometry=basenodes.Sphere(radius=0.9))
    return [basenodes.Viewpoint(position=(0, 1.5, 5), orientation=(1, 0, 0, -0.2), fieldOfView=0.9), light, floor_, block, mirror]


REMAINING_GENERATED_SCENES = {
    'shadows in a rendered texture': shadows_in_a_rendered_texture,
    'shadows in a generated cube': shadows_in_a_generated_cube,
    'a rendered texture of its depth': a_rendered_texture_of_its_depth,
    'a minified depth picture': a_rendered_texture_of_its_depth_minified,
    'a generated cube read from far away': a_generated_cube_read_from_far_away,
    'glass in a rendered texture': glass_in_a_rendered_texture,
    'lit shapes in a rendered texture': lit_shapes_in_a_rendered_texture,
    'lit shapes in a rendered texture with a headlight': lit_shapes_in_a_rendered_texture_with_a_headlight,
    'a veil in a rendered texture': a_veil_in_a_rendered_texture,
    'weighted veils in a rendered texture': weighted_veils_in_a_rendered_texture,
    'weighted veils in a rendered texture in another order': lambda: weighted_veils_in_a_rendered_texture(False),
    'weighted veils in a generated cube': weighted_veils_in_a_generated_cube,
    'veils in a generated cube blended in order': weighted_veils_in_a_generated_cube,
}
SCENES.update(REMAINING_GENERATED_SCENES)
DEFINITIONS['glass in a rendered texture'] = {'transmission': 'full'}
DEFINITIONS['weighted veils in a rendered texture'] = {'orderIndependentTransparency': True}
DEFINITIONS['weighted veils in a rendered texture in another order'] = {'orderIndependentTransparency': True}
DEFINITIONS['weighted veils in a generated cube'] = {'orderIndependentTransparency': True}
DEFINITIONS['veils in a generated cube blended in order'] = {'orderIndependentTransparency': False}
DEFINITIONS['lit shapes in a rendered texture'] = {'transmission': 'full'}
DEFINITIONS['lit shapes in a rendered texture with a headlight'] = {'transmission': 'full'}


def coloured_nurbs(lamps=()):
    """A NurbsSurface with a colour for each control point, which desktop GL lights by X3D's Phong equation."""
    control = np.zeros((4, 4, 3), 'd')
    colour = np.zeros((4, 4, 3), 'd')
    for u in range(4):
        for v in range(4):
            control[u, v] = (u - 1.5, v - 1.5, 1.5 if u in (1, 2) and v in (1, 2) else -1.0)
        colour[u, :] = (1.0 - u / 3.0, u / 3.0, 0.0)
    knots = [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0]
    surface = basenodes.NurbsSurface(controlPoint=control, color=colour, uDimension=4, vDimension=4, uKnot=knots, vKnot=knots)
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material()), geometry=surface)
    return [basenodes.Viewpoint(position=(0, 0, 5)),
            basenodes.Transform(rotation=(1, 0, 0, -0.5), children=[shape]), *lamps]


SCENES.update({
    'a nurbs surface with colours': coloured_nurbs,
    'a nurbs surface with colours under a sun': lambda: coloured_nurbs([sun()]),
})


def _moded(place, colour, **modes):
    return basenodes.Transform(translation=place, children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.UnlitMaterial(emissiveColor=colour), **modes),
        geometry=basenodes.Box(size=(1.4, 1.4, 0.1)))])


def _wall():
    return basenodes.Transform(translation=(0, 0, -1), children=[lit(basenodes.Box(size=(5, 1.2, 0.2)), (0.5, 0.5, 0.2))])


def additive_blend_mode():
    """X_ITE's BlendMode adding a blue panel's colour to what is behind it."""
    add = basenodes.BlendMode(sourceColorFactor='ONE', destinationColorFactor='ONE')
    return [basenodes.Viewpoint(position=(0, 0, 4)), sun(), _wall(), _moded((0, 0, 0), (0.1, 0.35, 0.9), blendMode=add)]


def blend_mode_of_a_constant_colour():
    mix = basenodes.BlendMode(sourceColorFactor='CONSTANT_COLOR', destinationColorFactor='ONE_MINUS_CONSTANT_COLOR',
                              blendColor=(0.25, 0.5, 0.75, 1.0))
    return [basenodes.Viewpoint(position=(0, 0, 4)), sun(), _wall(), _moded((0, 0, 0), (0.9, 0.9, 0.9), blendMode=mix)]


def depth_mode_without_a_test():
    """A panel behind the wall drawn over it, its DepthMode testing no depth."""
    return [basenodes.Viewpoint(position=(0, 0, 4)), sun(), _wall(),
            _moded((0, 0, -2), (0.9, 0.2, 0.1), depthMode=basenodes.DepthMode(depthTest=False))]


SCENES.update({
    'an additive BlendMode': additive_blend_mode,
    'a BlendMode of a constant colour': blend_mode_of_a_constant_colour,
    'a DepthMode without a depth test': depth_mode_without_a_test,
})


def dim_document_text():
    """Text in a document, its colour a dim emissiveColor, over a lit plate."""
    return document(
        b"<Shape><Appearance><Material diffuseColor='0.7 0.6 0.45'/></Appearance><Rectangle2D size='5 3'/></Shape>"
        b"<Transform translation='0 0 0.5'><Shape><Appearance><Material diffuseColor='0 0 0' emissiveColor='0.15 0.1 0.05'/></Appearance>"
        b"<Text string='\"INSET\"'><FontStyle size='1.2' justify='\"MIDDLE\" \"MIDDLE\"'/></Text></Shape></Transform>",
        headlight=True)


SCENES['dim text in a document'] = dim_document_text


#: A layer with a sky of its own and a sphere lit by nothing but that sky.
SKY_LIT_LAYER = (
    b"<Background skyColor='0.3 0.4 0.8'/><NavigationInfo headlight='false'/><Viewpoint position='0 0 6'/>"
    b"<Shape><Appearance><PhysicalMaterial baseColor='0.6 0.6 0.6' metallic='0' roughness='0.5'/></Appearance>"
    b"<Sphere radius='1.5'/></Shape>")


def sky_lit_layer_under_another():
    """The sky-lit layer, with a layer over it that binds no Background and draws a box in a corner."""
    return layers_document(
        b"<LayerSet order='1 2'><Layer>" + SKY_LIT_LAYER + b"</Layer><Layer><NavigationInfo headlight='false'/>"
        b"<Viewpoint position='0 0 6'/><Transform translation='-2 -2 0'>" + glowing_layer_shape(LAYER_RED, b"<Box size='0.3 0.3 0.3'/>")
        + b"</Transform></Layer></LayerSet>")


def turned_sky():
    """A gradient sky turned by the Transform it is in, seen from a turned viewpoint, with a metal sphere reflecting it."""
    return layers_document(
        b"<NavigationInfo headlight='false'/><Viewpoint position='0 0 6' orientation='0 1 0 0.6'/>"
        b"<Transform rotation='0 0 1 1.1'><Background skyColor='0.1 0.2 0.8 0.9 0.9 0.2' skyAngle='1.57'"
        b" groundColor='0.8 0.1 0.1 0.2 0.6 0.2' groundAngle='1.57'/></Transform>"
        b"<Transform translation='-3 0 0'><Shape><Appearance><PhysicalMaterial baseColor='0.9 0.9 0.9' metallic='1' roughness='0.2'/>"
        b"</Appearance><Sphere radius='1.4'/></Shape></Transform>")


SCENES['a turned sky seen from a turned viewpoint'] = turned_sky
