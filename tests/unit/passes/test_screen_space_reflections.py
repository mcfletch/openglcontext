"""Screen-space reflections on a G-buffer made from a mirror floor and a striped wall (GL).

The camera, floor and wall are the ones of test_ambient_occlusion. The previous frame's colour is the picture the
camera sees of the wall (red and blue stripes by world x) and the floor (grey), so the reflection of the wall in
the floor is known: the floor ray reflected about the floor meets the wall at a point whose stripe is the colour
the trace should return.
"""
import numpy as np
import pytest

from OpenGLContext.passes.screenspacereflections import ScreenSpaceReflections
from OpenGLContext.render import resources
from OpenGLContext.render.device import FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureUsage, WrapMode
from OpenGLContext.testing.glcontext import gl_available, hidden_window
from tests.helpers.ambient_occlusion import PROJECTION, SIZE, WALL_DISTANCE, read
from tests.helpers.screen_space_reflections import expected, make_texture, picture, upload


@pytest.fixture(scope='module')
def window():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('screen-space reflections', size=(SIZE, SIZE)):
        yield


def run(roughness=0.04, frames=6, remember=True, maximum=0.6):
    depth_tex, buffers, hit, world, normal = upload(roughness)
    shown = make_texture(picture(world, hit))
    scene = make_texture(np.zeros((SIZE, SIZE, 3)))
    reflections = ScreenSpaceReflections()
    identity = np.identity(4)
    try:
        if remember:
            reflections.remember(shown, PROJECTION)
        corrected = specular = None
        for frame in range(frames):
            corrected, specular = reflections.apply(
                scene, depth_tex, buffers, PROJECTION, identity, PROJECTION, maximum, frame=frame)
        return read(corrected, 4, SIZE).copy(), read(specular, 4, SIZE).copy(), hit, world
    finally:
        reflections.release()
        buffers.delete()
        for each in (depth_tex, shown, scene):
            each.delete()


def test_a_mirror_floor_shows_the_stripe_the_reflected_ray_meets(window):
    corrected, _specular, hit, world = run()
    _on_floor, on_screen, colour = expected(world, hit)
    rows, cols = np.where(on_screen)
    assert len(rows) > 400
    found = corrected[rows, cols, :3]
    wanted = colour[rows, cols]
    match = np.abs(found - wanted).max(axis=1) < 0.35
    assert match.mean() > 0.7


def test_where_the_ray_leaves_the_screen_there_is_no_reflection_and_the_probe_light_stays(window):
    corrected, specular, hit, world = run()
    on_floor, on_screen, _colour = expected(world, hit)
    missed = on_floor & ~on_screen
    # no ray found anything near them: the pixel is left black (the scene and the probe light are zero here)
    assert (corrected[missed][:, :3].max(axis=1) < 0.05).mean() > 0.6
    assert np.all(specular[..., 3][hit] == 1.0)


def test_a_first_frame_has_no_history_and_traces_nothing(window):
    corrected, _specular, hit, _world = run(frames=1, remember=False)
    assert corrected[hit][:, :3].max() == 0.0


def test_a_surface_rougher_than_the_limit_is_left_as_it_was(window):
    corrected, specular, hit, _world = run(roughness=0.9)
    assert corrected[hit][:, :3].max() == 0.0


def test_the_probe_light_a_reflection_covers_is_taken_out_and_the_rest_left(window):
    depth_tex, buffers, hit, world, _normal = upload(0.04)
    shown = make_texture(picture(world, hit))
    scene = make_texture(np.ones((SIZE, SIZE, 3)))
    buffers.ambient_specular.write(np.where(hit[..., None], 1.0, 0.0).repeat(4, axis=-1).astype('f2'))
    reflections = ScreenSpaceReflections()
    try:
        reflections.remember(shown, PROJECTION)
        for frame in range(6):
            corrected, specular = reflections.apply(scene, depth_tex, buffers, PROJECTION, np.identity(4), PROJECTION, 0.6, frame=frame)
        covered = read(specular, 4, SIZE)[..., 0]
        _on_floor, on_screen, _colour = expected(world, hit)
        # where a ray hit, the probe's specular is replaced (0); where nothing was covered it is still 1
        assert covered[on_screen].mean() < 0.2
        assert covered[hit & ~on_screen].mean() > 0.5
    finally:
        reflections.release()
        buffers.delete()
        for each in (depth_tex, shown, scene):
            each.delete()


