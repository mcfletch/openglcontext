"""A baked room against the room lit by its lamp, and what a bounce adds (GL)."""
import numpy as np
import pytest
from PIL import Image

from OpenGLContext.passes import lightmapcapture, lightmapcoding
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph import light as lamps
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.lightmap import Lightmap
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.lightmap_scenes import DARK, brick_wall, directional_lightmap, lit_room

#: The mean absolute difference of a baked room's picture from the lit room's, as a share of the lit room's
#: mean: the lightmap leaves out the lit pass's (1 - Fresnel) share of the diffuse light and its
#: specular highlights, and the shadow's edge lies where the lightmap's texels put it.
ROOM_ERROR = 0.06


def lamp_of(children):
    return next(node for node in children if isinstance(node, lamps.PointLight))


def bake_and_draw(bounces=0, density=14.0, size=(192, 192), turn=None):
    """``(lit room, baked room)`` pictures, drawn from the same viewpoint."""
    children, receivers = lit_room()
    with scene_context(children, size=size, environment=DARK) as context:
        lit = drawn_image(context).astype('d')
        baked = lightmapcapture.bake_lightmaps(context, receivers, bounces=bounces, texels_per_unit=density,
                                               sample_step=8, cube_size=16)
        for item in baked:
            item.install()
        lamp_of(children).on = False
        if turn is not None:
            turn(receivers)
        return lit, drawn_image(context).astype('d'), baked


def test_a_baked_room_matches_the_room_lit_by_its_lamp():
    lit, baked, _ = bake_and_draw()
    error = np.abs(baked - lit).mean() / lit.mean()
    assert error < ROOM_ERROR
    assert abs(baked.mean() / lit.mean() - 1.0) < 0.05


def test_the_shadow_of_the_table_is_in_the_bake():
    """The floor behind the table's right edge is in its shadow, and the open floor in front of it is lit as the lit room's is."""
    lit, baked, _ = bake_and_draw()
    open_floor = (slice(175, 192), slice(60, 190))
    shadow = (slice(145, 160), slice(152, 170))
    assert baked[open_floor].mean() == pytest.approx(lit[open_floor].mean(), rel=0.1)
    assert baked[shadow].mean() < 0.5 * baked[open_floor].mean()
    assert lit[shadow].mean() < 0.5 * lit[open_floor].mean()


def test_each_shape_has_a_lightmap_and_a_layout_of_its_own():
    children, receivers = lit_room()
    with scene_context(children, size=(32, 32), environment=DARK) as context:
        baked = lightmapcapture.bake_lightmaps(context, receivers, bounces=0, texels_per_unit=6)
    assert [item.shape for item in baked] == receivers
    assert all(item.lightmap.directional and item.layout is not None for item in baked)
    assert all(item.geometry.texcoords1 is not None and len(item.texels.pixel) > 100 for item in baked)
    assert all(item.geometry is not item.shape.geometry for item in baked)


def test_baking_leaves_the_scene_as_it_was_found():
    children, receivers = lit_room()
    with scene_context(children, size=(32, 32), environment=DARK) as context:
        before = [(shape.geometry, shape.appearance, shape.appearance.material.lightmap) for shape in receivers]
        lightmapcapture.bake_lightmaps(context, receivers, bounces=1, texels_per_unit=3, sample_step=16)
        after = [(shape.geometry, shape.appearance, shape.appearance.material.lightmap) for shape in receivers]
        assert all(a is b and c is d and e is f for (a, c, e), (b, d, f) in zip(before, after))
        assert lamp_of(children).on


def test_a_bounce_lights_what_the_lamp_does_not_reach():
    children, receivers = lit_room()
    with scene_context(children, size=(32, 32), environment=DARK) as context:
        direct = lightmapcapture.bake_lightmaps(context, receivers, bounces=0, texels_per_unit=4)
        bounced = lightmapcapture.bake_lightmaps(context, receivers, bounces=1, texels_per_unit=4, sample_step=8)

    def irradiance(item):
        first, second = (np.asarray(texture.image) for texture in (item.lightmap.texture, item.lightmap.directionTexture))
        ambient, direction, directional = lightmapcoding.decode(first, second)
        pixel = item.texels.pixel
        light = (ambient + directional)[pixel[:, 1], pixel[:, 0]]
        return light.mean() * item.lightmap.intensity

    gains = [irradiance(b) / max(irradiance(d), 1e-6) for d, b in zip(direct, bounced)]
    assert min(gains) > 1.02
    assert gains[-1] > 1.02
    assert irradiance(direct[1]) < irradiance(bounced[1])


def irradiance_only(item):
    """``item``'s lightmap read at each texel's own normal, as a lightmap of irradiance alone."""
    first, second = (np.asarray(texture.image) for texture in (item.lightmap.texture, item.lightmap.directionTexture))
    ambient, direction, directional = lightmapcoding.decode(first, second)
    normals = np.zeros(first.shape[:2] + (3,))
    normals[..., 1] = 1.0
    pixel = item.texels.pixel
    normals[pixel[:, 1], pixel[:, 0]] = item.texels.normal
    value = lightmapcoding.irradiance(ambient, direction, directional, normals)
    scale = max(1.0, float(value.max()) * item.lightmap.intensity)
    image = np.zeros(first.shape, np.uint8)
    image[..., :3] = np.clip(value * item.lightmap.intensity / scale * 255 + 0.5, 0, 255)
    image[..., 3] = 255
    return Lightmap(texture=ImageDataTexture(image=Image.fromarray(image, 'RGBA')), intensity=scale)


