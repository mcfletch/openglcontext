"""A joint palette hands a collected figure's joints to the next one that asks, so a streamed crowd does not grow it."""
import gc
import threading

import pytest

from OpenGLContext.scenegraph import skinning
from OpenGLContext.scenegraph.meshpool import RangeAllocator


class _Figure:
    """What a palette is reserved for: anything that can be weakly referenced"""


@pytest.fixture
def palette(gl_context):
    if not skinning.palette_supported():
        pytest.skip('no texture unit to spare for the palette')
    palette = skinning.JointPalette(capacity=64)
    yield palette
    palette.release()


def test_a_collected_figures_joints_are_the_next_figures(palette):
    first, second = _Figure(), _Figure()
    assert palette.reserve(first, 20) == 0
    assert palette.reserve(second, 20) == 20
    del first
    gc.collect()
    assert palette.reserve(_Figure(), 20) == 0
    assert palette.capacity == 64


def test_neighbouring_ranges_are_one_range_once_both_are_collected(palette):
    figures = [_Figure() for _ in range(3)]
    for figure in figures:
        palette.reserve(figure, 20)
    del figures, figure
    gc.collect()
    held = _Figure()
    assert palette.reserve(held, 60) == 0
    assert palette.capacity == 64


def test_a_crowd_streamed_in_and_out_keeps_the_palette_the_size_of_the_figures_in_view(palette):
    in_view = []
    for _ in range(400):
        in_view.append(_Figure())
        palette.reserve(in_view[-1], 50)
        if len(in_view) > 5:
            in_view.pop(0)
    assert palette.capacity <= 512


def test_a_figure_collected_on_another_thread_is_returned_by_the_next_reserve(palette):
    figure = _Figure()
    palette.reserve(figure, 64)
    holder = [figure]
    del figure

    def collect():
        holder.clear()
        gc.collect()

    thread = threading.Thread(target=collect)
    thread.start()
    thread.join()
    assert palette.reserve(_Figure(), 64) == 0
    assert palette.capacity == 64


def test_a_figure_that_does_not_fit_grows_the_palette_by_what_it_needs(palette):
    kept = _Figure()
    palette.reserve(kept, 60)
    assert palette.reserve(_Figure(), 100) == 60
    assert palette.capacity >= 160


def test_a_figure_asking_again_keeps_its_range(palette):
    figure = _Figure()
    base = palette.reserve(figure, 10)
    assert palette.reserve(figure, 10) == base
    assert palette.reserved_base(figure) == base


def test_the_allocator_grows_with_its_tail_joined_to_the_free_range_before_it():
    ranges = RangeAllocator(10)
    assert ranges.allocate(4) == 0
    ranges.grow(30)
    assert ranges.capacity == 30
    assert ranges.free == 26
    assert ranges.allocate(26) == 4
