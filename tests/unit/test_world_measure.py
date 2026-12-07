"""FrameRecord, spikes and summarise: the figures a walk through a streamed world reports."""
import pytest

from OpenGLContext.world.measure import FrameRecord, percentile, spikes, summarise


def frame(index, record=5.0, gpu=6.0, arrived=0, dropped=0, **named):
    fields = dict(index=index, update_ms=0.2, record_ms=record, gpu_ms=gpu, tiles=9, arrived=arrived, dropped=dropped, preparing=0, pending=0,
                  draws=40, triangles=100_000, traced=50_000, placed=30, memory=500_000_000)
    fields.update(named)
    return FrameRecord(**fields)


class TestAFrame:

    def test_the_pipelined_time_is_the_longer_of_recording_and_the_card(self):
        assert frame(0, record=5.0, gpu=9.0).pipelined_ms == 9.0
        assert frame(0, record=12.0, gpu=9.0).pipelined_ms == 12.0

    def test_the_serial_time_is_their_sum(self):
        assert frame(0, record=5.0, gpu=9.0).serial_ms == 14.0

    def test_a_record_is_a_plain_dictionary(self):
        assert frame(3).as_dict()['index'] == 3 and frame(3).as_dict()['triangles'] == 100_000


class TestPercentile:

    def test_the_percentile_of_values(self):
        assert percentile(list(range(101)), 99) == pytest.approx(99.0)
        assert percentile([4.0], 50) == 4.0

    def test_no_values_have_percentile_zero(self):
        assert percentile([], 99) == 0.0


class TestSpikes:

    def test_a_steady_walk_has_none(self):
        assert spikes([frame(i, 5.0 + 0.1 * (i % 3), 6.0) for i in range(50)]) == []

    def test_a_frame_far_over_the_median_is_one_and_carries_what_it_did(self):
        frames = [frame(i) for i in range(50)]
        frames[20] = frame(20, record=60.0, arrived=2)
        found = spikes(frames)
        assert [spike.index for spike in found] == [20]
        assert found[0].arrived == 2 and found[0].milliseconds == 60.0 and found[0].factor == pytest.approx(10.0)

    def test_a_small_wobble_over_a_small_median_is_not_one(self):
        frames = [frame(i, 1.0, 1.0) for i in range(50)]
        frames[10] = frame(10, 2.5, 1.0)
        assert spikes(frames) == []

    def test_no_frames_have_no_spikes(self):
        assert spikes([]) == []


class TestSummarise:

    def test_the_figures_of_a_walk(self):
        frames = [frame(i, record=4.0 + (i % 5), gpu=8.0) for i in range(100)]
        frames[50] = frame(50, record=70.0, arrived=3, update_ms=40.0)
        frames[51] = frame(51, record=5.0, dropped=3)
        figures = summarise(frames)
        assert figures['frames'] == 100
        assert figures['median_ms'] == 8.0
        assert figures['worst_ms'] == 70.0 and figures['p99_ms'] > 8.0
        assert figures['update_worst_ms'] == 40.0
        assert figures['tiles_arrived'] == 3 and figures['tiles_dropped'] == 3
        assert figures['spikes'] == 1 and figures['spikes_at_arrival'] == 1
        assert figures['memory_mb'] == 500.0
        assert figures['triangles_median'] == 100_000 and figures['traced_median'] == 50_000
        assert figures['worst_spikes'][0]['index'] == 50

    def test_a_spike_with_no_tile_changing_is_counted_apart(self):
        frames = [frame(i) for i in range(50)]
        frames[10] = frame(10, record=80.0)
        figures = summarise(frames)
        assert figures['spikes'] == 1 and figures['spikes_at_arrival'] == 0

    def test_a_walk_has_at_least_a_frame(self):
        with pytest.raises(ValueError, match='at least one frame'):
            summarise([])
