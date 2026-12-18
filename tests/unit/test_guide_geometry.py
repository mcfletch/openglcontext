"""The examples of the rendering guide's geometry chapter (``docs/guide/examples/geometry_*.py``) show what the page says they do."""
from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from tests.unit.guide_examples import load


# -- octahedral normals ----------------------------------------------------------------------------------------------------------


def test_the_page_encoding_is_the_engines_reference_in_both_directions() -> None:
    from OpenGLContext.passes import normalcoding

    octahedral = load('geometry_octahedral')
    normals = octahedral.random_normals(5000, seed=3)
    assert np.allclose(octahedral.encode(normals), normalcoding.encode(normals), atol=1e-12)
    codes = normalcoding.encode(normals)
    assert np.allclose(octahedral.decode(codes), normalcoding.decode(codes), atol=1e-12)


def test_every_direction_round_trips_including_the_axes_and_the_lower_hemisphere() -> None:
    octahedral = load('geometry_octahedral')
    axes = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1], [1, 1, -1], [-1, -1, -1]], dtype=np.float64)
    axes /= np.linalg.norm(axes, axis=1, keepdims=True)
    for normals in (axes, octahedral.random_normals(20000, seed=1)):
        error = octahedral.angle_degrees(normals, octahedral.decode(octahedral.encode(normals)))
        assert error.max() < 1e-6
    codes = octahedral.encode(octahedral.random_normals(1000, seed=2))
    assert codes.min() >= -1.0 and codes.max() <= 1.0


def test_the_fold_is_its_own_inverse() -> None:
    octahedral = load('geometry_octahedral')
    codes = np.random.default_rng(0).uniform(-1.0, 1.0, size=(500, 2))
    assert np.allclose(octahedral.fold(octahedral.fold(codes)), codes)


def test_the_error_of_each_format_is_the_one_the_page_quotes() -> None:
    octahedral = load('geometry_octahedral')
    table = octahedral.error_table(100_000, seed=0)
    assert table['octahedral float64'][1] < 1e-6
    half_mean, half_max = table['octahedral RG16F']
    snorm_mean, snorm_max = table['octahedral RG16_SNORM']
    rgb_mean, rgb_max = table['xyz RGB8']
    assert half_mean == pytest.approx(0.015, abs=0.002) and half_max < 0.06
    assert snorm_mean == pytest.approx(0.0013, abs=0.0003) and snorm_max < 0.004
    assert rgb_mean == pytest.approx(0.17, abs=0.01) and rgb_max < 0.4
    assert snorm_mean < half_mean < rgb_mean
    assert octahedral.BYTES['octahedral RG16F'] == 4 and octahedral.BYTES['xyz RGB8'] == 3


def test_the_script_prints_one_line_for_each_format(capsys: Any) -> None:
    octahedral = load('geometry_octahedral')
    octahedral.main(['--count', '2000'])
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1 + len(octahedral.FORMATS)


# -- depth ------------------------------------------------------------------------------------------------------------------------


def test_depth_is_zero_at_the_near_plane_and_one_at_the_far_plane_and_inverts() -> None:
    depth = load('geometry_depth')
    assert depth.depth_of_distance(depth.NEAR) == pytest.approx(0.0, abs=1e-12)
    assert depth.depth_of_distance(depth.FAR) == pytest.approx(1.0, abs=1e-12)
    distances = np.array([0.5, 2.0, 30.0, 400.0, 9000.0])
    assert np.allclose(depth.distance_of_depth(depth.depth_of_distance(distances)), distances, rtol=1e-9)


def test_the_formula_is_the_depth_the_engines_projection_gives() -> None:
    from vrml.vrml97 import transformmatrix

    from OpenGLContext.passes import webgpuscene

    depth = load('geometry_depth')
    projection = webgpuscene.webgpu_clip(transformmatrix.perspectiveMatrix(np.radians(45.0), 1.5, depth.NEAR, depth.FAR))
    for distance in (0.5, 3.0, 40.0, 700.0):
        clip = np.array([0.0, 0.0, -distance, 1.0]) @ projection
        assert clip[2] / clip[3] == pytest.approx(float(depth.depth_of_distance(distance)), abs=2e-6)


