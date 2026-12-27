"""Terrain and vegetation write the G-buffer on a WebGPU device, as they do on GL (``test_layer_gbuffer.py``).

The meadow of ``oglc-cover`` is ground, grass clumps and cards. With ambient occlusion on, the ground and the clumps and tree meshes
are drawn again into the G-buffer's targets and hold class 1, a normal and the ambient light they were lit with; cards stay out.
The darkening the occlusion makes of the meadow is held to the GL pass's.
"""
import numpy as np
import pytest

from OpenGLContext.bin.cover_demo import Meadow
from OpenGLContext.passes import gbuffer
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_layer_scenes as scenes
from tests.unit.test_webgpu_gbuffer import Frame
from OpenGLContext.rendersettings import merged

SIZE = 96
#: How far the mean darkening of a frame on WebGPU may be from the GL pass's, as a share of the GL pass's.
AGREEMENT = 0.25


@pytest.fixture(scope='module', autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def meadow_children(meadow, part):
    """The scene's children: all of them, those but the well, the ground with its light and background, or the cover with them."""
    chosen = {'all': lambda each: True,
              'layers': lambda each: type(each).__name__ != 'Transform',
              'ground': lambda each: each is not meadow.cover and type(each).__name__ != 'Transform',
              'cover': lambda each: getattr(each, 'geometry', None) is not meadow.terrain and type(each).__name__ != 'Transform'}[part]
    return [each for each in meadow.children if chosen(each)]


def meadow_image(api, part, surface=False, **options):
    """The meadow after four frames, with ``options``, as floats, and the surface class of each pixel where ``surface`` asks for it on WebGPU."""
    meadow = Meadow(background=False)
    kwargs = {'api': 'webgpu'} if api == 'webgpu' else {}
    with scene_context(meadow_children(meadow, part), size=(SIZE, SIZE), **kwargs, **options) as context:
        position, orientation = meadow.viewpoint()
        context.getViewPlatform().setPosition(position)
        context.getViewPlatform().setOrientation(orientation)
        for _ in range(4):
            meadow.update(context.getViewPlatform().position)
            image = drawn_image(context)
        classes = gbuffer.decode_surface(Frame(context).read('surface'))[2] if surface else None
        return image.astype(float), classes


def darkening(api, part):
    """The mean of what ``occlusion.method`` takes from a frame of the meadow, in levels."""
    plain, _none = meadow_image(api, part)
    occluded, _frame = meadow_image(api, part, occlusion={'method': 'screen', 'radius': 1.0})
    return float((plain.mean(axis=2) - occluded.mean(axis=2)).mean())


@pytest.fixture(scope='module')
def meadow_frame():
    meadow = Meadow(background=False)
    with scene_context(meadow_children(meadow, 'layers'), size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen'}) as context:
        position, orientation = meadow.viewpoint()
        context.getViewPlatform().setPosition(position)
        context.getViewPlatform().setOrientation(orientation)
        for _ in range(4):
            meadow.update(context.getViewPlatform().position)
            drawn_image(context)
        yield Frame(context)


def test_the_ground_and_the_plants_are_static_opaque_surfaces(meadow_frame):
    # The rest of the lower half is the opening of the well, which holds no surface without its lining.
    _roughness, _metallic, classes = gbuffer.decode_surface(meadow_frame.read('surface'))
    assert (classes[SIZE // 2:] == 1).mean() > 0.75


def test_their_roughness_is_that_of_the_gl_layers_and_they_have_no_metal(meadow_frame):
    roughness, metallic, classes = gbuffer.decode_surface(meadow_frame.read('surface'))
    lower = classes[SIZE // 2:] == 1
    assert lower.sum() > 1000
    assert (np.abs(roughness[SIZE // 2:][lower] - 0.9) < 0.01).all()
    assert (metallic[SIZE // 2:][lower] == 0).all()


def test_their_normals_are_unit_vectors_facing_up_on_the_ground(meadow_frame):
    decoded = gbuffer.decode_normal(meadow_frame.read('normal'))[SIZE // 2:]
    assert np.allclose(np.linalg.norm(decoded, axis=-1), 1.0, atol=1e-3)
    assert decoded[..., 1].mean() > 0.2


def test_their_ambient_light_is_written_and_the_specular_light_is_not(meadow_frame):
    lower = meadow_frame.read('ambient_diffuse')[SIZE // 2:, :, :3]
    assert lower.mean() > 0.01
    assert (lower >= 0).all()
    assert meadow_frame.read('ambient_specular')[SIZE // 2:, :, :3].max() == 0.0


def test_the_sky_is_left_without_a_surface(meadow_frame):
    _roughness, _metallic, classes = gbuffer.decode_surface(meadow_frame.read('surface'))
    assert (classes[:4] == 0).all()


@pytest.mark.parametrize('part', ['all', 'cover'])
def test_occlusion_darkens_the_meadow_as_much_as_it_does_on_gl(part):
    gl = darkening('gl', part)
    on_device = darkening('webgpu', part)
    assert gl > 0.2
    assert abs(on_device - gl) < AGREEMENT * gl


@pytest.mark.parametrize('api', ['gl', 'webgpu'])
def test_open_ground_with_nothing_over_it_is_left_alone_by_occlusion(api):
    plain, _none = meadow_image(api, 'ground')
    occluded, classes = meadow_image(api, 'ground', surface=api == 'webgpu', occlusion={'method': 'screen', 'radius': 1.0})
    if classes is not None:
        assert (classes[SIZE // 2:] == 1).mean() > 0.75
    assert abs((plain.mean(axis=2) - occluded.mean(axis=2)).mean()) < 0.2


def seen(children, **options):
    """The G-buffer of ``children`` (a view and a sun are added) after a frame on WebGPU, with ambient occlusion on."""
    with scene_context([scenes.seen_from(position=(0, 5.0, 14.0)), scenes.sun(), *children], size=(SIZE, SIZE), api='webgpu', **merged({'occlusion': {'method': 'screen'}}, options)) as context:
        drawn_image(context)
        _roughness, _metallic, classes = gbuffer.decode_surface(Frame(context).read('surface'))
        return classes


def test_tree_meshes_write_class_one():
    assert (seen([scenes.trees()]) == 1).sum() > 20


def test_grass_clumps_write_class_one():
    assert (seen([scenes.clumps()]) == 1).sum() > 20


def test_cards_write_no_surface():
    assert (seen([scenes.cards()]) == 0).all()


def test_a_tile_of_a_streamed_ground_writes_class_one():
    ground = scenes.a_tile_of_a_streamed_ground()[2]
    assert (seen([ground]) == 1).sum() > 200
