"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_window.py``."""
import threading
import time


class StubContext:
    def __init__(self):
        self.resized = []
        self.system = None

    loopTrace = None
    deferRedraw = False

    def getApplicationName(self):
        return 'a test'

    def closeJournals(self, reason):
        pass

    def OnResize(self, width, height):
        self.resized.append((width, height))
        self.system.resize(width, height)

    def OnQuit(self):
        self.system.quit()


class LoopContext(StubContext):
    """A context the main loop can run: its one frame presents, stalls, presents three more times, and ends the loop.

    ``test_webgpu_glfw_real_window.py`` runs it on a real window, where the stall outlasts the compositor's ping of a newly
    mapped window and the presents after it are the first reads of the display connection since the last event dispatch.
    """

    drawPollTimeout = 0.01

    def __init__(self):
        super().__init__()
        self.redrawRequest = threading.Event()
        self.drawn = 0

    def runRenderQueue(self):
        pass

    def pumpKeyRepeats(self):
        pass

    def OnIdle(self):
        pass

    def runFrameHooks(self):
        pass

    def OnDraw(self, force=0):
        self.drawn += 1
        self.system.swap()
        time.sleep(1.0)
        for _frame in range(3):
            self.system.swap()
        self.system.finished = True
