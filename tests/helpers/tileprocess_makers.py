"""Makers the tile process tests start in child processes."""
import os
import signal
import time

import numpy as np


class Maker:
    """Answers each key with its process id, and an array the key decides."""

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay

    def make(self, key):
        if key == 'boom':
            raise ValueError('no tile %s' % key)
        if key == 'die':
            os._exit(3)
        if key == 'interrupt':
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(5.0)
        time.sleep(self.delay)
        return os.getpid(), np.full((200, 300), float(key), dtype='f')


class Meeting:
    """A maker whose answer to a key of 2 or more waits for ``count`` processes to be answering one."""

    def __init__(self, directory: str, count: int) -> None:
        self.directory = directory
        self.count = count

    def make(self, key):
        if key >= 2:
            open(os.path.join(self.directory, str(os.getpid())), 'w').close()  # noqa: OGC121 the name of the file is what is read
            deadline = time.monotonic() + 60.0
            while len(os.listdir(self.directory)) < self.count:
                if time.monotonic() > deadline:
                    raise TimeoutError('no other process is making a tile')
                time.sleep(0.01)
        return os.getpid(), np.full((200, 300), float(key), dtype='f')


def broken_factory():
    raise RuntimeError('cannot build the maker')
