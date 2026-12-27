"""The tile lists the device makes (``light_bin.slang``): the lights of each tile in the order of the light buffer, more of them than a work group's lanes."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.passes import webgpulightbin, webgpulights  # noqa: E402 after the skip
from OpenGLContext.render.device import BufferUsage, TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

AREA = (0.0, 0.0, 256.0, 160.0)
CLIP = np.array([[1.2, 0.0, 0.0, 0.0], [0.0, 1.9, 0.0, 0.0], [0.0, 0.0, -1.02, -1.0], [0.0, 0.0, -0.2, 0.0]])


@pytest.fixture(scope='module')
def device():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create()
    yield made
    made.close()


def lamps(count, seed=3):
    """``count`` point lights in front of the eye, each reaching a few metres."""
    generator = np.random.default_rng(seed)
    rows = np.zeros((count, webgpulights.ROW_FLOATS), dtype=np.float32)
    rows[:, webgpulights.KIND] = 2.0
    rows[:, webgpulights.INTENSITY] = 4.0
    rows[:, webgpulights.COLOUR] = 1.0
    rows[:, webgpulights.ATTENUATION] = (0.0, 0.0, 1.0)
    rows[:, webgpulights.FLOOR] = 1.0
    rows[:, webgpulights.POSITION] = np.column_stack([generator.uniform(-8, 8, count), generator.uniform(-5, 5, count), generator.uniform(-30, -3, count)])
    return rows


def binned(device, rows, depth=None):
    """The tile words the device makes for ``rows``, with the farthest surface of every tile at ``depth`` (a depth buffer value) where it is given."""
    view = webgpulights.view_lights(rows, CLIP, AREA, on_device=True)
    shape = view.on_device
    lights = device.create_buffer(BufferUsage.STORAGE, data=view.rows.tobytes())
    tiles = device.create_buffer(BufferUsage.STORAGE, size=4 * shape.words)
    frame = device.begin_frame()
    surfaces = None
    if depth is not None:
        surfaces = device.create_texture(int(AREA[2]), int(AREA[3]), TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER | TextureUsage.SAMPLED)
        with frame.render_pass(None, surfaces, depth_clear=depth):
            pass
    webgpulightbin.LightBin(device).run(frame, [(shape, 0, len(rows), 0)], lights, tiles, surfaces)
    device.submit(frame)
    device.wait_idle()
    return view, shape, np.frombuffer(tiles.read(4 * shape.words), dtype=np.uint32)


def device_lists(device, rows, depth=None):
    _view, shape, words = binned(device, rows, depth)
    count = shape.grid[0] * shape.grid[1]
    return shape.grid, [[int(each) for each in words[int(words[1 + 2 * tile]):int(words[1 + 2 * tile]) + int(words[2 + 2 * tile] & 0xFFFF)]]
                        for tile in range(count)]


@pytest.mark.parametrize('count', [9, 64, 65, 130, 200])
def test_each_tile_lists_the_lights_the_host_lists_in_the_order_of_the_light_buffer(device, count):
    rows = lamps(count)
    grid, found = device_lists(device, rows)
    host = webgpulights.bin_rows(rows, CLIP, AREA)
    assert host.grid == grid
    for tile, listed in enumerate(found):
        expected = sorted(host.lights_of(tile % grid[0], tile // grid[0]))
        assert listed == expected, 'tile %d' % (tile,)
    assert any(len(listed) > 0 for listed in found)


def test_one_work_group_is_made_for_each_tile(device, monkeypatch):
    from OpenGLContext.backends.vulkan import encoders as vulkan_encoders
    from OpenGLContext.backends.vulkan import device as vulkan_device

    groups = []
    real = vulkan_encoders._VulkanComputeEncoder.dispatch

    def recording(self, x, y=1, z=1):
        groups.append((x, y, z))
        return real(self, x, y, z)

    monkeypatch.setattr(vulkan_encoders._VulkanComputeEncoder, 'dispatch', recording)
    grid, _found = device_lists(device, lamps(20))
    assert (grid[0], grid[1], 1) in groups


def test_a_light_wholly_behind_the_farthest_surface_of_a_tile_is_left_out_of_its_list(device):
    """The surfaces of every tile are 5 m in front of the eye: a lamp whose reach ends nearer than that stays, and one whose reach starts farther goes."""
    rows = lamps(130)
    # Dim lamps, each reaching about 3 m.
    rows[:, webgpulights.INTENSITY] = 0.02
    view, shape, words = binned(device, rows, depth=0.99)
    # The distance in front of the eye a depth buffer value of 0.99 is, for CLIP's c22 and c32: CLIP is the frame's projection, whose clip z
    # is the depth buffer's 0 to 1.
    far = CLIP[3, 2] / (0.99 + CLIP[2, 2])
    nearest = -view.rows[:, webgpulights.POSITION][:, 2] - view.rows[:, webgpulights.REACH]
    host = webgpulights.bin_rows(rows, CLIP, AREA)
    kept = dropped = 0
    for tile in range(shape.tiles):
        expected = sorted(host.lights_of(tile % shape.grid[0], tile // shape.grid[0]))
        length = int(words[2 + 2 * tile])
        listed = [int(each) for each in words[int(words[1 + 2 * tile]):int(words[1 + 2 * tile]) + (length & 0xFFFF)]]
        assert listed == [each for each in expected if nearest[each] <= far * 1.001], 'tile %d' % (tile,)
        # The high half of the length is what the tile's rectangle lists, which the choice of a pixel's lights is made by.
        assert length >> 16 == len(expected)
        kept += len(listed)
        dropped += len(expected) - len(listed)
    assert kept > 0 and dropped > 0


def test_without_a_depth_the_length_holds_the_rectangles_lights_in_both_halves(device):
    _view, shape, words = binned(device, lamps(64))
    lengths = words[2:2 + 2 * shape.tiles:2]
    assert (lengths >> 16 == lengths & 0xFFFF).all()
