"""TilesetRuntime: the per-frame tick tying traversal, loading, upload and eviction.

Uses a fake loader and fake uploader (no GL) so the streaming orchestration is
exercised directly: async load then upload, coarse-parent fallback while a finer
child streams, upload throttling, memory-budget eviction with resource release, and
graceful handling of a failed load.
"""
import os
import math
import threading
import pytest

from OpenGLContext.loaders.tiles3d.tileset import build_runtime_tileset
from OpenGLContext.loaders.tiles3d.runtime import TilesetRuntime

FOVY = math.radians(60.0)


class Drawable:
    def __init__(self, tile):
        self.tile = tile


class FakeUploader:
    def __init__(self, nbytes=100):
        self.nbytes = nbytes
        self.uploaded = []
        self.released = []

    def upload(self, tile, payload):  # noqa: ARG002 the runtime's uploader protocol
        self.uploaded.append(tile)
        return Drawable(tile), self.nbytes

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


def test_far_camera_loads_and_draws_root():
    up = FakeUploader()
    rt = TilesetRuntime(_nested(), _loader, up, memory_budget=10_000,
                        fovy=FOVY, max_sse=16.0, workers=2)
    try:
        rt.update(camera=(30000, 0, 0), viewport_height=1000)  # schedules root load
        assert rt.wait_for_loads(timeout=5.0)
        drawn = rt.update(camera=(30000, 0, 0), viewport_height=1000)  # uploads + draws
        assert _uris(drawn) == ["root.glb"]
    finally:
        rt.shutdown()


def test_parent_fallback_while_child_loads():
    up = FakeUploader()
    rt = TilesetRuntime(_nested(), _loader, up, memory_budget=10_000,
                        fovy=FOVY, max_sse=16.0, prefetch_factor=1.0, workers=2)
    try:
        # Establish root resident from far away.
        rt.update(camera=(30000, 0, 0), viewport_height=1000)
        assert rt.wait_for_loads(timeout=5.0)
        rt.update(camera=(30000, 0, 0), viewport_height=1000)
        # Jump close: ideal render is the leaf, not yet resident -> draw root fallback.
        drawn = rt.update(camera=(0, 0, 0), viewport_height=1000)
        assert _uris(drawn) == ["root.glb"]
        # Once the leaf finishes, it replaces the fallback.
        assert rt.wait_for_loads(timeout=5.0)
        drawn = rt.update(camera=(0, 0, 0), viewport_height=1000)
        assert _uris(drawn) == ["leaf.glb"]
    finally:
        rt.shutdown()


def test_upload_is_throttled_per_update():
    box = [0, 0, 0, 5, 0, 0, 0, 5, 0, 0, 0, 5]
    ts = build_runtime_tileset({
        "asset": {"version": "1.1"}, "geometricError": 400.0,
        "root": {
            "boundingVolume": {"box": box}, "geometricError": 200.0, "refine": "ADD",
            "content": {"uri": "root.glb"},
            "children": [
                {"boundingVolume": {"box": box}, "geometricError": 0.0,
                 "content": {"uri": "c%d.glb" % i}} for i in range(6)
            ],
        },
    })
    up = FakeUploader()
    rt = TilesetRuntime(ts, _loader, up, memory_budget=10_000, fovy=FOVY,
                        max_sse=16.0, max_uploads_per_update=2, workers=4)
    try:
        rt.update(camera=(0, 0, 0), viewport_height=1000)
        assert rt.wait_for_loads(timeout=5.0)
        # Every update uploads at most the cap, even with all 7 tiles ready; it takes
        # several updates to drain them.
        counts = []
        for _ in range(6):
            before = len(up.uploaded)
            rt.update(camera=(0, 0, 0), viewport_height=1000)
            counts.append(len(up.uploaded) - before)
        assert max(counts) <= 2
        assert len(up.uploaded) == 7  # all eventually uploaded, just throttled
    finally:
        rt.shutdown()


