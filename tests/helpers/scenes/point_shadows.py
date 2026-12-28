"""Point-light shadows."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.backgrounds import cube_map_background, cube_sides, cube_sides_part_transparent, cube_sides_without_a_sky, fully_transparent_background, hdr_background, hdr_background_exposed, texture_background, transparent_background
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, ball, floor, lit, overlooking
from tests.helpers.scenes.instancing import INSTANCE_SCENES, spheres_on_a_floor
from tests.helpers.scenes.material_maps import alpha_blend, alpha_mask, alpha_mask_of_a_higher_cutoff, alpha_opaque, base_colour_map, clamped_map, emissive_mapped, every_map, minified_map, normal_mapped_box, normal_mapped_mesh_with_no_tangents, normal_mapped_sphere, occlusion_mapped, repeated_map, roughness_metal_map, second_coordinate_set, transformed_map, transformed_texture_of_an_appearance, two_transforms_by_label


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
