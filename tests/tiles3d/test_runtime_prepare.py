"""A tile is drawn once the uploader has prepared it, and only tiles about to be drawn are prepared.

An uploader that offers ``prepare(tile, drawable)`` answers a future, or None where
there is nothing to wait for. The runtime asks the first time a mounted tile is
selected for drawing, draws the tile's nearest prepared ancestor until the future is
done, and asks again only after the tile has been evicted and come back.
"""
import math
import os
from concurrent.futures import Future

from OpenGLContext.loaders.tiles3d.runtime import TilesetRuntime
from OpenGLContext.loaders.tiles3d.tileset import build_runtime_tileset

FOVY = math.radians(60.0)


class Drawable:
    def __init__(self, tile):
        self.tile = tile


class PreparingUploader:
    """Prepares nothing until told: each tile's future is in ``futures`` for the test to finish"""

    def __init__(self, nbytes=100, answer=Future):
        self.nbytes = nbytes
        self.answer = answer
        self.futures = {}
        self.asked = []
        self.released = []

    def upload(self, tile, payload):  # noqa: ARG002 the runtime's uploader protocol
        return Drawable(tile), self.nbytes

    def prepare(self, tile, drawable):  # noqa: ARG002 the runtime's uploader protocol
        self.asked.append(os.path.basename(tile.content_uri))
        future = self.answer() if self.answer is not None else None
        if future is not None:
            self.futures[os.path.basename(tile.content_uri)] = future
        return future

    def release(self, drawable):
        self.released.append(drawable)


def _loader(tile):
    return "data:" + (tile.content_uri or "")


def _nested():
    box = [0, 0, 0, 5, 0, 0, 0, 5, 0, 0, 0, 5]
    return build_runtime_tileset({
        "asset": {"version": "1.1"}, "geometricError": 400.0,
        "root": {
            "boundingVolume": {"box": box}, "geometricError": 200.0,
            "refine": "REPLACE", "content": {"uri": "root.glb"},
            "children": [{
                "boundingVolume": {"box": box}, "geometricError": 0.0,
                "content": {"uri": "leaf.glb"},
            }],
        },
    })


def _uris(drawables):
    return [os.path.basename(d.tile.content_uri) for d in drawables]


def _runtime(uploader, **named):
    named.setdefault('prefetch_factor', 1.0)
    return TilesetRuntime(_nested(), _loader, uploader, memory_budget=10_000, fovy=FOVY, max_sse=16.0, workers=2, **named)


def _settle(runtime, camera):
    runtime.update(camera=camera, viewport_height=1000)
    assert runtime.wait_for_loads(timeout=5.0)
    return runtime.update(camera=camera, viewport_height=1000)


def test_a_tile_is_not_drawn_until_its_preparation_is_done():
    uploader = PreparingUploader()
    runtime = _runtime(uploader)
    try:
        assert _settle(runtime, (30000, 0, 0)) == []
        uploader.futures['root.glb'].set_result(None)
        assert _uris(runtime.update(camera=(30000, 0, 0), viewport_height=1000)) == ['root.glb']
    finally:
        runtime.shutdown()


def test_the_ancestor_is_drawn_while_a_tile_is_prepared():
    uploader = PreparingUploader()
    runtime = _runtime(uploader)
    try:
        _settle(runtime, (30000, 0, 0))
        uploader.futures['root.glb'].set_result(None)
        runtime.update(camera=(30000, 0, 0), viewport_height=1000)
        assert _uris(_settle(runtime, (0, 0, 0))) == ['root.glb']
        uploader.futures['leaf.glb'].set_result(None)
        assert _uris(runtime.update(camera=(0, 0, 0), viewport_height=1000)) == ['leaf.glb']
    finally:
        runtime.shutdown()


def test_a_tile_is_prepared_once():
    uploader = PreparingUploader()
    runtime = _runtime(uploader)
    try:
        _settle(runtime, (30000, 0, 0))
        for _ in range(3):
            runtime.update(camera=(30000, 0, 0), viewport_height=1000)
        assert uploader.asked == ['root.glb']
        uploader.futures['root.glb'].set_result(None)
        for _ in range(3):
            runtime.update(camera=(30000, 0, 0), viewport_height=1000)
        assert uploader.asked == ['root.glb']
    finally:
        runtime.shutdown()


def test_a_tile_with_nothing_to_wait_for_is_drawn_at_once():
    uploader = PreparingUploader(answer=None)
    runtime = _runtime(uploader)
    try:
        assert _uris(_settle(runtime, (30000, 0, 0))) == ['root.glb']
    finally:
        runtime.shutdown()


def test_a_preparation_that_failed_leaves_the_tile_to_be_made_on_the_render_thread():
    uploader = PreparingUploader()
    runtime = _runtime(uploader)
    try:
        _settle(runtime, (30000, 0, 0))
        uploader.futures['root.glb'].set_exception(RuntimeError('the driver refused'))
        assert _uris(runtime.update(camera=(30000, 0, 0), viewport_height=1000)) == ['root.glb']
    finally:
        runtime.shutdown()


def test_only_tiles_about_to_be_drawn_are_prepared():
    uploader = PreparingUploader()
    runtime = _runtime(uploader, surround=50.0)
    try:
        runtime.update(camera=(0, 0, 0), viewport_height=1000, visible=lambda tile: False)
        assert runtime.wait_for_loads(timeout=5.0)
        runtime.update(camera=(0, 0, 0), viewport_height=1000, visible=lambda tile: False)
        assert len(runtime._drawables) == 2          # resident, out of view
        assert uploader.asked == []
    finally:
        runtime.shutdown()


def test_an_evicted_tile_is_prepared_again_when_it_comes_back():
    uploader = PreparingUploader(nbytes=6_000)
    runtime = TilesetRuntime(_nested(), _loader, uploader, memory_budget=7_000, fovy=FOVY, max_sse=16.0,
                             prefetch_factor=1.0, workers=2, max_releases_per_update=100)
    try:
        _settle(runtime, (30000, 0, 0))
        uploader.futures['root.glb'].set_result(None)
        runtime.update(camera=(30000, 0, 0), viewport_height=1000)
        _settle(runtime, (0, 0, 0))
        uploader.futures['leaf.glb'].set_result(None)
        for _ in range(3):
            runtime.update(camera=(0, 0, 0), viewport_height=1000)
            runtime.wait_for_loads(timeout=5.0)
        # whichever was evicted for the other is made, and prepared, again on its way back
        for camera in ((30000, 0, 0), (0, 0, 0), (30000, 0, 0)):
            for _ in range(3):
                runtime.update(camera=camera, viewport_height=1000)
                runtime.wait_for_loads(timeout=5.0)
                for future in uploader.futures.values():
                    if not future.done():
                        future.set_result(None)
        assert len(uploader.asked) > len(set(uploader.asked))
    finally:
        runtime.shutdown()


def test_an_uploader_with_no_prepare_is_drawn_as_it_always_was():
    class Plain:
        def upload(self, tile, payload):  # noqa: ARG002 the runtime's uploader protocol
            return Drawable(tile), 100

        def release(self, drawable):
            pass

    runtime = _runtime(Plain())
    try:
        assert _uris(_settle(runtime, (30000, 0, 0))) == ['root.glb']
    finally:
        runtime.shutdown()
