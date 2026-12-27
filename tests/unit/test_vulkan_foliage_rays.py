"""Rays that meet alpha-masked surfaces (``alphaMode='MASK'``): a leaf card casts the shadow of the pixels its texture keeps.

A floor, a horizontal card two units over it whose texture is opaque on its left half and clear on its right, and a sun at 45
degrees: the card's shadow lies on the floor beside it, dark under the opaque half and lit under the clear half.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import DirectionalLight, NavigationInfo, Viewpoint  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (64, 64)
#: The columns of the middle rows under the shadow of the card's opaque half, and of its clear half.
SHADED, CLEAR = slice(34, 41), slice(44, 51)


def card_texture(size=16):
    """Opaque green on the left half, alpha 0 on the right."""
    rows = np.zeros((size, size, 4), np.uint8)
    rows[..., :3] = (40, 160, 40)
    rows[:, : size // 2, 3] = 255
    return scenes.picture_texture(rows)


def leaf_card(alpha_mode='MASK', cutoff=0.5, transmission=0.0, textured=True, transparency=0.0, vertex_alpha=None):
    """A horizontal card, x from -1 to 1 at 2 units' height, two-sided, the texture's left half at its negative x.

    ``transparency`` is 1 less the base colour's alpha factor, and ``vertex_alpha`` the alpha of the colours of the corners, from the first (x -1, z -1) on.
    """
    colours = {} if vertex_alpha is None else {'color': basenodes.ColorRGBA(color=[(0.2, 0.7, 0.2, a) for a in vertex_alpha])}
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-1, 2, -1), (1, 2, -1), (1, 2, 1), (-1, 2, 1)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (1, 0), (1, 1), (0, 1)]), **colours)
    fields = {'alphaMode': alpha_mode, 'alphaCutoff': cutoff}
    material = {'diffuseTransmission': transmission, 'diffuseTransmissionColor': (0.3, 0.8, 0.2)} if transmission else {}
    if textured:
        material['baseTexture'] = card_texture()
    return scenes.mapped(face, fields, metallic=0.0, roughness=0.9, transparency=transparency, **material)


def floor():
    return basenodes.Transform(translation=(0.0, -0.1, 0.0), children=[scenes.lit(basenodes.Box(size=(14.0, 0.2, 14.0)), (0.8, 0.8, 0.8))])


def scene(card):
    return [Viewpoint(position=(-3.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False),
            DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0), floor(), card]


def drawn(card, frames=3, **definition):
    """The mean brightness of the floor under the card's opaque half and under its clear half."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(scene(card), size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        for _ in range(frames):
            picture = drawn_image(context)
        device = context.windowsystem.device
        if not device.ray_queries:
            pytest.skip('%s offers no ray queries' % (device.description,))
        assert not list(getattr(device, 'messages', []))
    rows = picture[SIZE[1] // 2 - 2: SIZE[1] // 2 + 2].astype(float).mean(axis=2)
    return rows[:, SHADED].mean(), rows[:, CLEAR].mean(), picture


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def test_a_mask_card_casts_the_shadow_of_its_opaque_pixels_only():
    shaded, clear, _picture = drawn(leaf_card(), shadowing={'method': 'rays'})
    assert shaded < 0.6 * clear, (shaded, clear)


@pytest.mark.parametrize('textured', [True, False], ids=['textured', 'plain'])
def test_a_mask_card_whose_alpha_factor_is_under_the_cutoff_casts_no_shadow(textured):
    """The raster pass discards every pixel of it: base colour alpha 0.3 against a cutoff of 0.5."""
    shaded, clear, _picture = drawn(leaf_card(textured=textured, transparency=0.7), shadowing={'method': 'rays'})
    assert shaded > 0.9 * clear and shaded > 60, (shaded, clear)


@pytest.mark.parametrize('textured', [True, False], ids=['textured', 'plain'])
def test_a_mask_card_whose_alpha_factor_is_over_the_cutoff_keeps_its_shadow(textured):
    shaded, clear, _picture = drawn(leaf_card(textured=textured, transparency=0.2), shadowing={'method': 'rays'})
    assert shaded < 0.6 * clear if textured else max(shaded, clear) < 0.6 * 80, (shaded, clear)


def test_a_plain_mask_card_casts_the_shadow_of_the_pixels_its_vertex_alpha_keeps():
    """Alpha 1 at the corners of x -1 and 0 at those of x 1: the raster pass keeps the half of the card at the left of its middle."""
    shaded, clear, _picture = drawn(leaf_card(textured=False, vertex_alpha=[1.0, 0.0, 0.0, 1.0]), shadowing={'method': 'rays'})
    assert shaded < 0.6 * clear, (shaded, clear)


def test_the_vertex_alpha_multiplies_the_texture_s():
    """The texture keeps the left half of the card and the vertex alpha the right: no pixel is kept."""
    shaded, clear, _picture = drawn(leaf_card(vertex_alpha=[0.0, 1.0, 1.0, 0.0]), shadowing={'method': 'rays'})
    assert shaded > 0.9 * clear and shaded > 60, (shaded, clear)


def test_an_opaque_card_casts_the_shadow_of_its_whole_triangles():
    shaded, clear, _picture = drawn(leaf_card('OPAQUE'), shadowing={'method': 'rays'})
    assert max(shaded, clear) < 30, (shaded, clear)


def seen_from_below(transmission, **definition):
    """The mean brightness of a card with the sun behind it: the sun above, the eye under it looking up."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    card = leaf_card('OPAQUE', transmission=transmission)
    children = [Viewpoint(position=(0.0, 0.0, 0.0), orientation=(1.0, 0.0, 0.0, math.pi / 2), fieldOfView=0.6), NavigationInfo(headlight=False),
                DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=3.0), card]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        for _ in range(3):
            picture = drawn_image(context)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
    return picture[24:40, 24:40].astype(float).mean()


def test_a_leaf_with_the_sun_behind_it_glows_by_its_transmission():
    dull = seen_from_below(0.0, shadowing={'method': 'rays'})
    glowing = seen_from_below(0.8, shadowing={'method': 'rays'})
    assert glowing > dull + 20, (dull, glowing)


def test_a_leaf_in_shade_does_not_glow():
    """A second card over the leaf stops the sun behind it."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    shade = scenes.mapped(basenodes.Box(size=(6.0, 0.1, 6.0)), colour=(0.5, 0.5, 0.5))
    covered = basenodes.Transform(translation=(0.0, 3.0, 0.0), children=[shade])
    children = [Viewpoint(position=(0.0, 0.0, 0.0), orientation=(1.0, 0.0, 0.0, math.pi / 2), fieldOfView=0.6), NavigationInfo(headlight=False),
                DirectionalLight(direction=(0.0, -1.0, 0.0), intensity=3.0), leaf_card('OPAQUE', transmission=0.8), covered]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}) as context:
        for _ in range(3):
            picture = drawn_image(context)
    assert picture[24:40, 24:40].astype(float).mean() < 10