def test_float_depth_steps_are_as_coarse_as_a_24_bit_integer_past_half_the_range_and_the_reversed_range_is_finer() -> None:
    depth = load('geometry_depth')
    rows = {distance: (flat, fixed, backward) for distance, flat, fixed, backward in depth.table()}
    for distance in (1.0, 10.0, 100.0, 1000.0, 10000.0):
        flat, fixed, backward = rows[distance]
        assert flat == pytest.approx(fixed, rel=0.01)
        assert backward < flat / 1.9
    assert rows[100.0][0] == pytest.approx(0.002, rel=0.02)
    assert rows[1000.0][0] == pytest.approx(0.2, rel=0.02)
    assert rows[10000.0][0] == pytest.approx(19.9, rel=0.02)
    assert rows[1000.0][2] < rows[1000.0][0] / 1000.0
    steps = [rows[distance][0] for distance in sorted(rows)]
    assert steps == sorted(steps)


def test_the_depth_script_prints_a_row_for_each_distance(capsys: Any) -> None:
    depth = load('geometry_depth')
    depth.main([])
    assert len(capsys.readouterr().out.strip().splitlines()) == 2 + 5


# -- overdraw ---------------------------------------------------------------------------------------------------------------------


def test_a_prepass_shades_each_covered_pixel_once_whatever_the_order() -> None:
    overdraw = load('geometry_overdraw')
    for seed in range(5):
        rects = overdraw.toy_scene(30, 96, seed)
        found = overdraw.counts(rects, 96)
        assert found['prepass'] == found['covered']
        assert found['no prepass, front to back'] == found['covered']
        assert found['no prepass, back to front'] == found['late depth test']
        assert found['covered'] <= found['no prepass, as given'] <= found['late depth test']


def test_the_counts_for_the_page_scene_are_the_ones_the_page_quotes() -> None:
    overdraw = load('geometry_overdraw')
    found = overdraw.counts(overdraw.toy_scene(40, 128, 0), 128)
    assert found == {'covered': 12816, 'prepass': 12816, 'no prepass, front to back': 12816, 'no prepass, as given': 29576,
                     'no prepass, back to front': 88472, 'late depth test': 88472}
    assert found['no prepass, as given'] / found['covered'] == pytest.approx(2.31, abs=0.005)
    assert found['late depth test'] / found['covered'] == pytest.approx(6.90, abs=0.005)


def test_two_rectangles_that_overlap_shade_the_far_one_only_where_it_is_drawn_first() -> None:
    overdraw = load('geometry_overdraw')
    near = overdraw.Rect(0, 0, 4, 4, 0.1)
    far = overdraw.Rect(2, 2, 6, 6, 0.9)
    assert overdraw.shaded_without_prepass([near, far], 8) == 16 + 12
    assert overdraw.shaded_without_prepass([far, near], 8) == 16 + 16
    assert overdraw.shaded_with_prepass([far, near], 8) == 28
    assert overdraw.covered_pixels([far, near], 8) == 28


def test_the_overdraw_script_prints_each_case(capsys: Any) -> None:
    overdraw = load('geometry_overdraw')
    overdraw.main(['--count', '10', '--size', '64'])
    out = capsys.readouterr().out
    assert 'late depth test' in out and 'triangles: 20 in the prepass' in out


# -- the engine script ------------------------------------------------------------------------------------------------------------

SIZE = (64, 64)


def _drawn(**options: Any) -> Any:
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    gbuffer = load('geometry_gbuffer')
    missing = ''
    try:
        return gbuffer.draw(SIZE, software=True, **options)
    except gbuffer.NoRayQueries as failure:
        missing = str(failure)
    pytest.skip(missing)


@pytest.fixture(scope='module')
def traced() -> Any:
    return _drawn(rays=True)


@pytest.fixture(scope='module')
def screen_space() -> Any:
    return _drawn(rays=False)


@pytest.fixture(scope='module')
def no_prepass() -> Any:
    return _drawn(rays=False, prepass=False)


@pytest.mark.parametrize('fixture', ['traced', 'screen_space'])
def test_a_frame_with_a_prepass_draws_depth_alone_first_and_then_the_colour_and_the_six_attachments(request: Any, fixture: Any) -> None:
    from OpenGLContext.passes import webgpugbuffer

    passes = request.getfixturevalue(fixture).passes
    # The scene's depth; a frame whose shadows are not traced draws its shadow maps into another format.
    depth_only = [number for number, (_name, _size, format, _extra, _depth) in enumerate(passes) if format == 'depth24plus']
    lit = [number for number, each in enumerate(passes) if each[3] == len(webgpugbuffer.FORMATS)]
    assert len(depth_only) == 1 and len(lit) == 1
    assert depth_only[0] < lit[0]
    assert not [each for each in passes if each[3] == len(webgpugbuffer.FORMATS) - 1]


