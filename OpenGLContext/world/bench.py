"""``oglc-world-bench``: a camera walks a street of generated city tiles on an ``api='vulkan'`` context, and each frame is measured.

The walk streams tiles (:class:`~OpenGLContext.scenegraph.generatedtiles.GeneratedTiles` over :class:`~OpenGLContext.world.tiles.GridTiles` and
:class:`~OpenGLContext.world.blocks.BlockAuthor`) with a square window of ``tiles`` by ``tiles`` of them around the camera, so the cost of
1, 4, 9 and 16 tiles can be told apart from the cost of the walk.  Every frame is recorded by the pass and then waited for (see
:mod:`OpenGLContext.world.measure`), so the CPU's part and the card's part of it are separate figures.

:class:`WorldWalk` holds the arithmetic of the walk and the loop, and has no window; :func:`run` opens the context.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

import numpy as np

from OpenGLContext import atomicfiles
from OpenGLContext.viewer.walkroute import WalkRoute
from OpenGLContext.world.blocks import ATLAS, BlockAuthor, BlockMaker
from OpenGLContext.world.grid import TileGrid
from OpenGLContext.world.measure import FrameRecord, summarise
from OpenGLContext.world.tiles import GridTiles

__all__ = ['WalkConfig', 'WorldWalk', 'main', 'run', 'showcase_materials']

EYE_HEIGHT = 1.7


@dataclass
class WalkConfig:
    """What a run walks and how it is drawn.

    ``tiles`` is the side of the square window of tiles around the camera (1, 2, 3 or 4 for 1, 4, 9 or 16 tiles); ``edge`` the tile's width in
    metres; ``levels`` the levels of detail each tile is built at; ``speed`` the walk's pace in metres a second and ``seconds`` its length.
    ``size`` is the window and ``render_scale`` the share of it a frame is drawn at, under ``temporalAA='taau'``; ``rays`` draws with traced
    shadows, reflections and occlusion.  ``workers`` are the threads that make tiles, ``processes`` the child processes that do instead (0 for
    threads), and ``max_uploads`` the tiles adopted into the scene by one streaming tick.
    """

    tiles: int = 3
    edge: float = 128.0
    levels: int = 1
    speed: float = 15.0
    seconds: float = 20.0
    size: tuple[int, int] = (1280, 720)
    render_scale: float = 1.0
    rays: bool = True
    workers: int = 2
    processes: int = 0
    max_uploads: int = 4
    seed: int = 1
    software: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


def showcase_materials(seed: int = 1) -> dict[str, Any]:
    """The materials of a city tile, made from the showcase's: each role of a facade kit, each wall, the ground and the pad round a block."""
    from OpenGLContext.bin.showcase.materials import DRY, Materials  # noqa: PLC0415 the materials of a block are the showcase's until the world owns them
    from OpenGLContext.bin.showcase.skyline import WALL_MATERIALS  # noqa: PLC0415 as above
    from OpenGLContext.scenegraph import interiors  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.imagedata import ImageDataTexture  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: PLC0415 kept with its use
    from PIL import Image  # noqa: PLC0415 kept with its use

    m = Materials()
    picture, _atlas = interiors.room_atlas(*ATLAS, seed)
    rooms = PhysicalMaterial(baseColor=(0.02, 0.02, 0.02), metallic=0.0, roughness=0.5, emissiveColor=(1.0, 1.0, 1.0), emissiveStrength=2.7,
                             emissiveTexture=ImageDataTexture(image=Image.fromarray(picture, 'RGB')), **DRY)
    found: dict[str, Any] = {'slab': m['kerb'], 'reveal': m['footing'], 'frame': m['steel_dark'], 'glass': m['facade_glass'], 'room': rooms,
                             'roof': m['canopy_roof'], 'plant': m['steel_grey'], 'metal': m['steel_dark'], 'ground': m['ground'], 'pad': m['kerb']}
    for wall in WALL_MATERIALS.values():
        found[wall] = m[wall]
    return found


