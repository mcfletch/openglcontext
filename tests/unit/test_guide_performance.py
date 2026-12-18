"""The examples of the rendering guide's performance and debugging chapter (``docs/guide/examples/performance_*.py``) show what the page says they do."""
from __future__ import annotations

import json
import pathlib
from typing import Any

import numpy as np
import pytest

from tests.unit.guide_examples import load

SIZE = 64


def need_ray_queries() -> None:
    """Skip where the machine has no Vulkan device, or one with no ray queries, which the examples' options need."""
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


@pytest.fixture(scope='module')
def passes() -> list[Any]:
    """The pass log of the last frame of the small scene, drawn once for the module."""
    pytest.importorskip('opengl_render_core', reason='the page lists the frame as the native recorder makes it (native/render_core)')
    need_ray_queries()
    records = load('performance_passes').frame_passes(SIZE, software=True)
    if records is None:
        pytest.skip('the device offers no ray queries')
    return list(records)


def test_the_frame_lists_the_prepass_first_then_the_shadow_mask_then_the_resolve_then_the_bloom(passes: list[Any]) -> None:
    names = [each.name for each in passes]
    assert names[0] == 'webgpupass.encode_prepass'
    assert names.index('rt_shadow_mask:mask_compute') < names.index('webgpupass.encode_lit_gbuffer')
    assert names.index('webgpupass.encode_lit_gbuffer') < names.index('taa_compute:resolve_compute') < names.index('bloom:composite_fragment')
    assert names[-1] == 'bloom:composite_fragment'


