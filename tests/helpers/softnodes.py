"""What more than one test module takes from ``tests/unit/scenegraph/test_softnodes.py``."""


class Queue:
    def __init__(self):
        self.calls = []

    def call(self, function, *arguments):
        self.calls.append((function, arguments))


class Context:
    """What the nodes ask of a context: its physics and its render queue."""

    def __init__(self, physics):
        self.physics = physics
        self.renderQueue = Queue()
        self.redraws = 0

    def triggerRedraw(self, force=0):
        self.redraws += 1
