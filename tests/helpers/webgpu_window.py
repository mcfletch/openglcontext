"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_window.py``."""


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