def test_the_passes_are_sized_from_the_render_size_and_the_resolve_from_the_output_size(passes: list[Any]) -> None:
    by_name = {each.name: each for each in passes}
    assert by_name['rt_shadow_mask:mask_compute'].size == (SIZE // 2, SIZE // 2)
    assert by_name['taa_compute:resolve_compute'].size == (SIZE, SIZE)
    assert by_name['rtao:trace_compute'].size == (SIZE // 4, SIZE // 4)
    assert by_name['webgpupass.encode_prepass'].depth and by_name['webgpupass.encode_prepass'].format == 'depth24plus'


def test_the_lit_passes_name_no_program_and_the_bloom_of_a_small_target_blurs_ten_times(passes: list[Any]) -> None:
    lit = [each for each in passes if each.recorder == 'webgpupass.encode_lit_gbuffer']
    assert len(lit) == 1 and lit[0].program == '' and lit[0].extra_colors == 6
    assert [each.name for each in passes].count('bloom:blur_fragment') == 10
    assert [each.name for each in passes if each.kind == 'compute'] == ['rt_shadow_mask:mask_compute', 'rtao:trace_compute', 'taa_compute:resolve_compute']


def test_the_table_has_one_line_for_each_pass(passes: list[Any]) -> None:
    lines = load('performance_passes').table(passes)
    assert len(lines) == len(passes)
    assert 'rt_shadow_mask:mask_compute' in lines[1] and '32x32 rgba8unorm' in lines[1]


@pytest.fixture(scope='module')
def written(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    need_ray_queries()
    found = load('performance_targets').save_targets(tmp_path_factory.mktemp('targets'), SIZE, software=True)
    if found is None:
        pytest.skip('the device offers no ray queries')
    return dict(found)


def test_every_target_the_frame_left_is_a_png_in_the_order_of_the_catalogue(written: dict[str, Any]) -> None:
    from PIL import Image

    from OpenGLContext.passes import webgpudebug

    names = list(written)
    assert names == [name for name in webgpudebug.TARGETS if name in names]
    for name in ('scene', 'scene-depth', 'shadow-mask', 'gbuffer.normal', 'gbuffer.surface', 'occlusion.occlusion', 'temporal.history', 'bloom.glow', 'output'):
        assert name in names
    sizes = {}
    for name, (path, legend) in written.items():
        assert path.name == name + '.png' and legend
        with Image.open(path) as picture:
            sizes[name] = picture.size
    assert sizes['scene'] == sizes['gbuffer.normal'] == (SIZE // 2, SIZE // 2)
    assert sizes['occlusion.occlusion'] == (SIZE // 4, SIZE // 4)
    assert sizes['temporal.history'] == sizes['output'] == (SIZE, SIZE)


def test_a_target_the_frame_did_not_write_has_no_file(written: dict[str, Any]) -> None:
    assert not [name for name in written if name.startswith(('ray-gi.', 'gi.', 'reflections.', 'fog.', 'oit.'))]
    assert not (written['output'][0].parent / 'ray-gi.cache.png').exists()


def test_the_shadow_mask_shows_the_plates_shadow_and_the_normal_faces_the_eye(written: dict[str, Any]) -> None:
    from PIL import Image

    with Image.open(written['shadow-mask'][0]) as picture:
        mask = np.asarray(picture)[..., 0]
    dark = float((mask < 128).mean())
    assert 0.03 < dark < 0.15
    with Image.open(written['gbuffer.normal'][0]) as picture:
        normal = np.asarray(picture)
    assert (normal == [128, 128, 255]).all()


def test_the_scene_target_is_readable_only_with_the_environment_variable() -> None:
    need_ray_queries()
    from OpenGLContext.passes import webgpudebug
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    example = load('performance_passes')
    with scene_context(example.scene(), size=(SIZE, SIZE), api='vulkan', software=True, **example.OPTIONS) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('the device offers no ray queries')
        for _ in range(3):
            drawn_image(context)
        found = webgpudebug.names(context)
    assert 'scene' not in found and 'scene-depth' not in found
    assert 'shadow-mask' in found and 'gbuffer.normal' in found


# A report in the shape scripts/gpu_pass_profile.py writes, with the first numbers of plans/VULKAN-GPU-TIME.md's table.
REPORT: dict[str, Any] = {
    'frames': 120,
    'gpu_ms': 30.0,
    'gpu_p99_ms': 33.0,
    'passes': {
        'webgpupass.encode_lit_gbuffer | (none) 1920x1080 rgba16float +6 load d': [6.4, 1.0],
        'webgpuscreenpass.run | rt_reflect:trace_fragment 960x540 rgba16float +1 clear': [10.8, 1.0],
        'webgpuscreenpass.run | rt_shadow_sampled:sample_fragment 960x540 rgba16float +1 clear': [3.9, 1.0],
        'webgpuscreenpass.run | rt_reflect:resolve_fragment 960x540 rgba16float clear': [2.0, 2.0],
        'webgpupass.encode_prepass | (none) 1920x1080 depth24plus clear': [0.5, 1.0],
    },
    'calls': {},
    'counts': {'encode_lit_gbuffer': [3000000, 3000000, 1000000, 3870000]},
}


@pytest.fixture
def report(tmp_path: pathlib.Path) -> dict[str, Any]:
    """:data:`REPORT` as the example reads it, from a file."""
    path = tmp_path / 'report.json'
    path.write_text(json.dumps(REPORT), encoding='utf-8')
    return dict(json.loads(path.read_text(encoding='utf-8')))


def test_the_passes_are_ranked_slowest_first_with_their_share_of_the_frame(report: dict[str, Any]) -> None:
    rows = load('performance_profile').ranked(report)
    assert [each[1] for each in rows] == [10.8, 6.4, 3.9, 2.0, 0.5]
    assert rows[0][0].startswith('webgpuscreenpass.run | rt_reflect:trace_fragment')
    assert rows[0][2] == pytest.approx(0.36)
    assert rows[1][2] == pytest.approx(6.4 / 30.0)
    assert rows[-1][3] == pytest.approx(23.6 / 30.0)
    assert [each[3] for each in rows] == sorted(each[3] for each in rows)


def test_the_gaps_between_the_passes_are_what_the_listed_passes_leave_of_the_frame(report: dict[str, Any]) -> None:
    assert load('performance_profile').unattributed(report) == pytest.approx(6.4)


def test_the_recorders_add_the_passes_they_open(report: dict[str, Any]) -> None:
    found = load('performance_profile').by_recorder(report)
    assert list(found) == ['webgpuscreenpass.run', 'webgpupass.encode_lit_gbuffer', 'webgpupass.encode_prepass']
    assert found['webgpuscreenpass.run'] == pytest.approx(16.7)


def test_the_shading_rate_is_the_fragment_invocations_over_the_pixels_of_the_target(report: dict[str, Any]) -> None:
    example = load('performance_profile')
    assert example.shading_rate(report, 'encode_lit_gbuffer', 1920, 1080) == pytest.approx(3870000 / (1920 * 1080))
    assert example.shading_rate(report, 'encode_prepass', 1920, 1080) is None


def test_the_command_prints_the_slowest_pass_first(report: dict[str, Any], tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / 'report.json'
    path.write_text(json.dumps(report), encoding='utf-8')
    load('performance_profile').main([str(path), '--top', '2'])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == 'frame 30.00 ms of GPU time over 120 frames'
    assert 'rt_reflect:trace_fragment' in lines[1] and lines[1].startswith('%7.3f ms' % 10.8)
    assert 'encode_lit_gbuffer' in lines[2]


def test_the_page_lists_every_target_of_the_catalogue_once() -> None:
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.passes import webgpudebug

    page = (pathlib.Path(__file__).resolve().parents[2] / 'docs' / 'guide' / 'performance.rst').read_text(encoding='utf-8')
    catalogue = page.split('\nThe catalogue\n', 1)[1].split('\nThe pictures\n', 1)[0]
    rows = [line.strip()[len('* - ``'):-len('``')] for line in catalogue.splitlines() if line.startswith('   * - ``') and line.rstrip().endswith('``')]
    assert rows == list(webgpudebug.TARGETS)
    for name, target in webgpudebug.TARGETS.items():
        assert target.holds in page, name
