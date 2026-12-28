"""Documents lit by X3D's rules."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, box, sphere, sun
from tests.helpers.scenes.material_maps import mapped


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
