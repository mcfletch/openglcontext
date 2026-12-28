"""The rest of the generated textures: depth, the mips of a cube, glass inside one."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, lit, sun
from tests.helpers.scenes.fog_and_clipping import SUN_DOCUMENT, document_ball
from tests.helpers.scenes.generated_textures import backdrop_wall, generated_document, picture_sheet
from tests.helpers.scenes.layer_stacks import LAYER_RED, glowing_layer_shape, layers_document
from tests.helpers.scenes.x3d_documents import document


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
