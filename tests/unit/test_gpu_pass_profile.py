"""``scripts/gpu_pass_profile.py``: what its report makes of the times it was given."""
import importlib.util
import pathlib

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / 'scripts' / 'gpu_pass_profile.py'


@pytest.fixture(scope='module')
def tool():
    spec = importlib.util.spec_from_file_location('gpu_pass_profile', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_report_is_the_time_of_a_frame_that_draws_the_view_largest_pass_first(tool):
    profile = tool.Profile()
    profile.frames = [10.0, 14.0]
    profile.passes.update({'prepass': 2.0, 'lit': 12.0})
    profile.pass_counts.update({'prepass': 2, 'lit': 2})
    profile.calls['draw'] = 6.0
    profile.call_counts['draw'] = 8
    profile.counts['lit'] = np.array([200.0, 100.0, 20.0, 400.0])
    profile.counted_frames['lit'] = 2
    report = profile.report()
    assert report['gpu_ms'] == 12.0
    assert list(report['passes']) == ['lit', 'prepass']
    assert report['passes']['lit'] == [6.0, 1.0]
    assert report['calls']['draw'] == [3.0, 4.0]
    assert report['counts']['lit'] == [100, 50, 10, 200]


def test_a_report_of_no_frames_divides_by_one(tool):
    assert tool.Profile().report()['gpu_ms'] == 0.0


def test_a_pass_is_named_by_its_first_target_its_attachments_and_whether_it_clears(tool):
    class Target:
        width, height = 64, 32

        class format:  # noqa: N801 stands in for the enum
            value = 'rgba16float'

    text = tool.target_of((Target,), {'extra_colors': (1, 2), 'clear': None})
    assert text == ' 64x32 rgba16float +2 load'
