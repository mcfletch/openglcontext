"""Terrain and vegetation write the G-buffer on GL, WebGPU and Vulkan.

The meadow of ``oglc-cover`` is ground, grass clumps, tree meshes and cards. With ambient occlusion on, the ground, the
clumps and the tree meshes hold class 1, a normal and the ambient light they were lit with. The GL passes write the
attachments as they shade, and the device pass draws the surfaces again into them. The darkening the occlusion makes of
the meadow on a device is held to the GL pass's.
"""
import numpy as np
import pytest

from OpenGLContext.bin.cover_demo import Meadow
from OpenGLContext.passes import gbuffer
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers import webgpu_layer_scenes as scenes
from tests.helpers.apis import DEVICE_APIS, DRAWING_APIS, on
from tests.helpers.drawn_gbuffer import CHANNELS, drawn_gbuffer
from OpenGLContext.rendersettings import merged

SIZE = 96
#: How far the mean darkening of a frame on a device may be from the GL pass's, as a share of the GL pass's.
AGREEMENT = 0.25


each_api = pytest.mark.parametrize('api', DRAWING_APIS)
each_device = pytest.mark.parametrize('api', DEVICE_APIS)


def meadow_children(meadow, part):
    """The scene's children: all of them, those but the well, the ground with its light and background, or the cover with them."""
    chosen = {'all': lambda each: True,
              'layers': lambda each: type(each).__name__ != 'Transform',
              'ground': lambda each: each is not meadow.cover and type(each).__name__ != 'Transform',
              'cover': lambda each: getattr(each, 'geometry', None) is not meadow.terrain and type(each).__name__ != 'Transform'}[part]
    return [each for each in meadow.children if chosen(each)]


def meadow_image(api, part, surface=False, **options):
    """The meadow after four frames, with ``options``, as floats, and the surface class of each pixel where ``surface`` asks for it."""
    meadow = Meadow(background=False)
    with scene_context(meadow_children(meadow, part), size=(SIZE, SIZE), **on(api), **options) as context:
        position, orientation = meadow.viewpoint()
        context.getViewPlatform().setPosition(position)
        context.getViewPlatform().setOrientation(orientation)
        for _ in range(4):
            meadow.update(context.getViewPlatform().position)
            image = drawn_image(context)
        classes = gbuffer.decode_surface(drawn_gbuffer(context, api, (SIZE, SIZE)).read('surface'))[2] if surface else None
        return image.astype(float), classes


def darkening(api, part):
    """The mean of what ``occlusion.method`` takes from a frame of the meadow, in levels."""
    plain, _none = meadow_image(api, part)
    occluded, _frame = meadow_image(api, part, occlusion={'method': 'screen', 'radius': 1.0})
    return float((plain.mean(axis=2) - occluded.mean(axis=2)).mean())


class Meadows:
    """The attachments of the meadow's fourth frame, read once for each API."""

    def __init__(self):
        self._read = {}

    def __call__(self, api):
        if api not in self._read:
            meadow = Meadow(background=False)
            with scene_context(meadow_children(meadow, 'layers'), size=(SIZE, SIZE), occlusion={'method': 'screen'},
                               **on(api)) as context:
                position, orientation = meadow.viewpoint()
                context.getViewPlatform().setPosition(position)
                context.getViewPlatform().setOrientation(orientation)
                for _ in range(4):
                    meadow.update(context.getViewPlatform().position)
                    drawn_image(context)
                drawn = drawn_gbuffer(context, api, (SIZE, SIZE))
                self._read[api] = {name: drawn.read(name) for name in CHANNELS}
        return self._read[api]


@pytest.fixture(scope='module')
def meadows():
    return Meadows()


