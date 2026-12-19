"""Screen-space reflections on a WebGPU device, on a G-buffer made from a mirror floor and a striped wall: the cases of
``test_screen_space_reflections.py`` (GL), with its thresholds.

The camera, floor and wall are the ones of ``test_ambient_occlusion``. The previous frame's colour is the picture the camera sees of the wall
(red and blue stripes by world x) and the floor (grey), so the reflection of the wall in the floor is known: the floor ray reflected about the floor
meets the wall at a point whose stripe is the colour the trace should return.
"""
import numpy as np
import pytest

from OpenGLContext.passes.hiz import level_count
from OpenGLContext.passes.webgpureflections import WebGPUHiZ, WebGPUReflections
from tests.unit.test_ambient_occlusion import CAMERA_HEIGHT, PROJECTION, ROTATION, SIZE, WALL_DISTANCE, scene_buffers
from tests.unit.test_screen_space_reflections import expected, picture
from tests.unit.webgpu_screen_space import colour_texture, depth_texture, gbuffer_textures, read


@pytest.fixture(scope='module')
def device(webgpu_device_shared):
    return webgpu_device_shared


class Scene:
    """The textures of the floor and wall frame, and the reflections of a device over them."""

    def __init__(self, device, roughness=0.04, probe=0.0, lit=0.0):
        self.device = device
        depth, normal, self.hit, self.world = scene_buffers(True)
        self.depth = depth_texture(device, depth)
        light = np.where(self.hit[..., None], probe, 0.0) * np.ones((SIZE, SIZE, 4))
        light[..., 3] = np.where(self.hit, IRRADIANCE, 0.0)
        self.buffers = gbuffer_textures(device, normal, self.hit, roughness, specular=light)
        self.shown = colour_texture(device, picture(self.world, self.hit))
        self.scene = colour_texture(device, np.full((SIZE, SIZE, 3), lit))
        self.reflections = WebGPUReflections(device)
        self.remembered = False

    def remember(self):
        """Keep the picture of the wall and floor as the frame before, and keep it after each frame traced."""
        commands = self.device.begin_frame()
        self.reflections.remember(commands, self.shown, PROJECTION)
        self.device.submit(commands)
        self.remembered = True

    def frame(self, number, maximum=0.6, depth=None, remember=False):
        """Trace the frame ``number`` against ``depth`` (the scene's by default), and keep the colour of the frame for the next."""
        commands = self.device.begin_frame()
        found = self.reflections.apply(commands, self.scene, self.depth if depth is None else depth, self.buffers, PROJECTION,
                                       np.identity(4), maximum, number=number)
        if remember:
            self.reflections.remember(commands, self.shown, PROJECTION)
        self.device.submit(commands)
        return found

    def run(self, frames=6, maximum=0.6):
        for number in range(frames):
            corrected, specular = self.frame(number, maximum, remember=self.remembered)
        return read(self.device, corrected).copy(), read(self.device, specular).copy()


#: The luminance of the environment's irradiance the G-buffer holds in the alpha of its specular light, which the leftover specular light
#: carries on for the bounce light's apply (``ssgi_apply.slang``).
IRRADIANCE = 0.375


@pytest.fixture
def scene(device):
    made = []

    def make(**options):
        made.append(Scene(device, **options))
        return made[-1]
    yield make
    for each in made:
        each.reflections.release()


def test_a_mirror_floor_shows_the_stripe_the_reflected_ray_meets(scene):
    held = scene()
    held.remember()
    corrected, _specular = held.run()
    _on_floor, on_screen, colour = expected(held.world, held.hit)
    rows, cols = np.where(on_screen)
    assert len(rows) > 400
    found = corrected[rows, cols, :3]
    wanted = colour[rows, cols]
    match = np.abs(found - wanted).max(axis=1) < 0.35
    assert match.mean() > 0.6