def test_a_baked_room_responds_to_a_normal_map_and_a_lightmap_of_irradiance_alone_does_not():
    """The back wall's normal map is turned a quarter: the lamp's light catches its bricks differently,
    unless the lightmap holds one irradiance a texel."""
    def turn(receivers):
        wall = receivers[2].appearance.material.normalTexture
        wall.image = wall.image.rotate(90)

    plain_lit, plain_baked, _ = bake_and_draw(density=14.0)
    _, turned, _ = bake_and_draw(density=14.0, turn=turn)
    directional_change = np.abs(turned - plain_baked)[:90].mean()

    children, receivers = lit_room()
    with scene_context(children, size=(192, 192), environment=DARK) as context:
        baked = lightmapcapture.bake_lightmaps(context, receivers, bounces=0, texels_per_unit=14.0)
        for item in baked:
            item.install()
            item.lightmap.apply(item.shape)
        for item in baked:
            item.shape.appearance.material.lightmap = irradiance_only(item)
        lamp_of(children).on = False
        before = drawn_image(context).astype('d')
        turn(receivers)
        after = drawn_image(context).astype('d')
    flat_change = np.abs(after - before)[:90].mean()
    assert directional_change > 1.5
    assert directional_change > 8 * flat_change
    assert plain_lit.mean() > 0


def test_a_shape_with_coordinates_of_its_own_keeps_its_geometry_and_its_atlas():
    children = brick_wall(None)
    shape = children[-1]
    children.append(lamps.PointLight(location=(0.5, 0.8, 1.5), color=(1.0, 1.0, 1.0), intensity=4.0,
                                     attenuation=(1.0, 0.0, 0.0)))
    with scene_context(children, size=(32, 32), environment=DARK) as context:
        baked, = lightmapcapture.bake_lightmaps(context, [shape], bounces=0, size=32)
    assert baked.layout is None
    assert baked.geometry is shape.geometry
    assert baked.lightmap.texture.image.size == (32, 32)
    assert len(baked.texels.pixel) > 800


def test_a_shape_outside_the_scene_or_without_a_physical_material_is_refused():
    children, receivers = lit_room()
    stranger = basenodes.Shape(geometry=receivers[0].geometry, appearance=receivers[0].appearance)
    plain = basenodes.Shape(geometry=receivers[0].geometry, appearance=basenodes.Appearance(material=basenodes.Material()))
    children.append(plain)
    with scene_context(children, size=(32, 32), environment=DARK) as context:
        with pytest.raises(ValueError):
            lightmapcapture.bake_lightmaps(context, [stranger], bounces=0)
        with pytest.raises(ValueError):
            lightmapcapture.bake_lightmaps(context, [plain], bounces=0)


def glow_room():
    """The box room with its lamp off and its red wall emitting, a white cube standing on the floor: ``(children, receivers)``."""
    from tests.helpers.lightmap_box import box_room
    children, receivers = box_room()
    lamp_of(children).on = False
    red = next(node for node in receivers if tuple(node.appearance.material.baseColor)[0] > 0.5 > tuple(node.appearance.material.baseColor)[1])
    red.appearance.material.emissiveColor = (0.9, 0.06, 0.05)
    return children, receivers


def test_the_floor_beside_a_cube_is_as_dark_as_its_shadow_from_the_cube_s_foot():
    """The cube shades the floor beside it from the red wall's light, so the texels along its foot, on either side of its edge, are in shadow. A cube drawn from a texel beside the foot is not clipped by a near plane that reaches past the cube, and one drawn from under the cube sees the wall through its open base and lights no texel."""
    children, receivers = glow_room()
    with scene_context(children, size=(64, 64), environment=DARK) as context:
        baked = lightmapcapture.bake_lightmaps(context, receivers, bounces=3, texels_per_unit=24, sample_step=2, cube_size=16)
    floor = next(item for item in baked if (item.texels.normal[:, 1] > 0.99).all() and abs(item.texels.position[:, 1]).max() < 1e-6)
    position, light = floor.texels.position, floor.irradiance
    along_the_foot = np.abs(position[:, 2] + 0.3) < 0.04
    in_shadow = light[along_the_foot & (position[:, 0] > 0.3) & (position[:, 0] < 1.0)].min()
    at_the_foot = light[along_the_foot & (np.abs(position[:, 0] - 0.3) < 2.0 / 24)]
    assert in_shadow > 0.0
    assert at_the_foot.max() < 2.0 * in_shadow


def test_a_texel_at_the_edge_of_a_wall_is_lit_as_the_texels_beside_it():
    """The room is open at the front and lit only by the bright sky seen through that opening. A cube captured on the back wall's edge looks out through the red wall beside it, which is a plane edge-on there, to the sky behind it, unless the texel is left out of the capture."""
    from tests.helpers.lightmap_box import HALF, box_room
    children, receivers = box_room(lamp=False, cube=False)
    children.append(basenodes.Background(skyColor=[(0.9, 0.9, 1.0)]))
    with scene_context(children, size=(64, 64), environment=DARK) as context:
        baked = lightmapcapture.bake_lightmaps(context, receivers, bounces=1, texels_per_unit=24, sample_step=2, cube_size=16)
    back = next(item for item in baked if (item.texels.normal[:, 2] > 0.99).all() and abs(item.texels.position[:, 2] + HALF).max() < 1e-6)
    position, light = back.texels.position, back.irradiance
    middle_of_the_wall = np.abs(position[:, 1] - 2.0) < 0.2
    at_the_edge = light[middle_of_the_wall & (position[:, 0] < -HALF + 0.03)]
    beside_it = light[middle_of_the_wall & (position[:, 0] > -HALF + 0.05) & (position[:, 0] < -HALF + 0.2)]
    assert at_the_edge.max() < 1.5 * beside_it.max()