def test_a_frame_with_the_prepass_off_draws_the_g_buffer_in_a_pass_after_the_colour_pass(no_prepass: Any) -> None:
    from OpenGLContext.passes import webgpugbuffer

    passes = no_prepass.passes
    assert not [each for each in passes if each[2] == 'depth24plus']
    assert not [each for each in passes if each[3] == len(webgpugbuffer.FORMATS)]
    colour = [number for number, each in enumerate(passes) if each[2] == 'rgba16float' and each[3] == 0 and each[4]]
    separate = [number for number, each in enumerate(passes) if each[3] == len(webgpugbuffer.FORMATS) - 1]
    assert colour and len(separate) == 1
    assert colour[0] < separate[0]


@pytest.mark.parametrize('fixture', ['traced', 'screen_space'])
def test_the_g_buffer_normals_are_unit_length_and_follow_the_sphere(request: Any, fixture: Any) -> None:
    found = request.getfixturevalue(fixture)
    height, width = found.depth.shape
    lit = found.surface_class > 0
    assert lit.any()
    assert np.allclose(np.linalg.norm(found.normals[lit], axis=1), 1.0, atol=1e-3)
    centre = found.normals[height // 2, width // 2]
    assert centre[2] > 0.97
    left = found.normals[height // 2, width // 2 - max(2, width // 6)]
    assert left[0] < -0.5 and left[2] > 0.3
    wall = found.normals[2, 2]
    assert wall[2] > 0.99


@pytest.mark.parametrize('fixture', ['traced', 'screen_space'])
def test_the_depth_is_nearer_on_the_sphere_than_on_the_wall(request: Any, fixture: Any) -> None:
    found = request.getfixturevalue(fixture)
    height, width = found.depth.shape
    assert 0.0 < found.depth[height // 2, width // 2] < found.depth[2, 2] < 1.0


@pytest.mark.parametrize('fixture', ['traced', 'screen_space'])
def test_only_the_box_that_moved_is_in_the_motion_texture_and_its_shift_is_now_less_before(request: Any, fixture: Any) -> None:
    found = request.getfixturevalue(fixture)
    assert 'motion' in found.targets and 'scene-depth' in found.targets and 'gbuffer.normal' in found.targets
    assert found.motion is not None
    height, width = found.depth.shape
    rows, columns = np.nonzero(found.motion[..., 3] > 0.5)
    assert 0 < len(rows) < height * width // 4
    assert rows.min() >= height // 2 and columns.min() >= width // 2
    assert found.motion[rows, columns, 0].mean() < 0.0
    assert abs(found.motion[rows, columns, 1].mean()) < abs(found.motion[rows, columns, 0].mean())
    unmoved = found.motion[..., 3] <= 0.5
    assert np.all(found.motion[unmoved] == 0.0)


def test_the_script_main_prints_the_passes(traced: Any, capsys: Any, monkeypatch: Any) -> None:
    gbuffer = load('geometry_gbuffer')
    monkeypatch.setattr(gbuffer, 'draw', lambda *args, **named: traced)
    gbuffer.main([])
    out = capsys.readouterr().out
    assert 'extra colours 6' in out and 'pixels the motion pass wrote' in out


def test_the_script_options_name_what_the_frame_is_drawn_without(traced: Any, monkeypatch: Any) -> None:
    gbuffer = load('geometry_gbuffer')
    asked: list[tuple[bool, bool]] = []

    def draw(*args: Any, **named: Any) -> Any:
        asked.append((named['rays'], named['prepass']))
        return traced

    monkeypatch.setattr(gbuffer, 'draw', draw)
    for argv in ([], ['--no-rays'], ['--no-rays', '--no-prepass']):
        gbuffer.main(argv)
    assert asked == [(True, True), (False, True), (False, False)]


def test_boxes_that_draw_alike_are_one_draw_with_instancing_and_one_each_without() -> None:
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    gbuffer = load('geometry_gbuffer')
    on = gbuffer.draw_counts(64, True, SIZE)
    off = gbuffer.draw_counts(64, False, SIZE)
    assert on == {'shapes': 64, 'draws': 1, 'instance groups': 1, 'instances': 64}
    assert off == {'shapes': 64, 'draws': 64, 'instance groups': 0, 'instances': 0}


def test_a_box_that_stands_still_leaves_no_motion_pass() -> None:
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    gbuffer = load('geometry_gbuffer')
    still = gbuffer.draw(SIZE, software=True, rays=False, step=0.0)
    assert still.motion is None and 'motion' not in still.targets
    assert not [each for each in still.passes if each[0] == 'webgpupass.encode_motion']


def test_the_motion_pass_and_its_texture_exist_only_where_something_moved(screen_space: Any) -> None:
    pytest.importorskip('opengl_render_core', reason='the page lists the frame as the native recorder makes it (native/render_core)')
    assert [each for each in screen_space.passes if each[0] == 'webgpupass.encode_motion']
