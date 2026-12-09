"""Makes the figures of the rendering guide: a picture of each intermediate target of a Vulkan frame, and with-and-without sheets.

    python scripts/frame_figures.py docs/images/frame [--only JOB ...] [--size 1280x720] [--detail 0.5] [--software]

Each job opens one context on the showcase scene it names, draws frames until the context wants no more (a settled still), and writes
JPEGs into the output directory: one picture of every target ``OpenGLContext.passes.webgpudebug`` names (``<target>.jpg``, with its legend
in ``legends.json``) and, for a comparison, a sheet of the same camera under several options (``compare-<topic>.jpg``), the 2x crop of the
region that changes (``-crop``) and the amplified difference of each panel from the first (``-diff``).  The jobs are:

``hero``     the showcase hero: every target but the bounce light's, and the sheets for shadows, reflections, occlusion, fog, weather,
             bloom, temporal anti-aliasing and the lights
``sampled``  the sampled shadows before and after their filter
``bridge``   the bridge underpass: the bounce light's targets and sheets, and the canal's water and reflections
``underpass`` the occlusion under the bridge's deck
``lab``      the lighting lab's polished floor and metal spheres: the reflections and the occlusion
``garden``   the garden: the foliage rays
``glass``    overlapping translucent panes with and without order-independent transparency
``motion``   a box sliding over a floor, for the motion target
``plots``    the NumPy figures of the animation chapter

The device is the GPU unless ``--software`` is given; a GPU run waits for the benchmark lock ``/tmp/gpu.lock`` and holds it while a context is open.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import sys
from collections.abc import Iterator, Sequence
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw

from OpenGLContext import atomicfiles

LOCK = '/tmp/gpu.lock'
#: The widest a figure is written, and the JPEG quality.
WIDTH = 640
QUALITY = 80
#: Frames a settled still may take.
LIMIT = 900


_held = [0]


@contextlib.contextmanager
def gpu_lock(software: bool) -> Iterator[None]:
    """The benchmark lock, held for the body; a software run takes none, and a body inside another holds the one lock."""
    if software or _held[0]:
        _held[0] += 1
        try:
            yield
        finally:
            _held[0] -= 1
        return
    with open(LOCK, 'a') as handle:
        print('waiting for %s' % LOCK, flush=True)
        fcntl.flock(handle, fcntl.LOCK_EX)
        _held[0] += 1
        print('holding %s' % LOCK, flush=True)
        try:
            yield
        finally:
            _held[0] -= 1
            fcntl.flock(handle, fcntl.LOCK_UN)


def to_image(pixels: np.ndarray) -> Image.Image:
    return Image.fromarray(np.ascontiguousarray(pixels[..., :3]), 'RGB')


def fit(image: Image.Image, width: int = WIDTH) -> Image.Image:
    """``image`` at ``width`` pixels across: enlarged by whole steps with the nearest texel, reduced by an area filter."""
    if image.width == width:
        return image
    if image.width < width:
        step = max(1, min(round(width / image.width), 1200 // image.height))
        return image.resize((image.width * step, image.height * step), Image.Resampling.NEAREST)
    return image.resize((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS)


class Output:
    """The directory the figures are written to, and what is written of them."""

    def __init__(self, path: str) -> None:
        self.path = path
        os.makedirs(path, exist_ok=True)
        self.legends_path = os.path.join(path, 'legends.json')
        self.legends: dict[str, str] = {}
        if os.path.exists(self.legends_path):
            with open(self.legends_path) as handle:
                self.legends = json.load(handle)

    def save(self, name: str, image: Image.Image, width: int = WIDTH) -> None:
        image = fit(image.convert('RGB'), width)
        image.save(os.path.join(self.path, name + '.jpg'), quality=QUALITY, optimize=True)
        print('wrote %s.jpg %dx%d' % (name, image.width, image.height), flush=True)

    def legend(self, name: str, text: str) -> None:
        self.legends[name] = text
        with atomicfiles.staged_file(self.legends_path, 'w') as handle:
            json.dump(dict(sorted(self.legends.items())), handle, indent=1)

    def sheet(self, topic: str, panels: Sequence[tuple[str, Image.Image]], crop: Optional[tuple[float, float, float, float]] = None,
              columns: int = 2, gain: float = 4.0, base: int = 0) -> None:
        """``compare-<topic>``: the panels side by side, their crops of ``crop`` (x, y, width, height of the first panel) and their differences from the first.

        The panels are kept as PNG in ``_panels/<topic>`` so :meth:`recompose` can lay the sheets out again with no device.
        """
        folder = os.path.join(self.path, '_panels', topic)
        os.makedirs(folder, exist_ok=True)
        for number, (_label, image) in enumerate(panels):
            image.convert('RGB').save(os.path.join(folder, '%d.png' % number))
        with atomicfiles.staged_file(os.path.join(folder, 'meta.json'), 'w') as handle:
            json.dump({'labels': [label for label, _image in panels], 'crop': crop, 'columns': columns, 'gain': gain, 'base': base}, handle)
        self.compose(topic, panels, crop, columns, gain, base)

    def recompose(self) -> None:
        """Every sheet again from the panels kept by :meth:`sheet`."""
        root = os.path.join(self.path, '_panels')
        for topic in sorted(os.listdir(root)) if os.path.isdir(root) else []:
            with open(os.path.join(root, topic, 'meta.json')) as handle:
                meta = json.load(handle)
            panels = [(label, Image.open(os.path.join(root, topic, '%d.png' % number)).convert('RGB')) for number, label in enumerate(meta['labels'])]
            self.compose(topic, panels, tuple(meta['crop']) if meta['crop'] else None, meta['columns'], meta['gain'], meta.get('base', 0))

    def compose(self, topic: str, panels: Sequence[tuple[str, Image.Image]], crop: Optional[tuple[float, float, float, float]], columns: int, gain: float,
                base: int = 0) -> None:
        if len(panels) == 3:
            columns = 3     # three panels are one row, each narrower, rather than two rows with a hole
        sheet = labelled(panels, columns, width=480 if columns == 3 else 640)
        self.save('compare-' + topic, sheet, width=sheet.width)
        if crop is not None:
            width, height = panels[0][1].size
            x, y, w, h = (round(crop[0] * width), round(crop[1] * height), round(crop[2] * width), round(crop[3] * height))
            cut = [(label, image.resize(panels[0][1].size, Image.Resampling.LANCZOS).crop((x, y, x + w, y + h))) for label, image in panels]
            sheet = labelled([(label, im.resize((w * 2, h * 2), Image.Resampling.NEAREST)) for label, im in cut], columns, width=480 if columns == 3 else 640)
            self.save('compare-%s-crop' % topic, sheet, width=sheet.width)
        reference = np.asarray(panels[base][1].convert('RGB'), dtype=np.float32)
        differences = []
        for number, (label, image) in enumerate(panels):
            if number == base:
                continue
            other = np.asarray(image.resize(panels[base][1].size, Image.Resampling.LANCZOS).convert('RGB'), dtype=np.float32)
            levels = np.abs(other - reference).max(axis=-1)
            shown = np.clip(levels * gain, 0.0, 255.0).astype(np.uint8)
            differences.append(('%s minus %s, x%g' % (label, panels[base][0], gain), Image.fromarray(shown, 'L').convert('RGB')))
        if differences:
            sheet = labelled(differences, min(columns, len(differences)), width=480 if columns == 3 else 640)
            self.save('compare-%s-diff' % topic, sheet, width=sheet.width)


def labelled(panels: Sequence[tuple[str, Image.Image]], columns: int, width: int = 640) -> Image.Image:
    """The panels in rows of ``columns``, each at ``width`` pixels across under a line of its label."""
    shown = []
    for label, image in panels:
        image = image.convert('RGB')
        image = image.resize((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS)
        banner = Image.new('RGB', (width, 18), (24, 24, 24))
        ImageDraw.Draw(banner).text((5, 3), label, fill=(235, 235, 235))
        cell = Image.new('RGB', (width, image.height + 18))
        cell.paste(banner, (0, 0))
        cell.paste(image, (0, 18))
        shown.append(cell)
    rows = [shown[at:at + columns] for at in range(0, len(shown), columns)]
    sheet = Image.new('RGB', (width * min(columns, len(shown)) + 4 * (min(columns, len(shown)) - 1), sum(max(c.height for c in row) + 4 for row in rows)), (255, 255, 255))
    top = 0
    for row in rows:
        for number, cell in enumerate(row):
            sheet.paste(cell, (number * (width + 4), top))
        top += max(c.height for c in row) + 4
    return sheet


class Rig:
    """A context drawing a showcase scene, with the options changed between stills."""

    def __init__(self, context: Any) -> None:
        self.context = context

    def set(self, **fields: Any) -> None:
        for name, value in fields.items():
            setattr(self.context.contextDefinition, name, value)

    def draw(self, frames: int = 1) -> np.ndarray:
        from OpenGLContext.testing.scenes import drawn_image  # noqa: PLC0415 kept with its use
        image = None
        for _ in range(frames):
            image = drawn_image(self.context)
        assert image is not None
        return np.asarray(image)

    def settle(self, minimum: int = 3) -> Image.Image:
        """Frames until the context wants no more, and the last."""
        image = self.draw(minimum)
        for _ in range(LIMIT):
            wanted = self.context.framesToConverge() + self.context.shapesPreparing()
            if not wanted:
                break
            image = self.draw()
        else:
            print('the context still wanted frames after %d' % LIMIT, flush=True)
        return to_image(image)

    def targets(self, out: Output, only: Optional[Sequence[str]] = None, exposure: float = 1.0, suffix: str = '') -> None:
        """Every target the last frame left, written as ``<name>.jpg`` with its legend."""
        from OpenGLContext.passes import webgpudebug  # noqa: PLC0415 kept with its use
        for name in webgpudebug.names(self.context):
            if only is not None and not any(name.startswith(prefix) for prefix in only):
                continue
            try:
                picture, legend = webgpudebug.picture(self.context, name, exposure=exposure)
            except (ValueError, KeyError) as error:
                print('no picture of %s: %s' % (name, error), flush=True)
                continue
            out.save(name + suffix, to_image(picture))
            out.legend(name + suffix, legend)


@contextlib.contextmanager
def rig(scene: Any, fields: dict[str, Any], size: tuple[int, int], software: bool, environment: Optional[dict[str, str]] = None,
        frozen: bool = True) -> Iterator[Rig]:
    from OpenGLContext.testing.scenes import scene_context  # noqa: PLC0415 kept with its use
    settings = {'OPENGLCONTEXT_DEBUG_TARGETS': '1'}
    settings.update(environment or {})
    from OpenGLContext.events import systemtime  # noqa: PLC0415 kept with its use

    with gpu_lock(software), scene_context(scene.children, size=size, api='vulkan', software=software, environment=settings, **fields) as context:
        if hasattr(scene, 'start'):
            scene.start(context)
        # The clock stands still so that what differs between two stills is the option and not the rain, the waves and the sway.
        held = systemtime.systemTime()
        previous = systemtime.setTimeSource(lambda: held) if frozen else systemtime.timeSource()
        try:
            yield Rig(context)
        finally:
            systemtime.setTimeSource(previous)


def showcase_fields(module: Any, args: Sequence[str]) -> dict[str, Any]:
    fields: dict[str, Any] = module.definition_fields(module.arguments(list(args)))
    fields.pop('api', None)
    fields.pop('windowsystem', None)
    return fields


# -- the jobs ----------------------------------------------------------------------------------------------------------------------


def job_hero(out: Output, options: argparse.Namespace) -> None:
    from OpenGLContext.bin.showcase import main as showcase_main  # noqa: PLC0415 kept with its use
    from OpenGLContext.bin.showcase.scene import Showcase  # noqa: PLC0415 kept with its use

    scene = Showcase(detail=options.detail, towers=options.towers)
    scene.children[1] = Showcase.viewpoint('hero', options.at)
    fields = showcase_fields(showcase_main, ['--taa', 'taau', '--render-scale', '0.5'])
    with rig(scene, fields, options.size, options.software) as r:
        final = r.settle()
        out.save('hero', final)
        r.targets(out)
        out.save('lights-tile-counts', tile_counts(r, final))
        # shadows
        panels = []
        for label, change in (('no shadows (shadows off)', dict(shadows=False)), ('shadow maps (rayTracedShadows off)', dict(rayTracedShadows=False)),
                              ('traced shadows (rayTracedShadows on)', dict(rayTracedShadows=True, shadows=True))):
            r.set(**change)
            panels.append((label, r.settle()))
        r.set(shadows=True, rayTracedShadows=True)
        out.sheet('shadows', panels, crop=options.crops['shadows'])
        # reflections
        panels = []
        for label, change in (('environment only', dict(rayTracedReflections=False, screenSpaceReflections=False)),
                              ('screen-space (screenSpaceReflections)', dict(rayTracedReflections=False, screenSpaceReflections=True)),
                              ('traced (rayTracedReflections)', dict(rayTracedReflections=True, screenSpaceReflections=False))):
            r.set(**change)
            panels.append((label, r.settle()))
        out.sheet('reflections', panels, crop=options.crops['reflections'])
        # occlusion
        panels = []
        occlusions: list[tuple[str, dict[str, Any]]] = [('no occlusion', dict(ambientOcclusion='off', rayTracedOcclusion=False)),
                              ('GTAO (ambientOcclusion=gtao)', dict(ambientOcclusion='gtao', rayTracedOcclusion=False)),
                              ('traced (rayTracedOcclusion)', dict(ambientOcclusion='gtao', rayTracedOcclusion=True))]
        for label, change in occlusions:
            r.set(**change)
            panels.append((label, r.settle()))
        out.sheet('occlusion', panels, crop=options.crops['occlusion'])
        # fog, bloom, weather
        for topic, field, crop in (('fog', 'volumetricFog', 'fog'), ('bloom', 'bloom', 'bloom'), ('weather', 'weather', 'weather')):
            panels = []
            for state in (False, True):
                r.set(**{field: state})
                panels.append(('%s=%s' % (field, 'on' if state else 'off'), r.settle()))
            out.sheet(topic, panels, crop=options.crops[crop], columns=2)
        # lights
        panels = []
        for value in (0, 24):
            r.set(sampleLightsFrom=value)
            panels.append(('sampleLightsFrom=%d' % value if value else 'sampleLightsFrom=0 (every light in full)', r.settle()))
        r.set(sampleLightsFrom=24)
        out.sheet('light-selection', panels, crop=options.crops['lights'], columns=2)
        # temporal
        panels = []
        r.set(temporalAA='off')
        panels.append(('temporalAA=off', r.settle()))
        r.set(temporalAA='taa', renderScale=1.0)
        panels.append(('taa, renderScale=1.0', r.settle()))
        r.set(temporalAA='taau', renderScale=0.5)
        panels.append(('taau, renderScale=0.5', r.settle()))
        out.sheet('taa', panels + [bilinear_panel(scene, fields, options)], crop=options.crops['taa'], columns=2)
        # frames after the history was cleared
        r.set(temporalAA='off')
        r.draw(2)
        r.set(temporalAA='taau', renderScale=0.5)
        settle_panels = []
        frames = 0
        for count in (1, 4, 16, 32):
            r.draw(count - frames)
            frames = count
            settle_panels.append(('%d frames after the history was cleared' % count, to_image(r.draw(1))))
            frames += 1
        out.sheet('taa-settle', settle_panels, crop=options.crops['taa'], columns=2)


def bilinear_panel(scene: Any, fields: dict[str, Any], options: argparse.Namespace) -> tuple[str, Image.Image]:
    """The frame drawn at half the window's size with no temporal anti-aliasing, enlarged by a bilinear filter."""
    half = (options.size[0] // 2, options.size[1] // 2)
    small = dict(fields, temporalAA='off', renderScale=1.0)
    with rig(scene, small, half, options.software) as r:
        image = r.settle()
    return 'bilinear upscale of a half-size frame', image.resize(options.size, Image.Resampling.BILINEAR)


def tile_counts(r: Rig, final: Image.Image) -> Image.Image:
    """The final frame with each 32 by 32 pixel tile tinted by the lights it lists."""
    from OpenGLContext.passes import webgpudebug  # noqa: PLC0415 kept with its use
    counts = webgpudebug.light_counts(r.context)
    if counts is None:
        return final
    tile = 32
    # the lit frame is drawn at the render size; the tiles are in its pixels
    scale = final.width / (counts.shape[1] * tile)
    unit = counts.astype(np.float64) / max(float(counts.max()), 1.0)
    ramp = np.stack([unit, 0.6 * (1.0 - np.abs(unit - 0.5) * 2.0), 1.0 - unit], axis=-1)
    colours = Image.fromarray((ramp * 255).astype(np.uint8), 'RGB').resize((round(counts.shape[1] * tile * scale), round(counts.shape[0] * tile * scale)), Image.Resampling.NEAREST)
    base = final.convert('RGB')
    colours = colours.crop((0, 0, base.width, base.height))
    return Image.blend(base, colours.resize(base.size), 0.45)


def job_reference(out: Output, options: argparse.Namespace) -> None:
    """The reference of the temporal sheet: the frame drawn at twice the window's size and averaged down, put among the panels ``hero`` kept."""
    from OpenGLContext.bin.showcase import main as showcase_main  # noqa: PLC0415 kept with its use
    from OpenGLContext.bin.showcase.scene import Showcase  # noqa: PLC0415 kept with its use

    scene = Showcase(detail=options.detail, towers=options.towers)
    scene.children[1] = Showcase.viewpoint('hero', options.at)
    fields = dict(showcase_fields(showcase_main, ['--taa', 'off']), temporalAA='off', renderScale=1.0)
    with rig(scene, fields, (options.size[0] * 2, options.size[1] * 2), options.software) as r:
        large = r.settle()
    reference = large.resize(options.size, Image.Resampling.LANCZOS)
    folder = os.path.join(out.path, '_panels', 'taa')
    with open(os.path.join(folder, 'meta.json')) as handle:
        meta = json.load(handle)
    panels = [(label, Image.open(os.path.join(folder, '%d.png' % number)).convert('RGB')) for number, label in enumerate(meta['labels'])]
    panels = [panel for panel in panels if not panel[0].startswith('reference')]
    panels.insert(3, ('reference: drawn at twice the size and averaged down', reference))
    out.sheet('taa', panels, crop=tuple(meta['crop']) if meta['crop'] else None, columns=2, base=3)


def job_sampled(out: Output, options: argparse.Namespace) -> None:
    from OpenGLContext.bin.showcase import main as showcase_main  # noqa: PLC0415 kept with its use
    from OpenGLContext.bin.showcase.scene import Showcase  # noqa: PLC0415 kept with its use
    from OpenGLContext.passes import webgpudebug, webgpurayshadows  # noqa: PLC0415 kept with its use

    panels = []
    cases: list[tuple[str, Any]] = [('raw samples, one ray for each 2 by 2 pixels', ()), ('after four filter steps (1, 2, 4, 8)', webgpurayshadows.FILTER_STEPS)]
    for label, steps in cases:
        scene = Showcase(detail=options.detail, towers=options.towers)
        scene.children[1] = Showcase.viewpoint('hero', options.at)
        fields = showcase_fields(showcase_main, ['--taa', 'taau', '--render-scale', '0.5'])
        saved = webgpurayshadows.FILTER_STEPS
        webgpurayshadows.FILTER_STEPS = steps
        try:
            with rig(scene, fields, options.size, options.software) as r:
                r.settle()
                picture, _legend = webgpudebug.picture(r.context, 'sampled-shadows.filtered')
        finally:
            webgpurayshadows.FILTER_STEPS = saved
        panels.append((label, to_image(picture)))
    out.sheet('sampled-shadows', panels, crop=options.crops['sampled'], columns=2)


def job_bridge(out: Output, options: argparse.Namespace) -> None:
    from OpenGLContext.bin.showcase import bridge_main  # noqa: PLC0415 kept with its use
    from OpenGLContext.bin.showcase.bridge import Bridge  # noqa: PLC0415 kept with its use

    scene = Bridge(options.detail, towers=options.towers)
    scene.children[1] = Bridge.viewpoint('underpass', options.bridge_at)
    fields = showcase_fields(bridge_main, ['--taa', 'taau', '--render-scale', '0.5'])
    with rig(scene, fields, options.size, options.software) as r:
        traced = r.settle()
        out.save('bridge', traced)
        r.targets(out, only=('ray-gi.',))
        panels = []
        r.set(rayTracedGI=False, screenSpaceGI=False)
        panels.append(('no bounce light (flat ambient)', r.settle()))
        r.set(screenSpaceGI=True)
        panels.append(('screen-space (screenSpaceGI)', r.settle()))
        r.targets(out, only=('gi.',))
        r.set(screenSpaceGI=False, rayTracedGI=True)
        panels.append(('traced (rayTracedGI)', r.settle()))
        out.sheet('gi', panels, crop=options.crops['gi'])
        # the cache gathers over frames
        r.set(rayTracedGI=False)
        r.draw(2)
        r.set(rayTracedGI=True)
        shots = []
        frames = 0
        for count in (1, 24, 400):
            r.draw(count - frames)
            frames = count
            shots.append(('%d frames of gathering' % count, to_image(r.draw(1))))
            frames += 1
        out.sheet('gi-settling', shots, crop=options.crops['gi'])
        # against the reference path trace
        r.set(rayTracedGIReference=16, rayTracedGIRays=4, rayTracedGIRange=1000.0)
        reference = r.settle()
        out.sheet('gi-reference', [('traced with the cache (default)', traced), ('reference path trace, 16 hits, 4 rays', reference)], crop=options.crops['gi'], columns=2)
        r.set(rayTracedGIReference=0, rayTracedGIRays=1, rayTracedGIRange=60.0)


def job_canal(out: Output, options: argparse.Namespace) -> None:
    """The bridge scene's canal: the water traced or not, and the reflections of the quay in it."""
    from OpenGLContext.bin.showcase import bridge_main  # noqa: PLC0415 kept with its use
    from OpenGLContext.bin.showcase.bridge import Bridge  # noqa: PLC0415 kept with its use

    scene = Bridge(options.detail, towers=options.towers)
    fields = showcase_fields(bridge_main, ['--taa', 'taau', '--render-scale', '0.5'])
    scene.children[1] = Bridge.viewpoint('canal', 4.0)
    with rig(scene, fields, options.size, options.software) as r:
        panels = []
        for state in (False, True):
            r.set(rayTracedWater=state)
            panels.append(('rayTracedWater=%s' % ('on' if state else 'off'), r.settle()))
        out.sheet('water', panels, crop=options.crops['water'], columns=2)


def job_lab(out: Output, options: argparse.Namespace) -> None:
    """The lighting lab's hall: a polished floor and metal spheres, which show reflections and occlusion plainly."""
    from OpenGLContext.bin.lighting_lab import LightingLab  # noqa: PLC0415 kept with its use

    class Scene:
        children = LightingLab().children

    fields: dict[str, Any] = dict(temporalAA='taau', renderScale=0.5, rayTracedShadows=True, rayTracedReflections=False, rayTracedOcclusion=False,
                                  screenSpaceReflections=False, ambientOcclusion='off')
    with rig(Scene, fields, options.size, options.software) as r:
        panels = []
        reflections: list[tuple[str, dict[str, Any]]] = [
            ('environment only', dict(rayTracedReflections=False, screenSpaceReflections=False)),
            ('screen-space (screenSpaceReflections)', dict(rayTracedReflections=False, screenSpaceReflections=True)),
            ('traced (rayTracedReflections)', dict(rayTracedReflections=True, screenSpaceReflections=False))]
        for label, change in reflections:
            r.set(**change)
            panels.append((label, r.settle()))
        out.sheet('reflections-lab', panels, crop=options.crops['lab'])
        r.set(rayTracedReflections=False, screenSpaceReflections=False)
        panels = []
        occlusions: list[tuple[str, dict[str, Any]]] = [
            ('no occlusion', dict(ambientOcclusion='off', rayTracedOcclusion=False)),
            ('GTAO (ambientOcclusion=gtao)', dict(ambientOcclusion='gtao', rayTracedOcclusion=False)),
            ('traced (rayTracedOcclusion)', dict(ambientOcclusion='gtao', rayTracedOcclusion=True))]
        for label, change in occlusions:
            r.set(**change)
            panels.append((label, r.settle()))
        out.sheet('occlusion-lab', panels, crop=options.crops['lab'])


def job_underpass(out: Output, options: argparse.Namespace) -> None:
    """The occlusion under the bridge, where the deck shuts out most of the sky."""
    from OpenGLContext.bin.showcase import bridge_main  # noqa: PLC0415 kept with its use
    from OpenGLContext.bin.showcase.bridge import Bridge  # noqa: PLC0415 kept with its use

    scene = Bridge(options.detail, towers=options.towers)
    scene.children[1] = Bridge.viewpoint('underpass', options.bridge_at)
    fields = showcase_fields(bridge_main, ['--taa', 'taau', '--render-scale', '0.5', '--no-gi'])
    with rig(scene, fields, options.size, options.software) as r:
        occlusions: list[tuple[str, dict[str, Any]]] = [
            ('no occlusion', dict(ambientOcclusion='off', rayTracedOcclusion=False)),
            ('GTAO (ambientOcclusion=gtao)', dict(ambientOcclusion='gtao', rayTracedOcclusion=False)),
            ('traced (rayTracedOcclusion)', dict(ambientOcclusion='gtao', rayTracedOcclusion=True))]
        panels = []
        for label, change in occlusions:
            r.set(**change)
            panels.append((label, r.settle()))
        out.sheet('occlusion-underpass', panels, crop=options.crops['gi'])


def job_garden(out: Output, options: argparse.Namespace) -> None:
    from OpenGLContext.bin.showcase import garden_main  # noqa: PLC0415 kept with its use
    from OpenGLContext.bin.showcase.garden import Garden  # noqa: PLC0415 kept with its use

    panels = []
    for mode in ('off', 'thinned', 'exact'):
        scene = Garden(options.detail)
        scene.children[1] = Garden.viewpoint('garden_walk', options.garden_at)
        fields = showcase_fields(garden_main, ['--taa', 'taau', '--render-scale', '0.5', '--no-gi'])
        with rig(scene, fields, options.size, options.software, {'OPENGLCONTEXT_RAY_ALPHA': mode}) as r:
            panels.append(('OPENGLCONTEXT_RAY_ALPHA=%s' % mode, r.settle()))
    out.sheet('foliage-rays', panels, crop=options.crops['foliage'])


def job_glass(out: Output, options: argparse.Namespace) -> None:
    import math  # noqa: PLC0415 kept with its use

    from OpenGLContext.scenegraph.basenodes import (  # noqa: PLC0415 kept with its use
        Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint,
    )
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: PLC0415 kept with its use

    def pane(at: tuple[float, float, float], colour: tuple[float, float, float], alpha: float) -> Any:
        material = Appearance(material=PhysicalMaterial(baseColor=colour, transparency=1.0 - alpha, metallic=0.0, roughness=0.4))
        return Transform(translation=at, children=[Shape(geometry=Box(size=(1.6, 1.6, 0.06)), appearance=material)])

    floor = Appearance(material=PhysicalMaterial(baseColor=(0.55, 0.55, 0.5), metallic=0.0, roughness=0.9))

    class Scene:
        children = [
            Viewpoint(position=(0.0, 1.2, 5.0), orientation=(1.0, 0.0, 0.0, -math.radians(8)), fieldOfView=0.7),
            NavigationInfo(headlight=False),
            DirectionalLight(direction=(-0.4, -1.0, -0.6), intensity=3.0),
            Transform(translation=(0.0, -0.05, 0.0), children=[Shape(geometry=Box(size=(10.0, 0.1, 10.0)), appearance=floor)]),
            pane((-0.6, 0.9, 0.0), (0.9, 0.2, 0.2), 0.45), pane((0.0, 0.9, 0.5), (0.2, 0.7, 0.2), 0.45), pane((0.6, 0.9, 1.0), (0.2, 0.3, 0.9), 0.45),
        ]

    panels = []
    for state in (False, True):
        fields: dict[str, Any] = dict(orderIndependentTransparency=state, temporalAA='taau', renderScale=0.5, bloom=False)
        with rig(Scene, fields, options.size, options.software) as r:
            panels.append(('orderIndependentTransparency=%s' % ('on' if state else 'off'), r.settle()))
            if state:
                r.targets(out, only=('oit.',))
    out.sheet('transparency', panels, crop=options.crops['glass'], columns=2)


def job_motion(out: Output, options: argparse.Namespace) -> None:
    """A box sliding over a floor, for the motion pass: the shift of the box's pixels since the frame before."""
    import math  # noqa: PLC0415 kept with its use

    from OpenGLContext.scenegraph.basenodes import (  # noqa: PLC0415 kept with its use
        Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint,
    )
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: PLC0415 kept with its use

    paint = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.45, 0.2), metallic=0.0, roughness=0.5))
    floor = Appearance(material=PhysicalMaterial(baseColor=(0.55, 0.55, 0.5), metallic=0.0, roughness=0.9))
    mover = Transform(translation=(-1.5, 0.5, 0.0), children=[Shape(geometry=Box(size=(1.0, 1.0, 1.0)), appearance=paint)])

    class Scene:
        children = [
            Viewpoint(position=(0.0, 1.6, 5.0), orientation=(1.0, 0.0, 0.0, -math.radians(8)), fieldOfView=0.7),
            NavigationInfo(headlight=False),
            DirectionalLight(direction=(-0.4, -1.0, -0.6), intensity=3.0),
            Transform(translation=(0.0, -0.05, 0.0), children=[Shape(geometry=Box(size=(10.0, 0.1, 10.0)), appearance=floor)]),
            Transform(translation=(1.2, 0.5, -1.0), children=[Shape(geometry=Box(size=(1.0, 1.0, 1.0)), appearance=floor)]),
            mover,
        ]

    with rig(Scene, dict(temporalAA='taau', renderScale=0.5, bloom=False, rayTracedShadows=True), options.size, options.software) as r:
        r.settle()
        for frame in range(4):
            mover.translation = (-1.5 + 0.12 * frame, 0.5, 0.0)
            r.draw(1)
        r.targets(out, only=('motion',))
    # the showcase's own people and traffic, on the clock that moves them
    from OpenGLContext.bin.showcase import main as showcase_main  # noqa: PLC0415 kept with its use
    from OpenGLContext.bin.showcase.scene import Showcase  # noqa: PLC0415 kept with its use

    showcase = Showcase(detail=options.detail, towers=options.towers)
    showcase.children[1] = Showcase.viewpoint('hero', options.at)
    fields = showcase_fields(showcase_main, ['--taa', 'taau', '--render-scale', '0.5'])
    with rig(showcase, fields, options.size, options.software, frozen=False) as r:
        r.settle()
        r.draw(8)
        r.targets(out, only=('motion',), suffix='-hero')


