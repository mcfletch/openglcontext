"""GeneratedCubeMapTexture and RenderedTexture."""

from tests.helpers.scenes.basic import DEFINITIONS, SCENES
from tests.helpers.scenes.layer_stacks import LAYER_BLUE, LAYER_GREEN, LAYER_RED, glowing_layer_shape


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
