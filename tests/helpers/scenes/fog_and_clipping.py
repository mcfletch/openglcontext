"""FogCoordinate, LocalFog, ClipPlane, LightGrid and Billboard."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, lit, sun
from tests.helpers.scenes.generated_textures import backdrop_wall, generated_document, picture_sheet
from tests.helpers.scenes.layer_stacks import LAYER_GREEN, LAYER_RED, glowing_layer_shape, layers_document
from tests.helpers.scenes.picking import PICK_POINTS, PICK_SCENES
from tests.helpers.scenes.skinned_meshes import bar_camera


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