def job_plots(out: Output, options: argparse.Namespace) -> None:
    """The NumPy figures of the animation chapter, drawn with Pillow from the chapter's examples."""
    import importlib.util  # noqa: PLC0415 kept with its use

    def load(name: str) -> Any:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'docs', 'guide', 'examples', name + '.py')
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    animation_cull, animation_dualquat = load('animation_cull'), load('animation_dualquat')
    out.save('compare-skinning', skinning_plot(animation_dualquat))
    out.save('animation-cull-map', cull_plot(animation_cull))


def skinning_plot(module: Any) -> Image.Image:
    """A tube at rest and twisted 180 degrees by linear blend skinning and by dual quaternions, seen from the side."""
    points, weight = module.tube()
    rotation = module.twist_rotation(np.pi)
    panels = [('at rest', side_view(points)), ('linear blend, 180 degree twist', side_view(module.linear_skin(points, weight, rotation))),
              ('dual quaternion, 180 degree twist', side_view(module.dual_quaternion_skin(points, weight, rotation)))]
    return labelled(panels, 3, width=420)


def side_view(points: np.ndarray, size: int = 420) -> Image.Image:
    """The points of a tube along y, drawn as x across and y up."""
    image = Image.new('RGB', (size, size), (250, 250, 250))
    draw = ImageDraw.Draw(image)
    extent = 1.3
    for x, y, _z in points:
        px, py = x / extent * size / 2 + size / 2, size / 2 - y / extent * size / 2
        draw.ellipse((px - 2, py - 2, px + 2, py + 2), fill=(40, 90, 170))
    return image


