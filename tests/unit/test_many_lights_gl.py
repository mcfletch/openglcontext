"""Renders of scenes with more lights than the shader has uniform slots.

Past :data:`~OpenGLContext.render.blocks.MAX_LIGHTS` the PBR pass lists the
point and spot lights by the cells of a grid
(:mod:`OpenGLContext.passes.lightclusters`), and each fragment is lit by the
lights listed for its cell. These renders check what is on screen: every
lamp lights its patch of floor, the same patch is lit the same from another
camera, and a light reads the same whether it is in a slot or in a list.
"""
import math

import numpy as np
import pytest

from OpenGLContext.scenegraph.basenodes import (
    Appearance, Background, Box, Material, NavigationInfo, PhysicalMaterial,
    PointLight, Shape, SpotLight, Transform, Viewpoint, Zone, ZoneLights,
)

SIZE = 160
FOV = 0.785
#: Camera height over the floor, whose half-width in view is HEIGHT * tan(FOV / 2).
HEIGHT = 32.0
#: Lamp positions along x and along z: 36 lamps, 4 units apart.
ROW = (-10.0, -6.0, -2.0, 2.0, 6.0, 10.0)
LAMPS = [(x, z) for z in ROW for x in ROW]


def floor(material):
    return Transform(translation=(0, -0.5, 0), children=[
        Shape(appearance=Appearance(material=material), geometry=Box(size=(40, 1, 40)))])


def matte():
    return Material(diffuseColor=(0.8, 0.8, 0.8), specularColor=(0, 0, 0), ambientIntensity=0.0)


def physical():
    return PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=1.0)


def camera(x=0.0, z=0.0):
    return Viewpoint(position=(x, HEIGHT, z), orientation=(1, 0, 0, -math.pi / 2), fieldOfView=FOV)


def lamp(x, z, **named):
    named.setdefault('radius', 1.9)
    named.setdefault('intensity', 1.0)
    return PointLight(location=(x, 0.6, z), shadows=False, **named)


def surroundings(x=0.0, z=0.0):
    return [camera(x, z), NavigationInfo(headlight=False), Background(skyColor=[(0, 0, 0)])]


def drawn(children, **definition):
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL
    definition.setdefault('ibl', 'off')
    definition.setdefault('renderer', 'pbr')
    with scene_context(children, size=(SIZE, SIZE), **definition) as context:
        context.gltf_scene_ambient = 0.0
        drawn_image(context)
        return np.asarray(drawn_image(context), dtype=float)


def patch(image, x, z, camera_x=0.0, camera_z=0.0):
    """The mean brightness of the floor about world (x, z), seen from that camera."""
    scale = (SIZE / 2) / (HEIGHT * math.tan(FOV / 2))
    column = int(round(SIZE / 2 + (x - camera_x) * scale))
    row = int(round(SIZE / 2 + (z - camera_z) * scale))
    assert 2 <= column < SIZE - 2 and 2 <= row < SIZE - 2, 'the point is out of view'
    return float(image[row - 2:row + 3, column - 2:column + 3].mean())


@pytest.mark.parametrize('material', [matte, physical], ids=['phong', 'physical'])
def test_every_lamp_lights_its_patch_of_floor(gl_context, material):
    image = drawn(surroundings() + [floor(material())] + [lamp(x, z) for x, z in LAMPS])
    unlit = patch(drawn(surroundings() + [floor(material())]), 0, 0)
    found = [patch(image, x, z) for x, z in LAMPS]
    assert min(found) > unlit + 40, found


@pytest.mark.parametrize('material', [matte, physical], ids=['phong', 'physical'])
def test_a_patch_of_floor_is_lit_the_same_from_another_camera(gl_context, material):
    lamps = [lamp(x, z) for x, z in LAMPS]
    here = drawn(surroundings() + [floor(material())] + lamps)
    there = drawn(surroundings(1.5, 1.0) + [floor(material())]
                  + [lamp(x, z) for x, z in LAMPS])
    for x, z in [(x, z) for x, z in LAMPS if abs(x) < 8 and abs(z) < 8]:
        assert patch(there, x, z, 1.5, 1.0) == pytest.approx(patch(here, x, z), abs=5.0), (x, z)