def test_eviction_releases_gl_resources_and_respects_budget():
    box = [0, 0, 0, 5, 0, 0, 0, 5, 0, 0, 0, 5]
    ts = build_runtime_tileset({
        "asset": {"version": "1.1"}, "geometricError": 400.0,
        "root": {
            "boundingVolume": {"box": box}, "geometricError": 200.0, "refine": "ADD",
            "content": {"uri": "root.glb"},
            "children": [
                {"boundingVolume": {"box": box}, "geometricError": 0.0,
                 "content": {"uri": "c%d.glb" % i}} for i in range(4)
            ],
        },
    })
    up = FakeUploader(nbytes=100)
    # Budget only fits ~3 tiles; up close all 5 are wanted (over budget is allowed);
    # moving far drops the children from the want set, and *then* they are evictable.
    rt = TilesetRuntime(ts, _loader, up, memory_budget=300, fovy=FOVY,
                        max_sse=16.0, max_uploads_per_update=100, workers=4)
    try:
        for _ in range(3):  # fill: root + 4 children resident (500 bytes, over budget)
            rt.update(camera=(0, 0, 0), viewport_height=1000)
            rt.wait_for_loads(timeout=5.0)
        for _ in range(3):  # retreat: only root wanted, children now evictable
            rt.update(camera=(30000, 0, 0), viewport_height=1000)
            rt.wait_for_loads(timeout=5.0)
        assert rt.residency.resident_bytes <= 300  # back within budget
        assert len(up.released) >= 1  # evicted children released their GL resources
    finally:
        rt.shutdown()


def test_failed_load_does_not_crash_update():
    def bad_loader(_tile):
        raise IOError("network down")

    up = FakeUploader()
    rt = TilesetRuntime(_nested(), bad_loader, up, memory_budget=10_000,
                        fovy=FOVY, max_sse=16.0, workers=2)
    try:
        rt.update(camera=(10000, 0, 0), viewport_height=1000)
        assert rt.wait_for_loads(timeout=5.0)
        drawn = rt.update(camera=(10000, 0, 0), viewport_height=1000)
        assert drawn == []  # nothing renderable, but no exception
        assert up.uploaded == []
    finally:
        rt.shutdown()


def test_coarser_tiles_are_resident_before_a_camera_inside_them_needs_them():
    """A camera inside a tile refines it, so its own content is never rendered; it is
    still loaded, to be drawn while the finer tiles beneath it arrive."""
    up = FakeUploader()
    rt = TilesetRuntime(_nested(), _loader, up, memory_budget=10_000,
                        fovy=FOVY, max_sse=16.0, prefetch_factor=1.0, workers=1)
    try:
        rt.update(camera=(0, 0, 0), viewport_height=1000)
        assert rt.wait_for_loads(timeout=5.0)
        drawn = rt.update(camera=(0, 0, 0), viewport_height=1000)
        assert _uris(drawn) == ["leaf.glb"]
        assert {tile.content_uri.rsplit("/", 1)[-1] for tile in rt._drawables} \
            == {"root.glb", "leaf.glb"}
    finally:
        rt.shutdown()


def test_no_coarser_tile_is_loaded_into_a_full_budget():
    up = FakeUploader()
    rt = TilesetRuntime(_nested(), _loader, up, memory_budget=10_000,
                        fovy=FOVY, max_sse=16.0, prefetch_factor=1.0, workers=1)
    try:
        rt.residency.resident_bytes = 10_000
        rt.update(camera=(0, 0, 0), viewport_height=1000)
        assert rt.wait_for_loads(timeout=5.0)
        rt.update(camera=(0, 0, 0), viewport_height=1000)
        assert {tile.content_uri.rsplit("/", 1)[-1] for tile in rt._drawables} == {"leaf.glb"}
    finally:
        rt.shutdown()


def test_tiles_around_the_camera_load_though_the_view_leaves_them_out():
    up = FakeUploader()
    rt = TilesetRuntime(_nested(), _loader, up, memory_budget=10_000, fovy=FOVY,
                        max_sse=16.0, prefetch_factor=1.0, workers=1, surround=50.0)
    try:
        rt.update(camera=(0, 0, 0), viewport_height=1000, visible=lambda tile: False)
        assert rt.wait_for_loads(timeout=5.0)
        drawn = rt.update(camera=(0, 0, 0), viewport_height=1000, visible=lambda tile: False)
        assert drawn == []                                   # nothing in view is drawn
        assert {tile.content_uri.rsplit("/", 1)[-1] for tile in rt._drawables} \
            == {"leaf.glb", "root.glb"}                      # and what is around is resident
    finally:
        rt.shutdown()


def _many_leaves(count):
    box = [0, 0, 0, 5, 0, 0, 0, 5, 0, 0, 0, 5]
    return build_runtime_tileset({
        "asset": {"version": "1.1"}, "geometricError": 400.0,
        "root": {
            "boundingVolume": {"box": box}, "geometricError": 200.0, "refine": "ADD",
            "children": [{"boundingVolume": {"box": box}, "geometricError": 0.0,
                          "content": {"uri": "c%d.glb" % i}} for i in range(count)],
        },
    })