class WorldWalk:
    """A camera walking a street of a tile grid: where it is at a time, the tiles it holds, and the frame loop that records each frame.

    The street runs along x on the line between two rows of tiles (z = 0), from ``x = 0``.  The loop is given what draws a frame, so it is
    exercised with and without a window.
    """

    def __init__(self, config: WalkConfig) -> None:
        self.config = config
        length = config.speed * config.seconds
        self.route = WalkRoute([(0.0, EYE_HEIGHT, 0.0), (length, EYE_HEIGHT, 0.0)], config.speed)
        self.grid = TileGrid(config.edge)

    def eye_at(self, seconds: float) -> np.ndarray:
        """The camera's position ``seconds`` into the walk."""
        return self.route.position_at(seconds * self.route.speed)

    def yaw_at(self, seconds: float) -> float:
        """The camera's heading ``seconds`` into the walk, radians about +y."""
        return self.route.heading_at(seconds * self.route.speed)

    def generator(self, materials: Mapping[str, Any]) -> GridTiles:
        """The tiles of the walk's city."""
        maker = BlockMaker(self.config.seed, self.config.edge, levels=self.config.levels)
        author = BlockAuthor(self.grid, materials, maker)
        return GridTiles(self.grid, author, window=self.config.tiles)

    def frames(self, draw: Callable[[np.ndarray, float], Any], now: Callable[[], float] = time.perf_counter, until: Optional[float] = None) -> Iterator[float]:
        """Call ``draw(eye, yaw)`` for each frame of the walk, at the eye the clock puts the camera at; yields the seconds into the walk.

        The camera moves by the clock, as a player does, so a slow frame is a longer step.
        """
        start = now()
        seconds = 0.0
        limit = self.config.seconds if until is None else until
        while seconds < limit:
            draw(self.eye_at(seconds), self.yaw_at(seconds))
            yield seconds
            seconds = now() - start


def _frame_fields(config: WalkConfig) -> dict[str, Any]:
    """The context definition's fields for ``config``."""
    fields: dict[str, Any] = {'shadowCascades': 2, 'ibl': 'analytic'}
    if config.render_scale < 1.0:
        fields.update(temporalAA='taau', renderScale=config.render_scale)
    else:
        fields.update(temporalAA='off')
    if config.rays:
        fields.update(rayTracedShadows=True, rayTracedReflections=True, rayTracedOcclusion=True)
    fields.update(config.extra)
    return fields


def _scene(tiles: Any) -> list[Any]:
    """The nodes beside the tiles: a navigation info without a headlight, a sun with shadows and a sky."""
    from OpenGLContext.scenegraph import basenodes  # noqa: PLC0415 kept with its use

    sun = basenodes.DirectionalLight(direction=(-0.45, -0.75, -0.35), color=(1.0, 0.93, 0.82), intensity=6.0, shadows=True)
    sky = basenodes.Background(skyColor=[(0.25, 0.42, 0.75), (0.7, 0.78, 0.9)], skyAngle=[1.5], groundColor=[(0.3, 0.3, 0.3), (0.5, 0.5, 0.5)], groundAngle=[1.5])
    return [basenodes.NavigationInfo(headlight=False, type=['WALK', 'ANY'], speed=3.0), sky, sun, tiles]


class _Probe:
    """What a frame leaves to read: the pass's counts, the ray scene's, and the device's memory."""

    def __init__(self, context: Any) -> None:
        self.context = context

    def counts(self) -> tuple[int, int, int, int, int, int, int]:
        """``(draws, triangles, traced, placed, pending, structure bytes, scratch bytes)`` of the frame just drawn."""
        drawn = self.context.backend.drawing_pass(self.context, create=False)
        if drawn is None:
            return (0, 0, 0, 0, 0, 0, 0)
        stats = drawn.stats
        rays = getattr(drawn, '_scene_rays', None)
        scene = None if rays is None else rays.scene
        return (int(stats.draws), int(getattr(stats, 'triangles', 0)), int(getattr(scene, 'triangles', 0)), int(getattr(scene, 'placed', 0)),
                int(getattr(scene, 'pending', 0)), int(getattr(scene, 'structure_bytes', 0)), int(getattr(scene, 'scratch_bytes', 0)))

    def memory(self) -> int:
        """The bytes of device memory the pass's device has been handed."""
        device = self.context.windowsystem.device
        return int(device.memory.allocated)

    def wait(self) -> None:
        """Wait for the card to finish what was submitted."""
        self.context.windowsystem.device.timeline.wait_all()


