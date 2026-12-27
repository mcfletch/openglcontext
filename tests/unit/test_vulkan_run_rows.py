"""The runs of the static store that a pass records together as rows are the runs it records one call at a time
(``WebGPUPass.encode``, ``RenderPassEncoder.draw_run_rows``)."""
import types

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import encoders as vulkan_encoders  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import test_vulkan_mesh_plans as meshes  # noqa: E402 after the skip

SIZE = meshes.SIZE

# The pictures compared here hold every shape from their first frame: temporal anti-aliasing keeps what each frame drew, and the pass builds in
# slices of wall-clock time.
pytestmark = pytest.mark.usefixtures('built_at_once')


@pytest.fixture
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def test_the_rows_of_a_device_with_no_native_loop_are_the_runs_of_each_list_in_order():
    from OpenGLContext.render.device import RUN_ROW_WIDTH, RenderPassEncoder

    drawn = []
    encoder = types.SimpleNamespace(draw_runs=lambda shared, runs: drawn.append((shared, list(runs))))
    plans = ['first', 'second']
    rows = np.array([[1, 0, 256, 0, 3],
                     [0, 0, 512, 60, 1],
                     [0, 1, 768, 80, 2],
                     [1, 0, 0, 100, 4]], dtype=np.int64)
    assert rows.shape[1] == RUN_ROW_WIDTH
    RenderPassEncoder.draw_run_rows(encoder, ['zero', 'one'], plans, rows, 'indirect')
    assert drawn == [('zero', [('second', 256, 'indirect', 0, 3), ('first', 512, 'indirect', 60, 1)]),
                     ('one', [('first', 768, 'indirect', 80, 2)]),
                     ('zero', [('second', 0, 'indirect', 100, 4)])]


def test_runs_are_recorded_by_the_calls_that_record_them_together(available, monkeypatch):
    rows, singly = [], []
    encoder = vulkan_encoders._VulkanRenderEncoder
    original = encoder.draw_run_rows
    monkeypatch.setattr(encoder, 'draw_run_rows', lambda self, shared, plans, rows_, indirect: rows.append(len(rows_)) or original(self, shared, plans, rows_, indirect))
    runs = encoder.draw_runs
    monkeypatch.setattr(encoder, 'draw_runs', lambda self, shared, found: singly.append(len(found)) or runs(self, shared, found))
    with scene_context(meshes.scene(), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
    assert sum(rows) >= 3
    assert not singly or vulkan_encoders.NATIVE is None or not hasattr(vulkan_encoders.NATIVE, 'record_run_rows')


@pytest.mark.parametrize('definition', [{}, {'shadows': True}, {'rayTracedShadows': True, 'rayTracedOcclusion': True}, {'temporalAA': 'taa'}],
                         ids=['plain', 'shadows', 'traced', 'taa'])
def test_runs_recorded_by_rows_are_the_picture_of_runs_recorded_by_the_device_with_no_native_loop(available, monkeypatch, definition):
    together = meshes.picture(**definition)
    monkeypatch.setattr(vulkan_encoders, 'NATIVE', None)
    alone = meshes.picture(**definition)
    assert together.max() > 60
    assert np.abs(together - alone).max() == 0


def test_a_native_loop_with_no_call_for_run_rows_leaves_them_to_the_runs_it_records_a_list_at_a_time(available, monkeypatch):
    real = vulkan_encoders.NATIVE
    if real is None:
        pytest.skip('the native loop is not installed')

    class Older:
        def __getattr__(self, name):
            if name == 'record_run_rows':
                raise AttributeError(name)
            return getattr(real, name)

    native = meshes.picture()
    monkeypatch.setattr(vulkan_encoders, 'NATIVE', Older())
    assert np.abs(native - meshes.picture()).max() == 0


def test_the_native_loop_refuses_a_row_that_names_no_plan_a_plan_let_go_and_values_out_of_range():
    native = vulkan_encoders.NATIVE
    if native is None or not hasattr(native, 'record_run_rows'):
        pytest.skip('the native loop has no call for run rows')
    number = native.register_plan(1, 2, 3, [4, 5], 6)
    try:
        take = np.array([number], dtype=np.uint32)
        row = [0, 0, 256, 0, 3]
        with pytest.raises(IndexError):
            native.record_run_rows(0, 0, 0, [], take, np.array([[1, *row[1:]]], dtype=np.int64), 7, 100)
        for bad in ([0, -1, 256, 0, 3], [0, 0, -1, 0, 3], [0, 0, 256, -20, 3], [0, 0, 256, 0, -3]):
            with pytest.raises(ValueError, match='range'):
                native.record_run_rows(0, 0, 0, [], take, np.array([bad], dtype=np.int64), 7, 100)
    finally:
        native.release_plans([number])
    with pytest.raises(RuntimeError):
        native.record_run_rows(0, 0, 0, [], take, np.array([[0, 0, 256, 0, 3]], dtype=np.int64), 7, 100)