def test_where_the_ray_leaves_the_screen_there_is_no_reflection_and_the_probe_light_stays(scene):
    held = scene()
    held.remember()
    corrected, specular = held.run()
    on_floor, on_screen, _colour = expected(held.world, held.hit)
    missed = on_floor & ~on_screen
    assert (corrected[missed][:, :3].max(axis=1) < 0.05).mean() > 0.6
    assert np.all(specular[..., 3][held.hit] == IRRADIANCE)


def test_a_first_frame_has_no_history_and_traces_nothing(scene):
    held = scene()
    corrected, _specular = held.run(frames=1)
    assert corrected[held.hit][:, :3].max() == 0.0


def test_a_surface_rougher_than_the_limit_is_left_as_it_was(scene):
    held = scene(roughness=0.9)
    held.remember()
    corrected, _specular = held.run()
    assert corrected[held.hit][:, :3].max() == 0.0


def test_the_probe_light_a_reflection_covers_is_taken_out_and_the_rest_left(scene):
    held = scene(probe=1.0, lit=1.0)
    held.remember()
    _corrected, specular = held.run()
    _on_floor, on_screen, _colour = expected(held.world, held.hit)
    # where a ray hit, the probe's specular is replaced (0); where nothing was covered it is still 1
    assert specular[..., 0][on_screen].mean() < 0.2
    assert specular[..., 0][held.hit & ~on_screen].mean() > 0.5


def test_a_hit_where_the_frame_before_had_a_different_surface_is_not_a_reflection(scene, device):
    held = scene()
    # the frame before had something much nearer than the wall everywhere
    held.frame(0, depth=depth_texture(device, np.full((SIZE, SIZE), 0.2)), remember=True)
    corrected, _specular = held.frame(1, remember=True)
    assert read(device, corrected)[held.hit][:, :3].max() < 0.05
    # each frame's own pyramid becomes the next one's history: the wall's, so hits are accepted again
    for number in range(2, 7):
        corrected, _specular = held.frame(number, remember=True)
    assert read(device, corrected)[held.hit][:, :3].max() > 0.5


def test_the_colour_of_a_frame_is_the_colour_the_next_frame_traces_in(scene):
    held = scene()
    held.remember()
    first, _specular = held.run(frames=1)
    assert first[held.hit][:, :3].max() > 0.5


@pytest.mark.parametrize('size', [(96, 96), (37, 21), (64, 17)])
def test_the_pyramid_holds_the_nearest_depth_of_each_block_with_its_rows_from_the_bottom(device, size):
    width, height = size
    depth = np.random.default_rng(5).random((height, width))
    commands = device.begin_frame()
    pyramid = WebGPUHiZ(device)
    texture = pyramid.build(commands, depth_texture(device, depth))
    device.submit(commands)
    assert pyramid.levels == level_count(width, height) == texture.mip_levels
    assert (texture.width, texture.height) == (max(1, width // 2), max(1, height // 2))
    level = depth.astype('f4').astype('d')
    for number in range(texture.mip_levels):
        # level 0 is the 2 by 2 minimum of the depth, whose rows (bottom first) are the pyramid's
        level = halved(level)
        held = device.read_texture(texture, level=number)[..., 0].astype('d')
        assert held.shape == level.shape, number
        assert np.array_equal(held, level), number


def halved(level):
    """The least value of each 2 by 2 block of ``level``, the last texel of an odd side taking the extra row or column."""
    parent_h, parent_w = level.shape
    out_h, out_w = max(1, parent_h // 2), max(1, parent_w // 2)
    reduced = np.full((out_h, out_w), 1.0)
    for y in range(out_h):
        for x in range(out_w):
            last_y = 2 * y + 1 + (1 if parent_h % 2 == 1 and y == out_h - 1 else 0)
            last_x = 2 * x + 1 + (1 if parent_w % 2 == 1 and x == out_w - 1 else 0)
            reduced[y, x] = level[2 * y:min(last_y, parent_h - 1) + 1, 2 * x:min(last_x, parent_w - 1) + 1].min()
    return reduced