def _absent(nodes: Sequence[Any], among: Sequence[Any]) -> int:
    """How many of ``nodes`` are not among ``among``, compared by identity."""
    return sum(1 for node in nodes if not any(node is held for held in among))


def settle(context: Any, tiles: Any, eye: np.ndarray, height: float, limit: int = 600) -> int:
    """Draw frames at ``eye`` until the tiles are all drawn and the pass has made everything it was given; the frames it took."""
    from OpenGLContext.testing.scenes import drawn_image  # noqa: PLC0415 kept with its use

    for frame in range(limit):
        tiles.update_for_camera(eye, height)
        drawn_image(context)
        if (not tiles.runtime.pending_uploads and tiles.wait_for_loads(0.0) and not context.shapesPreparing() and not context.framesToConverge()
                and len(tiles.children) == len(tiles.tileset.root.children)):
            return frame + 1
    return limit


def run(config: WalkConfig, say: Callable[[str], None] = print) -> dict[str, Any]:
    """Walk ``config``'s street on a Vulkan context and return the run's figures (:func:`~OpenGLContext.world.measure.summarise`) and its frames."""
    from OpenGLContext import quaternion  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.generatedtiles import GeneratedTiles  # noqa: PLC0415 kept with its use
    from OpenGLContext.testing.scenes import scene_context  # noqa: PLC0415 kept with its use

    walk = WorldWalk(config)
    materials = showcase_materials(config.seed)
    generator = walk.generator(materials)
    maker = None
    if config.processes:
        # the maker is the same arguments as the author's own: a child builds its own BlockMaker and returns the arrays
        maker = ('OpenGLContext.world.blocks:BlockMaker', (config.seed, config.edge, 14.0, config.levels))
    tiles = GeneratedTiles(generator, reach=config.edge * config.tiles, memory_budget=2 << 30, max_uploads_per_update=config.max_uploads,
                           workers=config.workers, maker=maker, processes=max(1, config.processes))
    environment = {} if config.software else {'OPENGLCONTEXT_VULKAN_ADAPTER': 'hardware'}
    height = float(config.size[1])
    records: list[FrameRecord] = []
    with scene_context(_scene(tiles), size=config.size, api='vulkan', software=config.software, environment=environment, **_frame_fields(config)) as context:
        platform = context.getViewPlatform()
        probe = _Probe(context)
        first = walk.eye_at(0.0)
        platform.setPosition([float(v) for v in first])
        platform.quaternion = quaternion.fromXYZR(0, 1, 0, walk.yaw_at(0.0))
        tiles.prime(first, height)
        settled = settle(context, tiles, first, height)
        say('settled after %d frames with %d tiles drawn' % (settled, len(tiles.children)))
        shown: list[Any] = list(tiles.children)

        def draw(eye: np.ndarray, yaw: float) -> None:
            nonlocal shown
            platform.setPosition([float(v) for v in eye])
            platform.quaternion = quaternion.fromXYZR(0, 1, 0, yaw)
            began = time.perf_counter()
            tiles.update_for_camera(eye, height)
            ticked = time.perf_counter()
            context.OnDraw(force=1)
            recorded = time.perf_counter()
            probe.wait()
            finished = time.perf_counter()
            now = list(tiles.children)
            draws, triangles, traced, placed, pending, structures, scratch = probe.counts()
            records.append(FrameRecord(
                len(records), (ticked - began) * 1e3, (recorded - began) * 1e3, (finished - recorded) * 1e3, len(now), _absent(now, shown), _absent(shown, now),
                int(context.shapesPreparing()), pending, draws, triangles, traced, placed, probe.memory(), structures, scratch))
            shown = now

        for _ in walk.frames(draw):
            pass
        tiles.dispose()
        tiles.shutdown()
    figures = summarise(records)
    figures['config'] = {key: value for key, value in asdict(config).items() if key != 'extra'}
    figures['settle_frames'] = settled
    return {'summary': figures, 'frames': [record.as_dict() for record in records]}