def mixed_lights():
    """Point and spot lights of each kind of falloff, all about the middle of the floor."""
    ranged = lamp(-4, 3, color=(0.2, 1.0, 0.2), radius=float('inf'), intensity=6.0)
    ranged._gltf_range = 5.0  # noqa: SLF001 what the glTF loader puts a KHR_lights_punctual range in
    return [
        lamp(-3, -3, color=(1.0, 0.2, 0.2), radius=6.0),
        lamp(3, -3, color=(0.2, 0.2, 1.0), radius=6.0, attenuation=(0.5, 0.2, 0.05)),
        SpotLight(location=(3, 3.0, 3), direction=(0.2, -1.0, 0.0), cutOffAngle=0.8,
                  beamWidth=0.4, radius=12.0, intensity=1.0, shadows=False),
        ranged,
        lamp(0, 0, radius=4.0, ambientIntensity=0.3),
        lamp(0, 5, radius=float('inf'), attenuation=(0.0, 0.0, 1.0), intensity=2.0),
    ]


@pytest.mark.parametrize('material', [matte, physical], ids=['phong', 'physical'])
def test_a_listed_light_reads_as_a_light_in_a_slot_does(gl_context, material):
    """Six lights drawn from the slots, then the same six with six more that
    reach nothing in view, which makes the pass list them all by cell."""
    slots = drawn(surroundings() + [floor(material())] + mixed_lights())
    away = [lamp(500 + 4 * n, 500, radius=1.0) for n in range(6)]
    listed = drawn(surroundings() + [floor(material())] + mixed_lights() + away)
    assert slots.max() > 80
    assert np.abs(listed - slots).max() <= 2.0


def test_a_zones_lamps_light_only_what_is_in_the_zone(gl_context):
    inside = [lamp(x, z) for x, z in LAMPS if x < 0]
    outside = [lamp(x, z) for x, z in LAMPS if x > 0]
    # A zone over the half of the floor with x > 0 that names the lamps of the other half
    zone = Transform(translation=(10, 0, 0), children=[
        Zone(size=(19.0, 20.0, 40.0), settings=[ZoneLights(lights=inside)])])
    floors = [Transform(translation=(x, -0.5, z), children=[
        Shape(appearance=Appearance(material=matte()), geometry=Box(size=(3.9, 1, 3.9)))])
        for x, z in LAMPS]
    # Each tile drawn by itself: an instanced group takes the zones reaching any of it
    image = drawn(surroundings() + floors + inside + outside + [zone], instancing=False)
    assert max(patch(image, x, z) for x, z in LAMPS if x < 0) < 20, 'a zone light lit outside its zone'
    assert min(patch(image, x, z) for x, z in LAMPS if x > 0) > 40


def test_a_scoped_lamp_lights_only_its_own_group(gl_context):
    def tile(x, z):
        return Transform(translation=(x, -0.5, z), children=[
            Shape(appearance=Appearance(material=matte()), geometry=Box(size=(3.9, 1, 3.9)))])
    scoped = lamp(-2, 2)
    setattr(scoped, 'global', False)
    own = Transform(children=[tile(-2, -2), scoped])
    everyone = [lamp(x, z) for x, z in LAMPS if x > 4]
    image = drawn(surroundings() + [own, tile(-2, 2)] + [tile(x, z) for x, z in LAMPS if x > 4]
                  + everyone)
    assert patch(image, -2, 2) < 20, 'a scoped light lit outside its group'
    assert min(patch(image, x, z) for x, z in LAMPS if x > 4) > 40