def reflected_card(alpha_mode):
    """A mirror floor seen from above and in front, and a card high behind it, red where its texture is opaque (its left half): the row of the floor that mirrors it."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, 5.25, -4), (2, 5.25, -4), (2, 6.75, -4), (-2, 6.75, -4)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (1, 0), (1, 1), (0, 1)]))
    fields = {'alphaMode': alpha_mode, 'alphaCutoff': 0.5}
    card = scenes.mapped(face, fields, baseTexture=card_texture(), colour=(0.0, 0.0, 0.0), emissiveColor=(1.0, 0.0, 0.0), metallic=0.0, roughness=1.0)
    mirror = basenodes.Appearance(material=basenodes.PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.04))
    children = [Viewpoint(position=(0.0, 3.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(35.0))), NavigationInfo(headlight=False),
                basenodes.Transform(translation=(0.0, -0.1, 0.0), children=[basenodes.Shape(geometry=basenodes.Box(size=(20.0, 0.2, 20.0)), appearance=mirror)]), card]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', reflections={'method': 'rays'}) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        for _ in range(3):
            picture = drawn_image(context)
    return picture[41].astype(float)


def test_a_reflection_of_a_mask_card_shows_the_pixels_its_alpha_keeps():
    row = reflected_card('MASK')
    assert row[27:31, 0].mean() > 100, row[27:31]
    assert row[34:38, 0].mean() < 40, row[34:38]


def test_a_reflection_of_an_opaque_card_shows_all_of_it():
    row = reflected_card('OPAQUE')
    assert row[27:31, 0].mean() > 100 and row[34:38, 0].mean() > 100, row


def traced_rays(context):
    """The ray scene's :class:`~OpenGLContext.passes.webgpurays.FrameRays` of the context's frames."""
    import gc

    from OpenGLContext.passes import webgpurays

    found = [each for each in gc.get_objects() if isinstance(each, webgpurays.FrameRays) and each.device is context.windowsystem.device]
    assert len(found) == 1
    return found[0]


def test_instanced_tree_meshes_stand_in_the_ray_scene():
    """The 30 trees of the near set are two parts each, at the places the layer draws them."""
    from tests.unit import webgpu_layer_scenes as layers

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(layers.trees_casting_shadows(), size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}) as context:
        for _ in range(3):
            traced = drawn_image(context).astype(int)
        device = context.windowsystem.device
        if not device.ray_queries:
            pytest.skip('no ray queries')
        placed = len(traced_rays(context)._placed)
    assert placed >= 60, placed
    with scene_context(layers.trees_casting_shadows(), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            mapped = drawn_image(context).astype(int)
    difference = np.abs(traced - mapped).max(axis=2)
    assert (difference > 30).mean() < 0.08, (difference > 30).mean()


def reflected_underside(transmission):
    """The floor of a mirror seen from above and in front, with a card two units over it and the sun overhead: the mean of the floor's rows that mirror the card's underside."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    card = leaf_card('OPAQUE', transmission=transmission)
    mirror = basenodes.Appearance(material=basenodes.PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.04))
    children = [Viewpoint(position=(0.0, 3.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(35.0))), NavigationInfo(headlight=False),
                DirectionalLight(direction=(0.0, -1.0, 0.0), intensity=3.0),
                basenodes.Transform(translation=(0.0, -0.1, 0.0), children=[basenodes.Shape(geometry=basenodes.Box(size=(20.0, 0.2, 20.0)), appearance=mirror)]), card]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', reflections={'method': 'rays'}, shadowing={'method': 'rays'}) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        for _ in range(3):
            picture = drawn_image(context)
    return picture[40:60, 20:44].astype(float)


