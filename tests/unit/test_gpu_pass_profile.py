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
    report = tool.Profile().report()
    assert report['gpu_ms'] == 0.0
    assert report['frames'] == 0


def recorded(tool, *frames):
    """A profile that was handed ``(milliseconds, drew the named passes)`` frames and the time each pass took in them."""
    profile = tool.Profile()
    for milliseconds, counted in frames:
        profile.add_frame(milliseconds, counted)
    return profile


def test_where_no_pass_matched_the_names_every_collected_frame_is_a_frame(tool):
    profile = recorded(tool, (8.0, False), (10.0, False), (12.0, False), (30.0, False))
    profile.passes['lit'] = 40.0
    profile.pass_counts['lit'] = 4
    report = profile.report()
    assert report['frames'] == 4
    assert report['gpu_ms'] == 15.0
    assert report['passes']['lit'] == [10.0, 1.0]
    assert report['frames_are'] == 'every frame collected'


def test_where_passes_matched_only_the_frames_that_drew_them_are_counted(tool):
    profile = recorded(tool, (2.0, False), (10.0, True), (14.0, True), (1.0, False))
    report = profile.report()
    assert report['frames'] == 2
    assert report['gpu_ms'] == 12.0
    assert report['frames_are'] == 'frames that drew a pass named by GPU_PROFILE_DETAIL'


def test_the_report_gives_the_median_of_the_frames_beside_the_mean_and_the_slowest_one_in_a_hundred(tool):
    report = recorded(tool, *[(ms, False) for ms in (1.0, 2.0, 3.0, 4.0, 100.0)]).report()
    assert report['gpu_ms'] == 22.0
    assert report['gpu_median_ms'] == 3.0
    assert report['gpu_p99_ms'] == pytest.approx(96.16, abs=0.01)


def test_the_printed_summary_says_how_many_frames_it_divided_by_and_gives_the_median(tool):
    profile = recorded(tool, (10.0, False), (20.0, False), (60.0, False))
    report = profile.report()
    report.update(mean_ms=16.0, median_ms=15.0, p99_ms=40.0)
    first = tool.summary(report)[0]
    assert 'frame 16.00 ms (median 15.00, p99 40.00)' in first
    assert 'GPU 30.00 ms (median 20.00, p99 59.20)' in first
    assert 'frames: 3 (every frame collected)' in first


def test_a_pass_is_named_by_its_first_target_its_attachments_and_whether_it_clears(tool):
    class Target:
        width, height = 64, 32

        class format:  # noqa: N801 stands in for the enum
            value = 'rgba16float'

    text = tool.target_of((Target,), {'extra_colors': (1, 2), 'clear': None})
    assert text == ' 64x32 rgba16float +2 load'


def test_a_compute_pass_is_named_by_the_first_texture_it_writes_and_how_many_more(tool):
    class Target:
        width, height = 64, 32

        class format:  # noqa: N801 stands in for the enum
            value = 'rgba16float'

    assert tool.written_of((Target, Target)) == ' 64x32 rgba16float +1 compute'
    assert tool.written_of(()) == ' compute'


def collected(tool, monkeypatch, stamps_ns, *, counted=(), bits=64):
    """A profile that read one frame pool whose timestamps were ``stamps_ns``, in the nanoseconds of a 1 ns tick."""
    profile = tool.Profile()
    pools = object.__new__(tool.Pools)
    pools.reset()
    pools.labels = [None] * len(stamps_ns)
    pools.counted = list(counted)
    pools.measuring = True

    def results(device, pool, first, count, size, data, stride, flags):
        if pool == 'stamps':
            data[:] = stamps_ns
    pools.stamps = 'stamps'
    pools.statistics = 'statistics'
    monkeypatch.setattr(tool.vk, 'vkGetQueryPoolResults', results)
    device = type('Device', (), {'handle': 0, 'timestamp_period': 1.0, 'timestamp_bits': bits})()
    profile.collect(device, pools)
    return profile


def test_a_frame_pool_collected_where_no_pass_matched_is_a_frame_of_its_timestamps(tool, monkeypatch):
    profile = collected(tool, monkeypatch, [1_000_000, 5_000_000, 9_000_000])
    report = profile.report()
    assert report['frames'] == 1
    assert report['gpu_ms'] == 8.0


def test_a_frame_pool_that_drew_a_named_pass_is_a_frame_that_draws_the_view(tool, monkeypatch):
    profile = collected(tool, monkeypatch, [0, 6_000_000], counted=['encode_prepass'])
    assert profile.report()['frames_are'] == 'frames that drew a pass named by GPU_PROFILE_DETAIL'
    assert profile.report()['gpu_ms'] == 6.0


def test_a_device_with_36_valid_bits_is_read_through_the_undefined_bits_above_them(tool, monkeypatch):
    junk = 0xBEEF << 40
    profile = collected(tool, monkeypatch, [junk | 1_000_000, (junk >> 4) | 9_000_000], bits=36)
    assert profile.report()['gpu_ms'] == 8.0


class Device:
    """A device by identity: its handle is the number of the query pools it made."""

    def __init__(self, handle, bits=64):
        self.handle, self.timestamp_period, self.timestamp_bits = handle, 1.0, bits


def fake_pools(tool, device):
    pools = object.__new__(tool.Pools)
    pools.reset()
    pools.used = False
    pools.stamps = ('stamps', device.handle)
    pools.statistics = ('statistics', device.handle)
    return pools


def begin(tool, profiles, device):
    """A frame of ``device`` begun: its pools, with the two stamps a frame that did nothing has written."""
    pools = profiles.next_pools(device, lambda each: fake_pools(tool, each))
    pools.labels = [None, None]
    return pools


def reads_of(tool, monkeypatch):
    """The ``(device handle, handle of the device that made the pool)`` of every timestamp read, as the calls are made."""
    reads = []

    def results(handle, pool, first, count, size, data, stride, flags):
        if pool[0] == 'stamps':
            reads.append((handle, pool[1]))
            data[:] = [0, 2_000_000][:count]
    monkeypatch.setattr(tool.vk, 'vkGetQueryPoolResults', results)
    return reads


def test_a_frame_of_one_device_reads_only_the_pools_that_device_made(tool, monkeypatch):
    reads = reads_of(tool, monkeypatch)
    profiles = tool.Profiles()
    profiles.measuring = True
    main, probe = Device(1), Device(2)
    for _ in range(tool.RING):
        begin(tool, profiles, main)
    begin(tool, profiles, probe)
    begin(tool, profiles, main)
    begin(tool, profiles, probe)
    assert reads == [(1, 1)]


def test_each_device_has_its_own_frame_counts_and_the_report_is_of_the_one_that_drew_most(tool, monkeypatch):
    reads_of(tool, monkeypatch)
    profiles = tool.Profiles()
    profiles.measuring = True
    main, probe = Device(1), Device(2)
    for _ in range(tool.RING + 5):
        begin(tool, profiles, main)
    for _ in range(tool.RING + 2):
        begin(tool, profiles, probe)
    assert len(profiles.of(main).collected) == 5
    assert len(profiles.of(probe).collected) == 2
    assert profiles.busiest() is profiles.of(main)
    assert profiles.busiest().report()['frames'] == 5


def test_the_report_of_a_run_that_collected_nothing_says_so(tool):
    report = tool.Profiles().busiest().report()
    assert report['frames'] == 0
    assert report['frames_are'] == 'no frame collected'
    assert 'frames: 0 (no frame collected)' in tool.summary({**report, 'mean_ms': 1.0, 'median_ms': 1.0, 'p99_ms': 1.0})[0]