def build_parser() -> argparse.ArgumentParser:
    """The command line of ``oglc-world-bench``."""
    parser = argparse.ArgumentParser(prog='oglc-world-bench', description=(__doc__ or '').split('\n\n')[0])
    parser.add_argument('--tiles', type=int, nargs='+', default=[1, 2, 3, 4], metavar='SIDE', help='the side of the square window of tiles around the camera, one run for each: 1 2 3 4 is 1, 4, 9 and 16 tiles')
    parser.add_argument('--edge', type=float, default=128.0, help='the width of a tile in metres')
    parser.add_argument('--levels', type=int, choices=(1, 2), default=1, help='levels of detail each tile is built at')
    parser.add_argument('--speed', type=float, default=15.0, help='the walk\'s pace in metres a second')
    parser.add_argument('--seconds', type=float, default=20.0, help='the walk\'s length')
    parser.add_argument('--size', default='1280x720', metavar='WxH', help='the window size')
    parser.add_argument('--render-scale', type=float, default=1.0, help='the share of the window a frame is drawn at (under 1 turns temporal upscaling on)')
    parser.add_argument('--no-rays', action='store_true', help='draw with shadow maps and no traced shadows, reflections or occlusion')
    parser.add_argument('--workers', type=int, default=2, help='the threads that make tiles')
    parser.add_argument('--processes', type=int, default=0, help='child processes that make tiles in place of the threads')
    parser.add_argument('--max-uploads', type=int, default=4, help='the tiles one streaming tick adopts into the scene')
    parser.add_argument('--software', action='store_true', help='draw on the software rasteriser')
    parser.add_argument('--json', metavar='PATH', help='write every run, frames included, to this file')
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the walk once for each window size asked for and print a table of the figures."""
    options = build_parser().parse_args(argv)
    width, height = (int(part) for part in options.size.lower().split('x'))
    runs = []
    print('%6s %8s %8s %8s %8s %8s %8s %9s %9s %8s %8s %7s %s' % ('tiles', 'med ms', 'p99 ms', 'worst', 'cpu med', 'gpu med', 'gpu p99', 'tris', 'traced', 'MB', 'AS MB', 'spikes', 'arrived'))
    for side in options.tiles:
        config = WalkConfig(tiles=side, edge=options.edge, levels=options.levels, speed=options.speed, seconds=options.seconds, size=(width, height),
                            render_scale=options.render_scale, rays=not options.no_rays, workers=options.workers, processes=options.processes,
                            max_uploads=options.max_uploads, software=options.software)
        result = run(config, say=lambda line: print(line, file=sys.stderr))
        figures = result['summary']
        runs.append(result)
        print('%6d %8.2f %8.2f %8.2f %8.2f %8.2f %8.2f %9d %9d %8.0f %8.0f %7d %d' % (
            side * side, figures['median_ms'], figures['p99_ms'], figures['worst_ms'], figures['record_median_ms'], figures['gpu_median_ms'], figures['gpu_p99_ms'],
            figures['triangles_median'], figures['traced_median'], figures['memory_mb'], figures['structures_mb'], figures['spikes'], figures['tiles_arrived']))
    if options.json:
        atomicfiles.write_text(options.json, json.dumps(runs))
    return 0


if __name__ == '__main__':
    sys.exit(main())
