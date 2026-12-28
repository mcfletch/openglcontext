"""What more than one test module takes from ``tests/unit/tooling/test_contentpacks_fetch.py``."""

import functools
import hashlib
import http.server
import io
import os
import pytest
import tarfile
import threading

from OpenGLContext.contentpacks.pack import ContentPack


@pytest.fixture
def served(tmp_path):
    """A directory served over HTTP, and the base URL it is at."""
    where = tmp_path / 'served'
    where.mkdir()
    handler = functools.partial(Quiet, directory=str(where))
    server = Patient(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield where, 'http://127.0.0.1:%d' % (server.server_address[1],)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        """A suite is not a place for a request log."""


class Patient(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        """A client that walked away is the point of the cancel and cap cases.

        The default prints a BrokenPipeError traceback, which is noise here and
        would hide one that mattered.
        """


@pytest.fixture
def cache(tmp_path):
    """The resolver's download cache, kept out of the user's own."""
    return str(tmp_path / 'cache')


def make_tarball(where, name, members=('world.json', 'tiles/t_0.glb'), big=0):
    """A tarball of ``members``; ``big`` bytes each where a size is wanted.

    Incompressible content for the sized form, so the archive on the wire is
    about as large as what it holds -- a tarball of zeroes is not a download.
    """
    path = where / name
    with tarfile.open(path, 'w:gz') as handle:  # noqa: OGC121 an archive a test writes in its own temporary directory
        for member in members:
            payload = os.urandom(big) if big else b'x' * 16
            info = tarfile.TarInfo(member)
            info.size = len(payload)
            handle.addfile(info, io.BytesIO(payload))
    return path


def pack(url, **extra):
    values = dict(
        key='glisteel/ashdown', title='Ashdown', url=url, directory='ashdown',
        archive='tar', approximate_bytes=4096, copyright='BSD-3-Clause',
        marker='world.json')
    values.update(extra)
    return ContentPack(**values)


def digest_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
