"""A skeleton's dispatches read their records from one buffer, which is written once for all of a call's passes."""
import contextlib

import numpy as np

from OpenGLContext.character import webgpuskeleton


class _Buffer:
    def __init__(self):
        self.writes = []

    def write(self, data, offset=0):
        self.writes.append((offset, np.frombuffer(bytes(np.ascontiguousarray(data)), dtype=np.int32).copy()))


class _Encoder:
    def __init__(self):
        self.offsets = []

    def set_pipeline(self, pipeline):
        pass

    def set_bind_group(self, index, group, offsets):
        self.offsets.append(list(offsets))

    def dispatch(self, groups):
        pass


class _Frame:
    def __init__(self):
        self.encoder = _Encoder()

    @contextlib.contextmanager
    def compute_pass(self):
        yield self.encoder


class _Device:
    uniform_alignment = 256

    def __init__(self):
        self.frame = _Frame()
        self.submitted = 0

    def begin_frame(self):
        return self.frame

    def submit(self, frame, counted=True):
        self.submitted += 1

    submit_with_next = submit


def skeleton():
    made = webgpuskeleton.WebGPUSkeleton.__new__(webgpuskeleton.WebGPUSkeleton)
    made.device = _Device()
    made._records, made._stride = _Buffer(), 256
    made._pipelines = dict.fromkeys(('blend', 'world', 'palette'))
    made._group = lambda name, palette: name
    return made


def test_the_records_of_a_call_are_one_write_each_at_its_own_place():
    made = skeleton()
    made._dispatch(('blend', webgpuskeleton.BLEND_RECORD, (3, 4, 5, 0, 0), 1),
                   ('world', webgpuskeleton.WORLD_RECORD, (6, 7, 0, 0, 0), 1),
                   ('palette', webgpuskeleton.PALETTE_RECORD, (8, 0, 0, 9, 10), 1))
    assert len(made._records.writes) == 1
    offset, words = made._records.writes[0]
    assert offset == 0
    rows = words.reshape(3, -1)
    assert rows[0][:3].tolist() == [3, 4, 5]
    assert rows[1][:2].tolist() == [6, 7]
    assert rows[2][[0, 3, 4]].tolist() == [8, 9, 10]
    assert made.device.frame.encoder.offsets == [[0], [256], [512]]


def test_a_call_with_two_passes_writes_from_the_first_of_its_records():
    made = skeleton()
    made._dispatch(('world', webgpuskeleton.WORLD_RECORD, (6, 7, 0, 0, 0), 1),
                   ('palette', webgpuskeleton.PALETTE_RECORD, (8, 0, 0, 9, 10), 1))
    (offset, words), = made._records.writes
    assert offset == 256
    assert words.reshape(2, -1)[0][:2].tolist() == [6, 7]
