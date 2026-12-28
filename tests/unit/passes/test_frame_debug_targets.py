"""The named intermediate targets of a device frame (:mod:`OpenGLContext.passes.device.debugtargets`) and the log of its passes (:mod:`OpenGLContext.debug.passlog`)."""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.debug.passlog import PassLog  # noqa: E402 after the skip
from OpenGLContext.passes import normalcoding  # noqa: E402 after the skip
from OpenGLContext.passes.device import debugtargets  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (64, 64)


def scene():
    material = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))
    return [
        Viewpoint(position=(0.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(12.0, 0.2, 12.0)), appearance=material)]),
        Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=material)]),
    ]


@pytest.fixture
def frame(monkeypatch):
    """A context that has drawn frames with the ray options on, and the log of the passes it recorded."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_DEBUG_TARGETS', '1')
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off', occlusion={'method': 'rays'}, shadowing={'method': 'rays'}, quality={'temporalAA': 'taau', 'renderScale': 0.5}, bloom=True) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('%s offers no ray queries' % (context.windowsystem.device.description,))
        log = PassLog.attach(context.windowsystem.device)
        for _ in range(4):
            drawn_image(context)
        yield context, log


def test_the_catalogue_names_each_target_once_with_a_known_view():
    views = {'colour', 'depth', 'normal', 'vector', 'index', 'surface', 'unit', 'alpha', 'motion', 'cache'}
    assert all(each.name == name and each.view in views for name, each in debugtargets.TARGETS.items())


def test_the_targets_a_frame_leaves_are_named_in_the_order_of_the_catalogue(frame):
    context, _log = frame
    found = debugtargets.names(context)
    for name in ('shadow-mask', 'gbuffer.normal', 'gbuffer.surface', 'occlusion.occlusion', 'scene', 'scene-depth', 'temporal.history', 'output'):
        assert name in found
    assert found == [name for name in debugtargets.TARGETS if name in found]


def test_a_target_reads_back_at_the_size_the_catalogue_gives(frame):
    context, _log = frame
    scene_size = debugtargets.read(context, 'scene').shape[:2]
    assert scene_size == (SIZE[1] // 2, SIZE[0] // 2)
    assert debugtargets.read(context, 'gbuffer.normal').shape[:2] == scene_size
    assert debugtargets.read(context, 'occlusion.occlusion').shape[:2] == tuple((each + 1) // 2 for each in scene_size)
    assert debugtargets.read(context, 'output').shape[:2] == (SIZE[1], SIZE[0])


def test_a_picture_is_an_image_with_a_legend(frame):
    context, _log = frame
    for name in ('scene', 'scene-depth', 'gbuffer.normal', 'gbuffer.surface', 'shadow-mask', 'occlusion.occlusion'):
        image, legend = debugtargets.picture(context, name)
        assert image.dtype == np.uint8 and image.ndim == 3 and image.shape[2] == 3
        assert legend


def test_the_floor_seen_from_above_faces_the_camera(frame):
    context, _log = frame
    code = debugtargets.read(context, 'gbuffer.normal')[8, 3, :2]
    normal = normalcoding.decode(code[None, :].astype(np.float64))[0]
    assert normal[2] > 0.99


def test_a_target_the_frame_did_not_write_is_a_key_error(frame):
    context, _log = frame
    with pytest.raises(KeyError, match='ray-gi.cache'):
        debugtargets.read(context, 'ray-gi.cache')


def test_the_pass_log_lists_the_passes_of_the_frame_in_order(frame):
    _context, log = frame
    passes = log.frame_with(5)
    names = [each.name for each in passes]
    assert 'rt_shadow_mask:mask_compute' in names
    assert names.index('rt_shadow_mask:mask_compute') < names.index('taa_compute:resolve_compute') < names.index('bloom:composite_fragment')
    resolve = passes[names.index('taa_compute:resolve_compute')]
    assert resolve.kind == 'compute' and resolve.size == SIZE


def test_the_normal_view_decodes_the_octahedral_code():
    codes = normalcoding.encode(np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0]]))
    texels = np.zeros((1, 3, 2), np.float32)
    texels[0, 1], texels[0, 2] = codes[0], codes[1]
    image, _legend = debugtargets.draw('gbuffer.normal', texels, covered=np.array([[False, True, True]]))
    assert image[0, 0].tolist() == [0, 0, 0]
    assert image[0, 1].tolist() == [128, 128, 255]
    assert image[0, 2].tolist() == [255, 128, 128]


def test_the_depth_view_ramps_between_the_nearest_and_the_farthest_surface():
    depth = np.linspace(0.2, 0.8, 100, dtype=np.float32).reshape(10, 10, 1)
    image, legend = debugtargets.draw('scene-depth', depth)
    assert image[0, 0].sum() < image[9, 9].sum()
    assert '0.2' in legend


def test_the_shadow_maps_are_a_target_where_the_frame_draws_them(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_DEBUG_TARGETS', '1')
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'maps'}) as context:
        for _ in range(3):
            drawn_image(context)
        assert 'shadow-maps' in debugtargets.names(context)
        depths = debugtargets.read(context, 'shadow-maps', layer=0)
        assert depths.shape[2] == 1 and depths.min() < depths.max() <= 1.0
        image, legend = debugtargets.picture(context, 'shadow-maps')
        assert image.shape[2] == 3 and legend