def test_a_shadow_falls_under_the_light_that_casts_it(gl_context):
    """The one lamp that casts shadows is the last of many, over a block."""
    block = Transform(translation=(2.0, 1.5, 2.0), children=[
        Shape(appearance=Appearance(material=matte()), geometry=Box(size=(2.0, 0.2, 2.0)))])
    others = [lamp(x, z) for x, z in LAMPS if x < -4]
    caster = PointLight(location=(2.0, 4.0, 2.0), radius=12.0, intensity=1.0, shadows=True)
    plain = drawn(surroundings() + [floor(matte())] + others + [caster], shadows=False)
    shadowed = drawn(surroundings() + [floor(matte())] + others + [caster, block], shadows=True)
    # Beside the block, in the shadow it throws on the floor
    spot = (3.4, 2.0)
    assert patch(shadowed, *spot) < patch(plain, *spot) - 40
    # and away from it the floor is lit as it was
    assert patch(shadowed, -2.0, -2.0) == pytest.approx(patch(plain, -2.0, -2.0), abs=8.0)
    for x, z in [(x, z) for x, z in LAMPS if x < -4]:
        assert patch(shadowed, x, z) == pytest.approx(patch(plain, x, z), abs=8.0), (x, z)


def test_a_still_frame_of_listed_lights_makes_and_fills_nothing(gl_context, check_still_frame):
    from OpenGLContext.testing.scenes import scene_context  # noqa: PLC0415 GL
    children = surroundings() + [floor(matte())] + [lamp(x, z) for x, z in LAMPS]
    with scene_context(children, size=(SIZE, SIZE), ibl='off', renderer='pbr') as context:
        check_still_frame(lambda: context.OnDraw(force=1))


def test_where_lights_cannot_be_listed_it_is_said_once_and_the_scene_is_drawn(
        gl_context, monkeypatch, caplog):
    from OpenGLContext.passes.pbrpass import PBRShaderProgram  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL
    monkeypatch.setattr(PBRShaderProgram, 'clusters_supported', lambda self: False)
    children = surroundings() + [floor(matte())] + [lamp(x, z) for x, z in LAMPS]
    with scene_context(children, size=(SIZE, SIZE), ibl='off', renderer='pbr') as context:
        drawn_image(context)
        drawn_image(context)
        image = np.asarray(drawn_image(context), dtype=float)
    said = [record for record in caplog.records
            if record.name == 'OpenGLContext.passes.lightclusterpass']
    assert len(said) == 1, said
    # The eight nearest the camera light their patches
    assert sum(patch(image, x, z) > 40 for x, z in LAMPS) == 8


def test_a_light_that_moves_is_followed(gl_context):
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL
    lamps = [lamp(x, z) for x, z in LAMPS]
    children = surroundings() + [floor(matte())] + lamps
    with scene_context(children, size=(SIZE, SIZE), ibl='off', renderer='pbr') as context:
        drawn_image(context)
        before = np.asarray(drawn_image(context), dtype=float)
        lamps[0].location = (0.0, 0.6, 0.0)        # from a corner to the middle
        drawn_image(context)
        moved = np.asarray(drawn_image(context), dtype=float)
        lamps[0].on = False
        drawn_image(context)
        off = np.asarray(drawn_image(context), dtype=float)
    corner = LAMPS[0]
    assert patch(before, *corner) > 40 > patch(moved, *corner)
    assert patch(moved, 0, 0) > patch(before, 0, 0) + 40
    assert patch(off, 0, 0) == pytest.approx(patch(before, 0, 0), abs=2.0)


def test_lamps_that_flicker_are_drawn_as_a_scene_made_with_those_values_is(gl_context):
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL
    lamps = [lamp(x, z) for x, z in LAMPS]
    flickering = lamps[::3]
    children = surroundings() + [floor(matte())] + lamps
    with scene_context(children, size=(SIZE, SIZE), ibl='off', renderer='pbr') as context:
        drawn_image(context)
        drawn_image(context)
        for step in range(4):
            for n, node in enumerate(flickering):
                node.intensity = 0.3 + 0.2 * ((n + step) % 4)
                node.color = (1.0, 1.0 - 0.1 * ((n + step) % 3), 0.5)
            flickered = np.asarray(drawn_image(context), dtype=float)
    fresh = [lamp(x, z, intensity=node.intensity, color=node.color) if node in flickering else lamp(x, z)
             for (x, z), node in zip(LAMPS, lamps, strict=True)]
    again = drawn(surroundings() + [floor(matte())] + fresh)
    assert np.abs(flickered - again).max() <= 1.0
    assert np.abs(flickered - drawn(surroundings() + [floor(matte())] + [lamp(x, z) for x, z in LAMPS])).max() > 20
