"""Movie frames decoded in a GL context of their own and handed back as pixels, for the APIs that draw through a device."""
import logging
import threading

import numpy as np
import pytest

from OpenGLContext.testing.desktopgl import desktop_gl_is_refused
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.video import hostframes, playback


@pytest.fixture(autouse=True)
def fresh_reports():
    playback.forget_reports()
    yield
    playback.forget_reports()


class FakeContext:
    released = False

    def release(self):
        self.released = True


class FakeMovie:
    size = (4, 2)


class FakePlayback:
    def __init__(self, movie, sampler):
        self.target = hostframes.HostTarget(movie.size, sampler)
        self.threads = set()
        self.closed = False
        self.failed = False

    def texture(self, seconds):
        self.threads.add(threading.current_thread())
        if self.failed:
            return None
        shade = int(seconds)
        if self.target.pixels is None or self.target.pixels[0, 0, 0] != shade:
            self.target.hold(np.full((2, 4, 4), shade, np.uint8))
        return self.target

    def close(self):
        self.closed = True


@pytest.fixture
def decoding():
    held = FakeContext()
    thread = hostframes.DecodeThread(lambda: held)
    thread.held = held
    yield thread
    thread.close()


def test_a_frame_is_decoded_on_the_decoding_thread_and_numbered_when_it_changes(decoding):
    made = []

    def make(movie, sampler):
        made.append(FakePlayback(movie, sampler))
        return made[-1]

    movie = hostframes.HostMovie(FakeMovie(), {}, thread=decoding, make_playback=make)
    first, pixels = movie.frame(1.0)
    assert pixels.shape == (2, 4, 4) and pixels[0, 0, 0] == 1
    assert movie.frame(1.2)[0] == first
    second, pixels = movie.frame(2.0)
    assert second != first and pixels[0, 0, 0] == 2
    assert made[0].threads and threading.current_thread() not in made[0].threads
    movie.close()
    decoding.call(lambda: None)
    assert made[0].closed


def test_a_movie_that_cannot_be_played_has_no_frame(decoding):
    def make(movie, sampler):
        found = FakePlayback(movie, sampler)
        found.failed = True
        return found

    assert hostframes.HostMovie(FakeMovie(), {}, thread=decoding, make_playback=make).frame(0.0) is None


def test_no_context_to_decode_in_is_no_frame_with_one_reason(caplog):
    def refused():
        raise RuntimeError('there is no EGL here')

    thread = hostframes.DecodeThread(refused)
    movie = hostframes.HostMovie(FakeMovie(), {}, thread=thread, make_playback=FakePlayback)
    with caplog.at_level(logging.WARNING):
        assert movie.frame(0.0) is None
        assert movie.frame(1.0) is None
    thread.close()
    assert caplog.text.count('there is no EGL here') == 1


def test_closing_the_thread_releases_its_context():
    held = FakeContext()
    thread = hostframes.DecodeThread(lambda: held)
    thread.call(lambda: None)
    thread.close()
    thread.close()
    assert held.released


def test_a_frame_texture_is_read_back_from_the_private_context():
    if desktop_gl_is_refused():
        pytest.skip('the decoding context is desktop GL, which this run refuses')
    if api_unavailable('gl', software=False):
        pytest.skip('no GL here')
    pixels = np.arange(8 * 6 * 4, dtype=np.uint8).reshape(6, 8, 4)

    def made_and_read():
        from OpenGLContext.render import resources
        from OpenGLContext.render.device import TextureDescription, TextureFormat, TextureUsage

        texture = resources.create_texture(TextureDescription(
            8, 6, TextureFormat.RGBA8_SRGB, TextureUsage.SAMPLED | TextureUsage.COPY_DST))
        texture.write(pixels)
        target = hostframes.HostTarget((6, 4), {})
        target.copy_from(texture.id)
        texture.delete()
        return target.serial, target.pixels

    thread = hostframes.DecodeThread()
    try:
        answered = thread.call(made_and_read)
    finally:
        thread.close()
    assert answered is not None
    serial, read = answered
    assert serial == 1
    assert (read == pixels[:4, :6]).all()