def test_evicted_tiles_are_released_a_few_a_frame_not_all_at_once():
    """Releasing a tile deletes its GL objects, which costs a frame; a budget that falls under many tiles at once
    spreads that over the frames that follow."""
    up = FakeUploader(nbytes=100)
    rt = TilesetRuntime(_many_leaves(6), _loader, up, memory_budget=10_000, fovy=FOVY,
                        max_sse=16.0, prefetch_factor=1.0, workers=2)
    try:
        rt.update(camera=(0, 0, 0), viewport_height=1000)
        assert rt.wait_for_loads(timeout=5.0)
        for _ in range(3):                                  # uploads are throttled to a few an update
            rt.update(camera=(0, 0, 0), viewport_height=1000)
        assert len(rt._drawables) == 6 and not up.released
        rt.residency.memory_budget = 0                      # everything is over budget, and out of view
        rt.update(camera=(0, 0, 0), viewport_height=1000, visible=lambda tile: False)
        assert len(up.released) <= rt.max_releases_per_update
        for _ in range(8):
            rt.update(camera=(0, 0, 0), viewport_height=1000, visible=lambda tile: False)
        assert len(up.released) == 6
    finally:
        rt.shutdown()


def test_shutdown_releases_what_is_still_waiting_to_be_released():
    up = FakeUploader(nbytes=100)
    rt = TilesetRuntime(_many_leaves(4), _loader, up, memory_budget=10_000, fovy=FOVY,
                        max_sse=16.0, prefetch_factor=1.0, workers=2, max_releases_per_update=1)
    rt.update(camera=(0, 0, 0), viewport_height=1000)
    assert rt.wait_for_loads(timeout=5.0)
    rt.update(camera=(0, 0, 0), viewport_height=1000)
    rt.residency.memory_budget = 0
    rt.update(camera=(0, 0, 0), viewport_height=1000, visible=lambda tile: False)
    assert len(up.released) < 4
    rt.shutdown()
    assert len(up.released) == 4


def _massing_over_detail():
    """Two branches under a content-free root, each a coarse tile over a fine one."""
    def branch(x, name):
        box = [x, 0, 0, 5, 0, 0, 0, 5, 0, 0, 0, 5]
        return {"boundingVolume": {"box": box}, "geometricError": 100.0, "content": {"uri": name + "_coarse.glb"},
                "children": [{"boundingVolume": {"box": box}, "geometricError": 0.0, "content": {"uri": name + "_fine.glb"}}]}
    return build_runtime_tileset({
        "asset": {"version": "1.1"}, "geometricError": 400.0,
        "root": {"boundingVolume": {"box": [0, 0, 0, 3000, 0, 0, 0, 5, 0, 0, 0, 5]}, "geometricError": 300.0,
                 "refine": "ADD", "children": [branch(-1500, "west"), branch(1500, "east")]},
    })


def _resident(rt):
    return {tile.content_uri.rsplit("/", 1)[-1] for tile in rt._drawables}


def test_the_coarsest_content_of_every_branch_is_resident_whichever_way_the_camera_faces():
    """A turn into a direction not visited has the coarse tiles to show until the fine ones arrive."""
    up = FakeUploader()
    rt = TilesetRuntime(_massing_over_detail(), _loader, up, memory_budget=10_000, fovy=FOVY,
                        max_sse=16.0, prefetch_factor=1.0, workers=1)
    try:
        for _ in range(2):
            rt.update(camera=(0, 0, 0), viewport_height=1000, visible=lambda tile: False)
            assert rt.wait_for_loads(timeout=5.0)
        assert _resident(rt) == {"west_coarse.glb", "east_coarse.glb"}
    finally:
        rt.shutdown()


def test_the_coarsest_content_is_not_loaded_into_a_full_budget():
    up = FakeUploader()
    rt = TilesetRuntime(_massing_over_detail(), _loader, up, memory_budget=10_000, fovy=FOVY,
                        max_sse=16.0, prefetch_factor=1.0, workers=1)
    try:
        rt.residency.resident_bytes = 10_000
        for _ in range(2):
            rt.update(camera=(0, 0, 0), viewport_height=1000, visible=lambda tile: False)
            assert rt.wait_for_loads(timeout=5.0)
        assert _resident(rt) == set()
    finally:
        rt.shutdown()
