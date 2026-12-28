"""An upload thread that fails to start gives its context back, and finishes the commands of a job that raised."""
import pytest

from OpenGLContext import gpuupload
from OpenGLContext.render import resources


class _Shared:
    def __init__(self, fail=False):
        self.fail = fail
        self.destroyed = 0
        self.released = 0

    def make_current(self):
        if self.fail:
            raise RuntimeError('no context for the upload thread')

    def release_current(self):
        self.released += 1

    def destroy(self):
        self.destroyed += 1


def test_a_thread_that_cannot_make_its_context_current_destroys_it():
    shared = _Shared(fail=True)
    with pytest.raises(RuntimeError, match='no context'):
        gpuupload.UploadThread(shared)
    assert shared.destroyed == 1


def test_the_commands_of_a_job_that_raised_are_finished(monkeypatch):
    finished = []
    monkeypatch.setattr(resources, 'finish', lambda: finished.append(True))
    uploads = gpuupload.UploadThread(_Shared())
    try:
        with pytest.raises(ValueError, match='boom'):
            uploads.run(lambda: (_ for _ in ()).throw(ValueError('boom')))
    finally:
        uploads.close()
    assert finished == [True]