def test_a_hit_where_the_frame_before_had_a_different_surface_is_not_a_reflection(window):
    depth_tex, buffers, hit, world, _normal = upload(0.04)
    shown = make_texture(picture(world, hit))
    scene = make_texture(np.zeros((SIZE, SIZE, 3)))
    near = resources.create_texture(TextureDescription(
        SIZE, SIZE, TextureFormat.DEPTH32_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    near.set_sampling(SamplerDescription(FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
                                         WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    near.write(np.full((SIZE, SIZE, 1), 0.2, 'f4'))
    reflections = ScreenSpaceReflections()
    identity = np.identity(4)
    try:
        # the frame before had something much nearer than the wall everywhere
        reflections.apply(scene, near, buffers, PROJECTION, identity, PROJECTION, 0.6, frame=0)
        reflections.remember(shown, PROJECTION)
        for frame in range(1, 7):
            corrected, _specular = reflections.apply(scene, depth_tex, buffers, PROJECTION, identity, PROJECTION,
                                                     0.6, frame=frame)
            reflections.remember(shown, PROJECTION)
            # each frame's own pyramid becomes the next one's history: the wall's, so hits are accepted again
            if frame == 1:
                assert read(corrected, 4, SIZE)[hit][:, :3].max() < 0.05
    finally:
        reflections.release()
        buffers.delete()
        for each in (depth_tex, shown, scene, near):
            each.delete()


def test_a_still_view_of_a_rough_floor_settles(window):
    """One ray a pixel is a sample of the lobe: a camera that stays averages them, so the picture stops crawling."""
    depth_tex, buffers, hit, world, _normal = upload(0.3)
    shown = make_texture(picture(world, hit))
    scene = make_texture(np.zeros((SIZE, SIZE, 3)))
    reflections = ScreenSpaceReflections()
    identity = np.identity(4)
    try:
        reflections.remember(shown, PROJECTION)
        frames = []
        for frame in range(40):
            corrected, _specular = reflections.apply(scene, depth_tex, buffers, PROJECTION, identity, PROJECTION, 0.6, frame=frame)
            frames.append(read(corrected, 4, SIZE)[..., :3].copy())
        change = np.abs(np.diff(np.stack(frames[-8:]), axis=0)).max(axis=-1)
        assert change[:, hit].mean() < 0.006
    finally:
        reflections.release()
        buffers.delete()
        for each in (depth_tex, shown, scene):
            each.delete()


def lamp_in_a_rough_floor(step, lit_frames, dark_frames=0):
    """The red of ``lit_frames`` frames of a rough floor with a lamp on the wall and ``dark_frames`` more with it out, and the floor's pixels
    that show it. The camera moves by ``step`` a frame."""
    depth_tex, buffers, hit, world, _normal = upload(0.45)
    on_wall = hit & (np.abs(world[..., 2] + WALL_DISTANCE) < 1e-6)
    lamp = np.zeros((SIZE, SIZE, 3), 'f4')
    lamp[on_wall & (np.abs(world[..., 0]) < 0.25) & (np.abs(world[..., 1] - 0.8) < 0.25)] = 20.0
    shown, dark, scene = make_texture(lamp), make_texture(np.zeros_like(lamp)), make_texture(np.zeros_like(lamp))
    reflections = ScreenSpaceReflections()
    try:
        reflections.remember(shown, PROJECTION)
        frames = []
        for frame in range(lit_frames + dark_frames):
            if frame == lit_frames:
                reflections.remember(dark, PROJECTION)
            camera = PROJECTION.copy()
            camera[3, 0] += step * frame
            corrected, _specular = reflections.apply(scene, depth_tex, buffers, PROJECTION, np.identity(4), camera, 0.6, frame=frame)
            frames.append(read(corrected, 4, SIZE)[..., 0].copy())
        picture = np.stack(frames)
        mean = picture[lit_frames // 2:lit_frames].mean(axis=0)
        floor = hit & ~on_wall
        return picture, floor & (mean > 0.05 * mean[floor].max())
    finally:
        reflections.release()
        buffers.delete()
        for each in (depth_tex, shown, dark, scene):
            each.delete()


@pytest.mark.parametrize('step', [0.0, 1e-4], ids=['still', 'moving'])
def test_a_lamps_reflection_in_a_rough_floor_does_not_shimmer(window, step):
    """Few of a lobe's rays find a lamp, so the rays about a pixel often all miss it: the history averages them."""
    picture, lit = lamp_in_a_rough_floor(step, 64)
    assert lit.sum() > 200
    settled = picture[32:, lit]
    assert settled.std(axis=0).mean() / settled.mean() < 0.25


def test_a_lamps_reflection_in_a_rough_floor_is_as_bright_in_a_moving_view_as_in_a_still_one(window):
    still, lit = lamp_in_a_rough_floor(0.0, 64)
    moving, _lit = lamp_in_a_rough_floor(1e-4, 64)
    assert moving[32:, lit].mean() == pytest.approx(still[32:, lit].mean(), rel=0.1)


@pytest.mark.parametrize('step', [0.0, 1e-4], ids=['still', 'moving'])
def test_a_lamp_that_goes_out_leaves_a_rough_floor(window, step):
    picture, lit = lamp_in_a_rough_floor(step, 64, 48)
    settled = picture[32:64, lit].mean()
    assert picture[-1, lit].mean() / settled < 0.06