def cull_plot(module: Any) -> Image.Image:
    """The instances of the culling example from above, those the cull keeps drawn in colour; the eye is the bar at the middle."""
    import math  # noqa: PLC0415 kept with its use

    staged = module.rows(30_000)
    view = module.look_matrix((0.0, 2.0, 0.0), 0.0)
    cull = module.Cull(module.planes_of(view @ module.perspective(math.radians(70.0), 16.0 / 9.0, 0.1, 600.0)), (3.0, 12.0, 0.0))
    keep = module.cull_vectorised(staged, cull)
    size = 640
    image = Image.new('RGB', (size, size), (250, 250, 250))
    draw = ImageDraw.Draw(image)
    for row, kept in zip(staged, keep, strict=True):
        x, z = row[0] / 1000.0 * size / 2 + size / 2, row[2] / 1000.0 * size / 2 + size / 2
        draw.ellipse((x - 1.2, z - 1.2, x + 1.2, z + 1.2), fill=(30, 120, 220) if kept else (205, 205, 205))
    draw.rectangle((size / 2 - 6, size / 2 - 2, size / 2 + 6, size / 2 + 2), fill=(200, 40, 40))
    return image


JOBS = {'hero': job_hero, 'reference': job_reference, 'sampled': job_sampled, 'bridge': job_bridge, 'canal': job_canal, 'lab': job_lab, 'underpass': job_underpass, 'garden': job_garden, 'glass': job_glass, 'motion': job_motion, 'plots': job_plots}

