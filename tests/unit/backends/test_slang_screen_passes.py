"""The screen-space passes and the presenter, built from their Slang modules, draw the same on WebGPU and on Vulkan.

Each scene is drawn with the option on, on the CPU rasteriser of each API, and the pictures are compared channel by channel.

The GLSL screen passes of OpenGL are held to the Slang ones the same way: each pass is given the same buffers, made with NumPy, on
OpenGL and on a Vulkan device, and what they write is compared.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skip
from OpenGLContext.passes import gbuffer, temporalaa  # noqa: E402 after the skip
from OpenGLContext.passes.ambientocclusion import AmbientOcclusion  # noqa: E402 after the skip
from OpenGLContext.passes.framehistory import FrameHistory  # noqa: E402 after the skip
from OpenGLContext.passes.screenspacegi import ScreenSpaceGI  # noqa: E402 after the skip
from OpenGLContext.passes.screenspacereflections import ScreenSpaceReflections  # noqa: E402 after the skip
from OpenGLContext.passes.taapass import TemporalResolve  # noqa: E402 after the skip
from OpenGLContext.passes.device.screenocclusion import ScreenOcclusion  # noqa: E402 after the skip
from OpenGLContext.passes.device.colorhistory import ColorHistory  # noqa: E402 after the skip
from OpenGLContext.passes.device.screenbounce import ScreenBounce  # noqa: E402 after the skip
from OpenGLContext.passes.device.screenreflections import ScreenReflections  # noqa: E402 after the skip
from OpenGLContext.passes.device.temporalresolve import HistoryResolve  # noqa: E402 after the skip
from OpenGLContext.render import backend  # noqa: E402 after the skip
from OpenGLContext.render.api import for_api  # noqa: E402 after the skip
from OpenGLContext.render.device import TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import api_unavailable, software_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import draw_scene, scene_context  # noqa: E402 after the skip
from OpenGLContext.windowsystem import webgpupresent  # noqa: E402 after the skip
from tests.helpers import ambient_occlusion as ao_buffers  # noqa: E402 after the skip
from tests.helpers import ambient_occlusion_frame as occlusion  # noqa: E402 after the skip
from tests.helpers import screen_space_gi_frame as bounce  # noqa: E402 after the skip
from tests.helpers import screen_space_reflections as ssr_buffers  # noqa: E402 after the skip
from tests.helpers import screen_space_reflections_frame as reflections  # noqa: E402 after the skip
from tests.helpers import webgpu_screen_space as on_device  # noqa: E402 after the skip
from tests.helpers.slang_modules import device_of  # noqa: E402 after the skip
from tests.helpers.webgpu_present import FakeSurface  # noqa: E402 after the skip

APIS = ('webgpu', 'vulkan')

#: The scene, the frames drawn of it, and the options.
CASES = {
    'ambient occlusion': (occlusion.room, 2, {'occlusion': {'method': 'screen', 'radius': 1.0}}),
    'reflections': (reflections.room, 5, {'reflections': {'method': 'screen'}}),
    'reflections and occlusion applied in one draw': (
        reflections.room, 5, {'reflections': {'method': 'screen'}, 'occlusion': {'method': 'screen', 'radius': 1.0}}),
    'bounce light, reflections and occlusion upscaled': (
        bounce.room, 8, {'reflections': {'method': 'screen'}, 'gi': {'method': 'screen'}, 'occlusion': {'method': 'screen'}, 'quality': {'temporalAA': 'taau', 'renderScale': 0.5}}),
    'temporal anti-aliasing': (occlusion.room, 8, {'quality': {'temporalAA': 'taa'}}),
}


@pytest.fixture(autouse=True)
def both_apis_are_available(monkeypatch, built_at_once):
    for api in APIS:
        reason = api_unavailable(api, software=True)
        if reason:
            pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_WEBGPU_ADAPTER', 'software')
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')


def pictured(api, room, count, definition):
    image = draw_scene(room(), size=(96, 96), api=api, software=True, frames=count, **definition)
    return image.astype(int)


@pytest.mark.parametrize('name', sorted(CASES))
def test_a_frame_with_the_option_is_the_same_on_each_api(name):
    webgpu, vulkan = (pictured(api, *CASES[name]) for api in APIS)
    assert webgpu.any()
    assert np.abs(webgpu - vulkan).max() <= 2


@pytest.mark.parametrize('format', [TextureFormat.RGBA8_UNORM, TextureFormat.BGRA8_UNORM, TextureFormat.RGBA8_SRGB],
                         ids=lambda format: format.value)
@pytest.mark.parametrize('api', APIS)
def test_a_frame_presented_to_a_surface_holds_the_frames_display_values(api, format):
    device = device_of(api)
    try:
        surface = FakeSurface(device, formats=(format,))
        presenter = webgpupresent.Presenter(device, surface)
        presenter.configure((16, 8))
        frame = device.create_texture(16, 8, TextureFormat.RGBA8_UNORM,
                                      TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC)
        texels = np.full((8, 16, 4), 255, np.uint8)
        texels[..., 0] = np.arange(16)[None, :] * 16
        texels[..., 1] = np.arange(8)[:, None] * 32
        texels[..., 2] = 3
        frame.write(texels)
        assert presenter.present(frame)
        shown = device.read_texture(surface.texture).astype(int)
    finally:
        messages = list(getattr(device, 'messages', []))
        device.close()
    if format is TextureFormat.BGRA8_UNORM:
        shown = shown[..., [2, 1, 0, 3]]
    assert np.abs(shown - texels.astype(int)).max() <= 1
    assert not messages


def test_a_pass_writes_its_blocks_to_buffers_in_turn_a_frame_at_a_time():
    """The runs of one frame write one buffer, and the next frame the next, which a frame still running does not read."""
    from OpenGLContext.passes.device import screenreflections
    from OpenGLContext.passes.device.fullscreenpass import COLOUR, SAMPLED, ScreenPass

    device = device_of('vulkan')
    try:
        rgba = TextureFormat.RGBA16_FLOAT
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
        size = screenreflections.BLOCK_BYTES
        screen = ScreenPass(device, 'ssr_resolve', 'resolve_fragment', (rgba,), (COLOUR, COLOUR, COLOUR, SAMPLED, COLOUR), size, filter='linear')
        colours = [device.create_texture(8, 8, rgba, usage) for _ in range(5)]
        output = device.create_texture(8, 8, rgba, usage)
        blocks = [bytes([number]) * size for number in (7, 9, 11)]
        for each in blocks[:2]:
            frame = device.begin_frame()
            screen.run(frame, (output,), each, colours)
            device.submit(frame)
        frame = device.begin_frame()
        screen.run(frame, (output,), bytes(size), colours)
        screen.run(frame, (output,), blocks[2], colours)
        device.submit(frame)
        device.timeline.wait_all()
        held = [buffer.read(size) for buffer, _group in screen._blocks]
    finally:
        messages = list(getattr(device, 'messages', []))
        device.close()
    assert sorted(held) == sorted(blocks)
    assert not messages


def test_the_screen_space_passes_of_a_device_share_one_pyramid_of_each_frames_depth():
    from OpenGLContext.passes.device import screenreflections

    device = device_of('vulkan')
    try:
        depth = device.create_texture(32, 32, TextureFormat.DEPTH24, TextureUsage.RENDER | TextureUsage.SAMPLED)
        pair = screenreflections.hiz_of(device)
        assert screenreflections.hiz_of(device) is pair
        built = []
        for each in pair._hizs:
            original = each.build
            each.build = lambda frame, drawn, *levels, _original=original: built.append(1) or _original(frame, drawn, *levels)
        first = device.begin_frame()
        pyramid, earlier, levels = pair.step(first, depth)
        assert pair.step(first, depth)[0] is pyramid and earlier is None and levels == pyramid.mip_levels and built == [1]
        device.submit(first)
        second = device.begin_frame()
        again, before, _levels = pair.step(second, depth)
        assert again is not pyramid and before is pyramid and built == [1, 1]
        device.submit(second)
    finally:
        messages = list(getattr(device, 'messages', []))
        device.close()
    assert not messages


SIZE = ao_buffers.SIZE
PROJECTION = ao_buffers.PROJECTION
IDENTITY = np.identity(4)


@pytest.fixture
def vulkan():
    """A Vulkan device, with a GL context current beside it for the pass it is compared with, both on the CPU rasteriser."""
    if not translator_found():
        pytest.skip('no WGSL to SPIR-V translator (naga)')
    reason = software_unavailable('gl')
    if reason:
        pytest.skip(reason)
    device = device_of('vulkan')
    with scene_context([], size=(SIZE, SIZE), api='gl', software=True), backend.use(for_api('gl')):
        yield device
    messages = list(getattr(device, 'messages', []))
    device.close()
    assert not messages


def recorded(device, record):
    """What ``record(frame)`` returns, its draws submitted."""
    frame = device.begin_frame()
    result = record(frame)
    device.submit(frame)
    return result


def paneled(depth, normal, hit, distance=2.0):
    """The buffers with a panel facing the camera in front of a part of the scene, for edges between two surfaces."""
    clip = np.array([0.0, 0.0, -distance, 1.0]) @ PROJECTION
    value = clip[2] / clip[3] * 0.5 + 0.5
    area = np.zeros(hit.shape, bool)
    area[30:60, 33:61] = True
    area &= depth > value
    depth, normal = depth.copy(), normal.copy()
    depth[area], normal[area] = value, (0.0, 0.0, 1.0)
    return depth, normal, hit | area


def assert_alike(gl_image, device_image, tolerance=0.01):
    difference = np.abs(gl_image[..., :3] - device_image[..., :3]).max(axis=-1)
    assert np.abs(gl_image[..., :3]).max() > 0.0
    assert difference.max() <= tolerance, '%d texels differ, by up to %.3f' % ((difference > tolerance).sum(), difference.max())


def spoiled(image, value):
    """``image`` with ``value`` in every seventh row and column, or as it is where that is None."""
    image = np.array(image, dtype='f')
    if value is not None:
        image[::7] = value
        image[:, ::7] = value
    return image


#: What a texel of the frame before is where the scene is brighter than a half float holds, and None for a scene that is not.
NOT_FINITE = pytest.mark.parametrize('value', [None, np.inf, np.nan], ids=['finite', 'infinity', 'nan'])


def reflected_on_both(device, roughness, frames, thickness=0.5, value=None):
    """The corrected colour OpenGL and ``device`` hold after reflections are traced over ``frames``, a depth for each frame."""
    _depth, normal, hit, world = ao_buffers.scene_buffers(True)
    roughness = np.broadcast_to(np.asarray(roughness, 'f'), hit.shape)
    stripes = spoiled(ssr_buffers.picture(world, hit), value)

    depth_tex, buffers, *_rest = ssr_buffers.upload()
    surface = np.zeros((SIZE, SIZE, 4), 'f')
    surface[..., 0], surface[..., 3] = roughness, 0.8
    surface[..., 2] = np.where(hit, gbuffer.SURFACE_OPAQUE / 255.0, 0.0)
    buffers.surface.write(np.rint(surface * 255.0).astype('u1'))
    shown, scene = ssr_buffers.make_texture(stripes), ssr_buffers.make_texture(np.zeros((SIZE, SIZE, 3)))
    passes = ScreenSpaceReflections()
    try:
        for number, depth in enumerate(frames):
            depth_tex.write(depth.astype('f4')[..., None])
            corrected, _specular = passes.apply(scene, depth_tex, buffers, PROJECTION, IDENTITY, PROJECTION, 0.6,
                                                thickness=thickness, frame=number)
            passes.remember(shown, PROJECTION)
        ours = ao_buffers.read(corrected, 4, SIZE).copy()
    finally:
        passes.release()
        buffers.delete()
        for each in (depth_tex, shown, scene):
            each.delete()

    textures = on_device.gbuffer_textures(device, normal, hit, roughness)
    shown = on_device.colour_texture(device, stripes)
    scene = on_device.colour_texture(device, np.zeros((SIZE, SIZE, 3)))
    passes = ScreenReflections(device)
    for number, depth in enumerate(frames):
        drawn = on_device.depth_texture(device, depth)

        def record(frame, drawn=drawn, number=number):
            found = passes.apply(frame, scene, drawn, textures, PROJECTION, IDENTITY, 0.6, thickness=thickness, number=number)
            passes.remember(frame, shown, PROJECTION)
            return found

        corrected, _specular = recorded(device, record)
    theirs = on_device.read(device, corrected)
    passes.release()
    return ours, theirs


#: The roughness of every pixel: a mirror, a rough floor whose rays are filtered widely, and bands of the two.
ROUGHNESS = {
    'mirror': 0.04,
    'rough': 0.45,
    'bands of rough and smooth': np.where((np.arange(SIZE) // 8) % 2, 0.5, 0.04)[None, :],
}


@pytest.mark.parametrize('frames', [2, 5])
@pytest.mark.parametrize('name', sorted(ROUGHNESS))
def test_reflections_are_filtered_and_applied_alike(vulkan, name, frames):
    depth = ao_buffers.scene_buffers(True)[0]
    assert_alike(*reflected_on_both(vulkan, ROUGHNESS[name], [depth] * frames))


@NOT_FINITE
def test_reflections_of_a_frame_that_is_not_finite_are_finite_alike(vulkan, value):
    ours, theirs = reflected_on_both(vulkan, 0.3, [ao_buffers.scene_buffers(True)[0]] * 4, value=value)
    assert np.isfinite(ours).all() and np.isfinite(theirs).all()
    assert_alike(ours, theirs)


def test_reflections_leave_out_a_history_of_another_surface_alike(vulkan):
    depth = ao_buffers.scene_buffers(True)[0]
    near = np.full_like(depth, ao_buffers.scene_buffers(True)[0].min())
    # a thickness that takes every hit, so that the frame after the near one has rays to accumulate
    assert_alike(*reflected_on_both(vulkan, 0.3, [depth, depth, near, depth], thickness=1000.0))


def test_ambient_occlusion_is_searched_filtered_and_applied_alike(vulkan):
    depth, normal, hit, _world = ao_buffers.scene_buffers(True)
    depth, normal, hit = paneled(depth, normal, hit)
    light = np.where(hit[..., None], 1.0, 0.0) * np.ones((SIZE, SIZE, 4))

    scene, depth_tex, buffers = ao_buffers.upload(depth, normal, hit, 0.5, 0.5)
    passes = AmbientOcclusion()
    try:
        ours = ao_buffers.read(passes.apply(scene, depth_tex, buffers, PROJECTION, 0.6, 1.0, 0), 4, SIZE).copy()
    finally:
        passes.release()
        buffers.delete()
        depth_tex.delete()
        scene.delete()

    textures = on_device.gbuffer_textures(vulkan, normal, hit, 0.5, diffuse=light, specular=light * 0.5)
    drawn = on_device.depth_texture(vulkan, depth)
    lit = on_device.colour_texture(vulkan, light[..., :3] * 1.5)
    passes = ScreenOcclusion(vulkan)
    corrected = recorded(vulkan, lambda frame: passes.apply(frame, lit, drawn, textures, PROJECTION, 0.6, 1.0, 0))
    assert_alike(ours, on_device.read(vulkan, corrected))
    passes.release()


def test_a_floor_the_depth_buffer_shows_in_steps_is_all_visible_on_a_device(vulkan):
    depth, normal, hit, _world = ao_buffers.scene_buffers(wall=False, projection=ao_buffers.COARSE)
    textures = on_device.gbuffer_textures(vulkan, normal, hit, 0.5)
    drawn = on_device.depth_texture(vulkan, depth)
    passes = ScreenOcclusion(vulkan)
    searched = recorded(vulkan, lambda frame: passes.search(frame, drawn, textures, ao_buffers.COARSE, 0.6, 0))
    ao_buffers.assert_floor_is_open(on_device.read(vulkan, searched)[..., 3], hit)
    passes.release()


@NOT_FINITE
def test_bounce_light_is_gathered_filtered_and_applied_alike(vulkan, value):
    depth, normal, hit, world = ao_buffers.scene_buffers(True)
    stripes = spoiled(ssr_buffers.picture(world, hit), value)
    light = np.where(hit[..., None], 0.5, 0.0) * np.ones((SIZE, SIZE, 4))
    albedo = np.where(hit[..., None], 0.6, 0.0) * np.ones((SIZE, SIZE, 4))

    scene, depth_tex, buffers = ao_buffers.upload(depth, normal, hit, 0.5, 0.5)
    buffers.ambient_diffuse.write(light.astype('f2'))
    buffers.diffuse_colour.write(np.rint(albedo * 255.0).astype('u1'))
    shown = ssr_buffers.make_texture(stripes)
    passes = ScreenSpaceGI(FrameHistory())
    try:
        for number in range(3):
            corrected, _diffuse = passes.apply(scene, depth_tex, buffers, PROJECTION, IDENTITY, 2.0, number)
            passes.history.remember(shown, PROJECTION)
        ours = ao_buffers.read(corrected, 4, SIZE).copy()
    finally:
        passes.release()
        buffers.delete()
        for each in (depth_tex, shown, scene):
            each.delete()

    textures = on_device.gbuffer_textures(vulkan, normal, hit, 0.5, diffuse=light, specular=light)
    textures.diffuse_colour.write(np.rint(albedo * 255.0).astype('u1')[::-1])
    drawn = on_device.depth_texture(vulkan, depth)
    lit = on_device.colour_texture(vulkan, np.where(hit[..., None], 1.5, 0.0) * np.ones((SIZE, SIZE, 3)))
    shown = on_device.colour_texture(vulkan, stripes)
    history = ColorHistory(vulkan)
    passes = ScreenBounce(vulkan, history)
    for number in range(3):
        def record(frame, number=number):
            found = passes.apply(frame, lit, drawn, textures, PROJECTION, IDENTITY, 2.0, number)
            history.remember(frame, shown, PROJECTION)
            return found

        corrected = recorded(vulkan, record)[0]
    theirs = on_device.read(vulkan, corrected)
    assert np.isfinite(ours).all() and np.isfinite(theirs).all()
    assert_alike(ours, theirs)
    passes.release()


def test_the_temporal_resolve_blends_alike(vulkan):
    depth = ao_buffers.scene_buffers(True)[0]
    random = np.random.default_rng(5)
    pictures = [random.random((SIZE, SIZE, 3)) for _ in range(3)]
    plans = [temporalaa.FramePlan(number, number, (0.25, -0.125), number > 0, None, (SIZE, SIZE), (SIZE, SIZE))
             for number in range(3)]

    _scene, depth_tex, buffers = ao_buffers.upload(depth, *ao_buffers.scene_buffers(True)[1:3])
    scenes = [ssr_buffers.make_texture(picture) for picture in pictures]
    passes = TemporalResolve()
    try:
        for plan, scene in zip(plans, scenes):
            resolved = passes.resolve(scene, depth_tex, plan, PROJECTION)
        ours = ao_buffers.read(resolved, 4, SIZE).copy()
    finally:
        passes.release()
        buffers.delete()
        for each in (depth_tex, _scene, *scenes):
            each.delete()

    drawn = on_device.depth_texture(vulkan, depth)
    passes = HistoryResolve(vulkan, compute=False)
    for plan, picture in zip(plans, pictures):
        scene = on_device.colour_texture(vulkan, picture)

        def record(frame, scene=scene, plan=plan):
            passes.begin(frame)
            return passes.resolve(scene, drawn, plan, PROJECTION)

        resolved = recorded(vulkan, record)
    assert_alike(ours, on_device.read(vulkan, resolved))
    passes.release()
