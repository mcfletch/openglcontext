"""The guides the half-size filters and upsamples weigh neighbours by (``passes/webgpurayfilter.py``, ``shaders/slang/rt_gi_guide.slang``).

The G-buffer is the floor and wall of ``test_ambient_occlusion``, worked out with NumPy, so each guide texel has an answer that follows from the geometry.
"""
import numpy as np
import pytest

from OpenGLContext.passes import gbuffer
from OpenGLContext.passes.webgpurayfilter import guide_of
from tests.unit.test_ambient_occlusion import CAMERA_HEIGHT, PROJECTION, ROTATION, SIZE, scene_buffers
from tests.unit.webgpu_screen_space import depth_texture, gbuffer_textures, read

ROUGHNESS = 0.5


@pytest.fixture(scope='module')
def device(webgpu_device_shared):
    return webgpu_device_shared


@pytest.fixture
def view(device):
    depth, normal, hit, world = scene_buffers(True)
    buffers = gbuffer_textures(device, normal, hit, ROUGHNESS)
    return depth_texture(device, depth), buffers, depth, normal, hit, world


def drawn(device, depth_tex, buffers):
    commands = device.begin_frame()
    guides = guide_of(device, buffers).run(commands, depth_tex, buffers, PROJECTION)
    device.submit(commands)
    return guides


def eye_distance(world):
    """The distance in front of the eye of each world point, the camera being at ``CAMERA_HEIGHT`` above the origin."""
    eye = (world - np.array([0.0, CAMERA_HEIGHT, 0.0])) @ ROTATION.T
    return -eye[..., 2]


def test_a_texel_holds_the_distance_and_normals_of_the_surface_at_its_first_pixel(device, view):
    depth_tex, buffers, _depth, normal, hit, world = view
    guides = drawn(device, depth_tex, buffers)
    shading, flat_guide = read(device, guides.shading), read(device, guides.flat)
    covered = hit[::2, ::2]
    # the surfaces' own planes are flat, so the shading normal and the triangle's are the plane's
    assert covered.sum() > 0.5 * covered.size
    assert shading[..., 3][covered] == pytest.approx(eye_distance(world)[::2, ::2][covered], rel=2e-3)
    assert flat_guide[..., 3][covered] == pytest.approx(eye_distance(world)[::2, ::2][covered], rel=2e-3)
    # away from the crease of the floor and the wall, and the sky, where the depth about a pixel is of one plane
    planar = normal[::2, ::2]
    inside = covered.copy()
    for axis in (0, 1):
        for step in (1, -1):
            inside &= np.einsum('ijk,ijk->ij', planar, np.roll(planar, step, axis)) > 0.999
    inside[[0, -1], :] = inside[:, [0, -1]] = False
    assert np.einsum('ijk,ijk->ij', shading[..., :3], normal[::2, ::2])[inside].min() > 0.999
    assert np.einsum('ijk,ijk->ij', flat_guide[..., :3], normal[::2, ::2])[inside].min() > 0.99


def test_the_sky_has_no_guide(device):
    depth, normal, hit, _world = scene_buffers(True)
    hit = hit.copy()
    hit[SIZE // 2:] = False
    depth = np.where(hit, depth, 1.0)
    buffers = gbuffer_textures(device, normal, hit, ROUGHNESS)
    guides = drawn(device, depth_texture(device, depth), buffers)
    sky = ~hit[::2, ::2]
    assert sky.any() and not sky.all()
    for texture in (guides.shading, guides.flat, guides.surface):
        assert np.abs(read(device, texture)[sky]).max() == 0.0


def test_the_surface_guide_holds_the_roughness_and_the_class(device, view):
    depth_tex, buffers, _depth, _normal, hit, _world = view
    surface = read(device, drawn(device, depth_tex, buffers).surface)
    covered = hit[::2, ::2]
    assert surface[..., 0][covered] == pytest.approx(ROUGHNESS, abs=2.0 / 255.0)
    assert surface[..., 1][covered] == pytest.approx(gbuffer.SURFACE_OPAQUE)


def test_the_passes_of_a_frame_share_one_drawing(device, view, monkeypatch):
    depth_tex, buffers, *_rest = view
    guide = guide_of(device, buffers)
    assert guide_of(device, buffers) is guide
    runs = []
    original = guide._pass.run
    monkeypatch.setattr(guide._pass, 'run', lambda *args, **named: (runs.append(1), original(*args, **named))[1])
    commands = device.begin_frame()
    first = guide.run(commands, depth_tex, buffers, PROJECTION)
    second = guide.run(commands, depth_tex, buffers, PROJECTION)
    device.submit(commands)
    assert first is second
    assert len(runs) == 1


def test_a_g_buffer_written_again_is_drawn_again(device, view, monkeypatch):
    depth_tex, buffers, *_rest = view
    guide = guide_of(device, buffers)
    runs = []
    original = guide._pass.run
    monkeypatch.setattr(guide._pass, 'run', lambda *args, **named: (runs.append(1), original(*args, **named))[1])
    commands = device.begin_frame()
    guide.run(commands, depth_tex, buffers, PROJECTION)
    buffers.written += 1
    guide.run(commands, depth_tex, buffers, PROJECTION)
    device.submit(commands)
    assert len(runs) == 2
    commands = device.begin_frame()
    guide.run(commands, depth_tex, buffers, PROJECTION)
    device.submit(commands)
    assert len(runs) == 3