@each_api
def test_the_ground_and_the_plants_are_static_opaque_surfaces(api, meadows):
    # The rest of the lower half is the opening of the well, which holds no surface without its lining.
    _roughness, _metallic, classes = gbuffer.decode_surface(meadows(api)['surface'])
    assert (classes[SIZE // 2:] == 1).mean() > 0.75


@each_api
def test_their_roughness_is_that_of_the_gl_layers_and_they_have_no_metal(api, meadows):
    roughness, metallic, classes = gbuffer.decode_surface(meadows(api)['surface'])
    lower = classes[SIZE // 2:] == 1
    assert lower.sum() > 1000
    assert (np.abs(roughness[SIZE // 2:][lower] - 0.9) < 0.01).all()
    assert (metallic[SIZE // 2:][lower] == 0).all()


@each_api
def test_their_normals_are_unit_vectors_facing_up_on_the_ground(api, meadows):
    decoded = gbuffer.decode_normal(meadows(api)['normal'])[SIZE // 2:]
    assert np.allclose(np.linalg.norm(decoded, axis=-1), 1.0, atol=1e-3)
    assert decoded[..., 1].mean() > 0.2


@each_api
def test_their_ambient_light_is_written_and_the_specular_light_is_not(api, meadows):
    lower = meadows(api)['ambient_diffuse'][SIZE // 2:, :, :3]
    assert lower.mean() > 0.01
    assert (lower >= 0).all()
    assert meadows(api)['ambient_specular'][SIZE // 2:, :, :3].max() == 0.0


@each_api
def test_the_sky_is_left_without_a_surface(api, meadows):
    _roughness, _metallic, classes = gbuffer.decode_surface(meadows(api)['surface'])
    assert (classes[:4] == 0).all()


@each_device
@pytest.mark.needs_api('gl')
@pytest.mark.parametrize('part', ['all', 'cover'])
def test_occlusion_darkens_the_meadow_as_much_as_it_does_on_gl(part, api):
    gl = darkening('gl', part)
    on_device = darkening(api, part)
    assert gl > 0.2
    assert abs(on_device - gl) < AGREEMENT * gl


@each_api
def test_open_ground_with_nothing_over_it_is_left_alone_by_occlusion(api):
    plain, _none = meadow_image(api, 'ground')
    occluded, classes = meadow_image(api, 'ground', surface=True, occlusion={'method': 'screen', 'radius': 1.0})
    assert (classes[SIZE // 2:] == 1).mean() > 0.75
    assert abs((plain.mean(axis=2) - occluded.mean(axis=2)).mean()) < 0.2


def seen(api, children, **options):
    """The G-buffer of ``children`` (a view and a sun are added) after a frame, with ambient occlusion on."""
    with scene_context([scenes.seen_from(position=(0, 5.0, 14.0)), scenes.sun(), *children], size=(SIZE, SIZE),
                       **on(api), **merged({'occlusion': {'method': 'screen'}}, options)) as context:
        drawn_image(context)
        _roughness, _metallic, classes = gbuffer.decode_surface(drawn_gbuffer(context, api, (SIZE, SIZE)).read('surface'))
        return classes


@each_api
def test_tree_meshes_write_class_one(api):
    assert (seen(api, [scenes.trees()]) == 1).sum() > 20


@each_api
def test_grass_clumps_write_class_one(api):
    assert (seen(api, [scenes.clumps()]) == 1).sum() > 20


@each_device
def test_cards_write_no_surface_on_a_device(api):
    assert (seen(api, [scenes.cards()]) == 0).all()


@pytest.mark.needs_api('gl')
def test_cards_write_class_one_as_the_gl_pass_shades_them():
    assert (seen('gl', [scenes.cards()]) == 1).sum() > 20


@each_api
def test_a_tile_of_a_streamed_ground_writes_class_one(api):
    ground = scenes.a_tile_of_a_streamed_ground()[2]
    assert (seen(api, [ground]) == 1).sum() > 200


@each_api
@pytest.mark.parametrize('layer', ['trees', 'clumps', 'cards'])
def test_the_ambient_light_a_plant_writes_is_the_part_of_its_colour(api, layer):
    if layer == 'cards' and api != 'gl':
        pytest.skip('cards write no surface on a device')
    # The passes subtract it from the lit colour, so it holds the plant's own colour: the brightest ambient light of the layers,
    # (0.5, 0.58, 0.66), has a luminance of 0.57.
    with scene_context([scenes.seen_from(position=(0, 5.0, 14.0)), scenes.sun(), getattr(scenes, layer)()], size=(SIZE, SIZE),
                       **on(api), **merged({'occlusion': {'method': 'screen'}}, {})) as context:
        drawn_image(context)
        drawn = drawn_gbuffer(context, api, (SIZE, SIZE))
        surface, ambient = np.array(drawn.read('surface')), np.array(drawn.read('ambient_diffuse'))[..., :3]
    plants = gbuffer.decode_surface(surface)[2] == 1
    colour, light = surface[plants][:, 3], ambient[plants] @ (0.2126, 0.7152, 0.0722)
    assert plants.sum() > 20
    assert (light > 0).all()
    assert (light <= 0.6 * colour + 0.004).all()


@each_api
@pytest.mark.parametrize('part', ['ground', 'cover'])
def test_a_layer_has_the_colours_of_a_plain_frame_in_a_linear_one(api, part):
    # Occlusion of a millimetre hides nothing, and the frame is drawn in linear light and encoded by the composite.
    plain, _none = meadow_image(api, part)
    linear, _frame = meadow_image(api, part, occlusion={'method': 'screen', 'radius': 0.001})
    assert np.abs(plain - linear).max() <= 2