#: The regions (x, y, width, height as fractions of the frame) the sheets crop, set by looking at the stills.
CROPS: dict[str, tuple[float, float, float, float]] = {
    'shadows': (0.68, 0.66, 0.28, 0.28), 'sampled': (0.20, 0.40, 0.25, 0.25), 'reflections': (0.35, 0.62, 0.25, 0.25), 'occlusion': (0.28, 0.45, 0.25, 0.25),
    'fog': (0.30, 0.08, 0.25, 0.25), 'bloom': (0.0, 0.40, 0.25, 0.25), 'weather': (0.30, 0.62, 0.25, 0.25), 'lights': (0.30, 0.50, 0.25, 0.25),
    'taa': (0.05, 0.20, 0.25, 0.25), 'gi': (0.30, 0.0, 0.25, 0.25), 'water': (0.45, 0.55, 0.25, 0.25), 'foliage': (0.30, 0.20, 0.25, 0.25),
    'glass': (0.35, 0.25, 0.30, 0.30), 'lab': (0.25, 0.45, 0.30, 0.30),
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or '').split('\n\n')[0])
    parser.add_argument('output', help='the directory the figures are written to')
    parser.add_argument('--only', action='append', choices=sorted(JOBS), default=[], help='run these jobs (default: all)')
    parser.add_argument('--size', default='1280x720', metavar='WxH', help='the output size of a still')
    parser.add_argument('--detail', type=float, default=0.5, help='the scale of the scenes\' generated maps')
    parser.add_argument('--towers', type=int, default=6, help='the towers of the skyline')
    parser.add_argument('--at', type=float, default=2.0, help='the second of the hero path the still is taken at')
    parser.add_argument('--bridge-at', type=float, default=6.0, help='the second of the underpass path')
    parser.add_argument('--garden-at', type=float, default=6.0, help='the second of the garden path')
    parser.add_argument('--software', action='store_true', help='draw on the CPU rasteriser, taking no lock')
    parser.add_argument('--hold', action='store_true', help='take the lock once for every job, in place of once for each')
    parser.add_argument('--recompose', action='store_true', help='lay the sheets out again from the panels already written, with no device')
    options = parser.parse_args(argv)
    options.size = tuple(int(part) for part in options.size.lower().split('x'))
    options.crops = CROPS
    out = Output(options.output)
    if options.recompose:
        out.recompose()
        return 0
    names = options.only or list(JOBS)
    # One hold for the whole run where the lock is busy and each job would wait for it again.
    with gpu_lock(options.software) if options.hold else contextlib.nullcontext():
        for name in names:
            print('job %s' % name, flush=True)
            with gpu_lock(options.software) if name != 'plots' else contextlib.nullcontext():
                JOBS[name](out, options)
    return 0


if __name__ == '__main__':
    sys.exit(main())