def test_the_underside_of_a_leaf_that_a_reflection_shows_is_lit_by_the_sun_behind_it():
    dull, glowing = reflected_underside(0.0), reflected_underside(0.8)
    assert glowing[..., 1].mean() > dull[..., 1].mean() + 15, (dull.mean(axis=(0, 1)), glowing.mean(axis=(0, 1)))


def test_the_diffuse_transmission_of_a_material_is_a_word_of_its_hit_record():
    from OpenGLContext.passes import webgpurays

    block = bytearray(webgpuscene_mapping())
    assert webgpurays.transmission_word(bytes(block)) == 0
    assert webgpurays.transmission_word(None) == 0
    block[272:288] = np.array([0.5, 1.0, 0.0, 0.25], np.float32).tobytes()
    word = webgpurays.transmission_word(bytes(block))
    assert (word >> 24, (word >> 16) & 255, (word >> 8) & 255, word & 255) == (64, 128, 255, 0)


def webgpuscene_mapping():
    from OpenGLContext.passes import webgpuscene
    from OpenGLContext.scenegraph.texturemapping import texture_mapping

    return webgpuscene.mapping_bytes(texture_mapping(None, None))


def holed_card_floor(mode, monkeypatch, sun=False):
    """The brightness of the floor under a wide card, ambient light alone and traced occlusion, where the card is opaque but for a hole over the floor the eye sees.

    The picture is three quarters opaque, so the card is kept whole by a thinned copy of it, which has no hole, and is met by every ray of the occlusion pass that
    crosses it, where a ray that reads the picture meets it only outside the hole.
    """
    monkeypatch.setenv('OPENGLCONTEXT_RAY_ALPHA', mode)
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    rows = np.zeros((16, 16, 4), np.uint8)
    rows[..., :3] = (40, 160, 40)
    rows[..., 3] = 255
    rows[4:12, 4:12, 3] = 0
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-1, 2, -1), (1, 2, -1), (1, 2, 1), (-1, 2, 1)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (1, 0), (1, 1), (0, 1)]))
    card = scenes.mapped(face, {'alphaMode': 'MASK', 'alphaCutoff': 0.5}, baseTexture=scenes.picture_texture(rows), metallic=0.0, roughness=0.9)
    wide = basenodes.Transform(scale=(10.0, 1.0, 10.0), children=[card])
    children = [Viewpoint(position=(0.0, 1.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False), floor(), wide]
    if sun:
        children.append(DirectionalLight(direction=(0.0, -1.0, 0.0), intensity=3.0))
    options = dict(ibl='off', shadowing={'method': 'rays'}) if sun else dict(ibl='analytic', occlusion={'method': 'rays', 'radius': 12.0})
    with scene_context(children, size=SIZE, api='vulkan', software=True, **options) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        for _ in range(8):
            picture = drawn_image(context)
    return picture[24:40, 24:40].astype(float).mean()


def test_occlusion_rays_meet_the_thinned_copy_of_a_mask_card_where_asked(monkeypatch):
    exact = holed_card_floor('exact', monkeypatch)
    thinned = holed_card_floor('thinned', monkeypatch)
    assert thinned < 0.9 * exact, (exact, thinned)


def test_a_smooth_reflection_of_a_mask_card_is_read_from_its_picture_where_rays_meet_thinned_copies(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_RAY_ALPHA', 'thinned')
    row = reflected_card('MASK')
    assert row[27:31, 0].mean() > 100, row[27:31]
    assert row[34:38, 0].mean() < 40, row[34:38]


def test_a_shadow_of_a_mask_card_is_read_from_its_picture_where_rays_meet_thinned_copies(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_RAY_ALPHA', 'thinned')
    shaded, clear, _picture = drawn(leaf_card(), shadowing={'method': 'rays'})
    assert shaded < 0.6 * clear, (shaded, clear)


def test_a_shadow_of_a_mask_card_is_the_shadow_of_the_whole_card_where_the_mode_is_coarse(monkeypatch):
    exact = holed_card_floor('exact', monkeypatch, sun=True)
    thinned = holed_card_floor('thinned', monkeypatch, sun=True)
    coarse = holed_card_floor('coarse', monkeypatch, sun=True)
    # the sun reaches the floor through the card's hole where the shadow rays read the picture, and does not where they meet the card's copy
    assert exact > 5.0 and abs(thinned - exact) < 0.1 * exact, (exact, thinned)
    assert coarse < 0.3 * exact, (exact, coarse)
