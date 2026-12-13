"""Records the passes of a Vulkan frame, catalogues and groups them, and draws a diagram and a table from the recording.

``docs/guide/frame-passes.json`` holds the passes one frame of the showcase hero recorded (``--record``).  :data:`CATALOGUE` says what
each recorded pass is: its name, its group, the resources it reads and writes and the chapter of the rendering guide that describes it.
:func:`svg` draws the groups and their passes with the resources that cross groups as coloured rails, and :func:`table` lists each pass
with what it reads and writes.  A pass the catalogue does not name is an error of :func:`entry_for`, so a pass added to the frame is
described before the diagram can be made again.

    python -m docbuild.framegraph --record docs/guide/frame-passes.json      # draws a small frame on a Vulkan device
    python -m docbuild.framegraph --write                                    # the diagram and the table from the recording
"""
from __future__ import annotations

import argparse
import dataclasses
import html
import json
import os
import sys
from collections.abc import Iterable, Sequence
from typing import Any, Optional

from OpenGLContext import atomicfiles

__all__ = ['CATALOGUE', 'GROUPS', 'RAILS', 'Entry', 'Node', 'collapse', 'entry_for', 'svg', 'table']

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(os.path.dirname(HERE), 'docs')
PASSES = os.path.join(DOCS, 'guide', 'frame-passes.json')
DIAGRAM = os.path.join(DOCS, 'images', 'frame', 'frame-graph.svg')
TABLE = os.path.join(DOCS, 'guide', 'frame-table.txt')

#: The groups of a frame in order: key and the title of the band.
GROUPS: tuple[tuple[str, str], ...] = (
    ('prepare', 'Preparation'),
    ('visibility', 'Visibility'),
    ('shadows', 'Shadows'),
    ('colour', 'Colour and|G-buffer'),
    ('screen', 'Reflections,|bounce light|and occlusion'),
    ('media', 'Fog and water'),
    ('present', 'Resolve, bloom|and display'),
)


@dataclasses.dataclass(frozen=True)
class Entry:
    """What a recorded pass is."""

    #: The name of the pass in the guide.
    id: str
    title: str
    group: str
    #: The chapter of the guide that describes it, as ``guide/<page>``.
    chapter: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    #: The program (``module:entry``) or recorder (``module.function``) names the pass is recorded under.
    names: tuple[str, ...]
    #: Whether a frame of the hero draws the pass (a pass of an option the hero has off is catalogued with the hero's options on).
    note: str = ''


def _e(id: str, title: str, group: str, chapter: str, names: Iterable[str], reads: Iterable[str] = (), writes: Iterable[str] = (), note: str = '') -> Entry:
    return Entry(id, title, group, chapter, tuple(reads), tuple(writes), tuple(names), note)


#: Every pass the device pass records, in the order a frame draws them.  The resources are the names of :data:`RAILS` and ``lit colour``.
CATALOGUE: tuple[Entry, ...] = (
    _e('light-bin', 'Light bin', 'prepare', 'guide/lighting', ['webgpulightbin.run'], ['lights'], ['light lists'], 'compute dispatches of each view'),
    _e('shadow-maps', 'Shadow maps', 'shadows', 'guide/lighting', ['webgpupass.draw_frame:depth'], ['draws'], ['shadow maps'], 'a frame that traces its shadows draws maps for the casters its rays do not meet'),
    _e('mirror-view', 'Mirror view', 'colour', 'guide/reflections', ['webgpupass.encode_mirror_view'], ['draws', 'lights'], ['mirror atlas'], 'one for each mirror drawn this frame'),
    _e('prepass', 'Depth prepass', 'visibility', 'guide/geometry', ['webgpupass.encode_prepass'], ['draws'], ['depth']),
    _e('shadow-mask', 'Shadow mask', 'shadows', 'guide/lighting', ['rt_shadow_mask:mask_compute'], ['depth', 'ray scene', 'lights'], ['shadow terms']),
    _e('light-select', 'Light select', 'shadows', 'guide/lighting', ['webgpulightselect.run'], ['depth', 'light lists'], ['light choices']),
    _e('sampled-shadows', 'Sampled shadows', 'shadows', 'guide/lighting', ['rt_shadow_sampled:sample_compute'], ['depth', 'ray scene', 'light choices'],
       ['shadow terms']),
    _e('shadow-filter', 'Shadow filter', 'shadows', 'guide/lighting', ['rt_shadow_filter:filter_fragment'], ['depth', 'shadow terms'], ['shadow terms']),
    _e('sky', 'Sky', 'colour', 'guide/post', ['pbr_lit:panorama_fragment'], ['environment'], ['lit colour']),
    _e('lit', 'Lit pass', 'colour', 'guide/geometry', ['webgpupass.encode_lit_gbuffer'], ['depth', 'shadow terms', 'light lists', 'ray scene', 'environment'],
       ['lit colour', 'gbuffer']),
    _e('blended', 'Blended surfaces', 'colour', 'guide/media', ['webgpupass.draw_frame:weighted'], ['depth', 'light lists', 'environment'], ['oit targets']),
    _e('oit-compose', 'OIT composite', 'colour', 'guide/media', ['oit:compose_fragment'], ['oit targets'], ['lit colour']),
    _e('rain', 'Rain', 'colour', 'guide/media', ['rain:rain_fragment'], ['depth', 'light lists'], ['lit colour']),
    _e('water', 'Water', 'media', 'guide/media',
       ['webgpuwater.run', 'water:water_trace_compute', 'water_depth:copy_fragment'],
       ['lit colour', 'depth', 'ray scene', 'light lists'], ['lit colour']),
    _e('depth-pyramid', 'Depth pyramid', 'screen', 'guide/reflections', ['hiz:hiz_base', 'hiz:hiz_reduce'], ['depth'], ['pyramid']),
    _e('reflection-trace', 'Reflection trace', 'screen', 'guide/reflections',
       ['rt_reflect:trace_compute', 'rt_reflect:compact_trace_compute', 'rt_reflect:expand_compute', 'ssr_trace:trace_fragment'],
       ['depth', 'gbuffer', 'pyramid', 'history', 'ray scene', 'light lists'], ['reflection samples']),
    _e('reflection-filter', 'Reflection filter', 'screen', 'guide/reflections', ['ssr_resolve:resolve_fragment'], ['depth', 'gbuffer', 'reflection samples'],
       ['reflections']),
    _e('reflection-apply', 'Reflection apply', 'screen', 'guide/reflections', ['ssr_apply:apply_fragment'], ['lit colour', 'gbuffer', 'reflections'], ['lit colour']),
    _e('gi-links', 'Cache links', 'screen', 'guide/global-illumination', ['rt_gi_links:links_compute'], ['ray scene'], ['irradiance cache'],
       'only while the scene or the window changes'),
    _e('gi-lights', 'Cache lights', 'screen', 'guide/global-illumination', ['rt_gi:lights_compute'], ['light lists', 'irradiance cache'], ['irradiance cache']),
    _e('gi-cache', 'Irradiance cache', 'screen', 'guide/global-illumination', ['rt_gi:cache_compute'], ['ray scene', 'irradiance cache', 'history'],
       ['irradiance cache']),
    _e('gi-trace', 'Bounce trace', 'screen', 'guide/global-illumination',
       ['rt_gi:trace_compute', 'rt_gi:compact_trace_compute', 'rt_gi:expand_compute', 'ssgi_trace:trace_fragment'],
       ['depth', 'gbuffer', 'pyramid', 'irradiance cache', 'history', 'ray scene'], ['bounce samples']),
    _e('gi-guide', 'Bounce guide', 'screen', 'guide/global-illumination', ['rt_gi_guide:guides_fragment', 'rt_gi_guide:guide_fragment'], ['depth', 'gbuffer'], ['bounce guide']),
    _e('gi-filter', 'Bounce filter', 'screen', 'guide/global-illumination', ['rt_gi_resolve:resolve_fragment', 'ssgi_resolve:resolve_fragment'],
       ['bounce samples', 'bounce guide', 'gbuffer'], ['bounce light']),
    _e('gi-apply', 'Bounce apply', 'screen', 'guide/global-illumination', ['ssgi_apply:apply_fragment'], ['lit colour', 'gbuffer', 'bounce light'], ['lit colour']),
    _e('occlusion-trace', 'Occlusion trace', 'screen', 'guide/reflections', ['rtao:trace_compute', 'gtao:search_fragment'], ['depth', 'gbuffer', 'ray scene'],
       ['occlusion samples']),
    _e('occlusion-filter', 'Occlusion filter', 'screen', 'guide/reflections', ['ao_resolve:resolve_fragment'], ['depth', 'gbuffer', 'occlusion samples'], ['occlusion']),
    _e('occlusion-apply', 'Occlusion apply', 'screen', 'guide/reflections', ['ao_apply:apply_fragment'], ['lit colour', 'gbuffer', 'occlusion'], ['lit colour']),
    _e('fog-grid', 'Fog grid', 'media', 'guide/media', ['webgpufog.apply'], ['depth', 'lights', 'ray scene', 'environment'], ['fog cells'], 'two compute dispatches'),
    _e('fog-apply', 'Fog apply', 'media', 'guide/media', ['fog_apply:apply_fragment'], ['lit colour', 'depth', 'fog cells'], ['lit colour']),
    _e('motion', 'Motion', 'present', 'guide/geometry', ['webgpupass.encode_motion'], ['depth'], ['motion'], 'drawn only where a shape moved on its own'),
    _e('temporal-resolve', 'Temporal resolve', 'present', 'guide/temporal', ['taa_resolve:resolve_fragment', 'taa_compute:resolve_compute'], ['lit colour', 'depth', 'motion', 'history'], ['history', 'resolved']),
    _e('bloom-bright', 'Bloom bright pass', 'present', 'guide/post', ['bloom:bright_fragment'], ['resolved'], ['glow']),
    _e('bloom-blur', 'Bloom blur', 'present', 'guide/post', ['bloom:blur_fragment'], ['glow'], ['glow']),
    _e('bloom-composite', 'Composite and tone map', 'present', 'guide/post', ['bloom:composite_fragment'], ['resolved', 'glow'], ['output']),
    _e('overlay', 'Overlay', 'present', 'guide/post', ['overlay:overlay_fragment'], ['output'], ['output'], 'drawn where a HUD or an overlay panel is'),
)

#: The title of each chapter a pass is described in.
CHAPTERS = {
    'guide/geometry': 'Geometry and visibility', 'guide/lighting': 'Lighting and shadows', 'guide/reflections': 'Reflections and occlusion',
    'guide/global-illumination': 'Global illumination', 'guide/media': 'Fog, water, weather and transparency', 'guide/temporal': 'Temporal anti-aliasing and upscaling',
    'guide/post': 'Post-processing and display',
}

#: The resources that cross groups: the rails of the diagram, with the colour of each.
RAILS: tuple[tuple[str, str], ...] = (
    ('depth', '#3b6fb6'), ('gbuffer', '#b5651d'), ('light lists', '#8a6d00'), ('shadow terms', '#5a5a5a'), ('ray scene', '#7b3fa0'),
    ('pyramid', '#1f8a70'), ('history', '#c0392b'), ('motion', '#d4568a'), ('irradiance cache', '#3a8f3a'),
)


def entry_for(record: dict[str, Any]) -> Entry:
    """The catalogue entry of a recorded pass: ``KeyError`` naming the pass where the catalogue has none."""
    program, recorder = record.get('program', ''), record.get('recorder', '')
    keys = [program] if program else []
    if recorder == 'webgpupass.draw_frame' and not program:
        keys.append('webgpupass.draw_frame:%s' % ('weighted' if record.get('extra_colors') else 'depth'))
    keys.append(recorder)
    for entry in CATALOGUE:
        if any(key in entry.names for key in keys):
            return entry
    raise KeyError('the catalogue of frame passes (docbuild/framegraph.py) has no entry for %s' % (program or recorder,))


@dataclasses.dataclass
class Node:
    """A run of recorded passes of one catalogue entry."""

    entry: Entry
    count: int
    size: Optional[tuple[int, int]]
    format: str


def collapse(passes: Sequence[dict[str, Any]]) -> list[Node]:
    """The recorded passes with each run of one entry made one node, in order."""
    nodes: list[Node] = []
    for record in passes:
        entry = entry_for(record)
        size = (int(record['size'][0]), int(record['size'][1])) if record.get('size') else None
        if nodes and nodes[-1].entry is entry:
            nodes[-1].count += 1
            continue
        nodes.append(Node(entry, 1, size, record.get('format', '')))
    return nodes


def _size_text(node: Node, data: dict[str, Any]) -> str:
    """Where a pass's target is against the frame: compute, the render size, half of it, the output size or its own."""
    if node.size is None:
        return 'compute'
    width = node.size[0]
    render, output = data['render_size'][0], data['output_size'][0]
    if width == render:
        return 'render size'
    if width == (render + 1) // 2:
        return 'half render size'
    if width == output:
        return 'output size'
    return '%dx%d' % node.size


def table(data: dict[str, Any]) -> str:
    """An RST list table of the passes of ``data``: the pass, the chapter, what it reads, what it writes and the size of its target."""
    lines = ['.. list-table::', '   :header-rows: 1', '   :widths: 17 15 25 18 25', '', '   * - Pass', '     - Target', '     - Reads', '     - Writes', '     - Chapter']
    for node in collapse(data['passes']):
        entry = node.entry
        name = entry.title + (' (%d)' % node.count if node.count > 1 else '')
        lines += ['   * - %s' % name, '     - %s' % _size_text(node, data),
                  '     - %s' % ', '.join(entry.reads), '     - %s' % ', '.join(entry.writes), '     - :doc:`%s </%s>`' % (CHAPTERS[entry.chapter], entry.chapter)]
    return '\n'.join(lines) + '\n'


# -- the diagram ---------------------------------------------------------------------------------------------------------------------

WIDTH = 1040
LABEL = 150
BOX_W, BOX_H, GAP = 126, 40, 10
RAIL_AT = 820
RAIL_STEP = 19


def svg(data: dict[str, Any]) -> str:
    """The diagram: a band for each group holding its passes, and a rail for each resource that crosses groups, ticked at each pass that reads or writes it."""
    render = tuple(data['render_size'])
    nodes = collapse(data['passes'])
    present = [group for group, _title in GROUPS if any(node.entry.group == group for node in nodes)]
    per_row = (RAIL_AT - LABEL - 20) // (BOX_W + GAP)
    top = 128
    places: dict[int, tuple[float, float]] = {}
    bands: list[tuple[str, float, float]] = []
    y = float(top)
    for group in present:
        members = [index for index, node in enumerate(nodes) if node.entry.group == group]
        rows = -(-len(members) // per_row)
        height = rows * (BOX_H + GAP) + GAP
        bands.append((group, y, height))
        for place, index in enumerate(members):
            places[index] = (LABEL + 10 + (place % per_row) * (BOX_W + GAP), y + GAP + (place // per_row) * (BOX_H + GAP))
        y += height + 8
    total = y + 24
    titles = dict(GROUPS)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" role="img" aria-label="The passes of one frame of the Vulkan device pass, in order, '
           'grouped by stage, with the resources that cross stages drawn as rails.">' % (WIDTH, total),
           '<style>text{font-family:system-ui,sans-serif;fill:#222}.t{font-size:12px;font-weight:600}.s{font-size:10px;fill:#555}.g{font-size:13px;font-weight:700}'
           '.band{fill:#f4f6f8;stroke:#c9d1d9}.box{fill:#fff;stroke:#7a8794}.cpu{fill:#fff;stroke:#7a8794;stroke-dasharray:4 3}'
           '@media (prefers-color-scheme:dark){text{fill:#e6e6e6}.s{fill:#aaa}.band{fill:#1f242a;stroke:#3b444d}.box,.cpu{fill:#14181c;stroke:#8795a1}}</style>',
           '<text x="%d" y="26" class="g">One frame of the showcase hero: %d passes in %d groups (render size %dx%d)</text>' % (10, len(data['passes']), len(present), render[0], render[1]),
           '<text x="10" y="44" class="s">Boxes are passes in the order they are recorded; x2 is two passes of one kind in a row. A rail on the right joins the first and last pass that touch a resource,</text>',
           '<text x="10" y="58" class="s">with a dot at each. The lit colour is not a rail: it runs down the page through the lit pass, the corrections, the fog and the resolve.</text>']
    for group, band_y, band_height in bands:
        out.append('<rect class="band" x="4" y="%g" width="%d" height="%g" rx="6"/>' % (band_y, WIDTH - 8, band_height))
        lines = titles[group].split('|')
        out.append('<text class="g" x="12" y="%g">%s</text>' % (band_y + 22, ''.join('<tspan x="12" dy="%d">%s</tspan>' % (0 if at == 0 else 16, html.escape(line)) for at, line in enumerate(lines))))
    ticks: dict[str, list[float]] = {name: [] for name, _colour in RAILS}
    for index, node in enumerate(nodes):
        x, y = places[index]
        entry = node.entry
        label = entry.title + (' x%d' % node.count if node.count > 1 else '')
        out.append('<g><title>%s</title><rect class="box" x="%g" y="%g" width="%d" height="%d" rx="4"/>' % (
            html.escape('%s: reads %s; writes %s' % (entry.title, ', '.join(entry.reads) or 'nothing', ', '.join(entry.writes) or 'nothing')), x, y, BOX_W, BOX_H))
        out.append('<text class="t" x="%g" y="%g">%s</text>' % (x + 6, y + 17, html.escape(label)))
        out.append('<text class="s" x="%g" y="%g">%s</text></g>' % (x + 6, y + 31, html.escape(_size_text(node, data))))
        for resource in (*entry.reads, *entry.writes):
            if resource in ticks:
                ticks[resource].append(y + BOX_H / 2)
    for number, (name, colour) in enumerate(RAILS):
        points = ticks[name]
        if not points:
            continue
        rail_x = RAIL_AT + 20 + number * RAIL_STEP
        out.append('<line x1="%d" y1="%g" x2="%d" y2="%g" stroke="%s" stroke-width="3" stroke-linecap="round"/>' % (rail_x, min(points), rail_x, max(points), colour))
        for at in sorted(set(points)):
            out.append('<circle cx="%d" cy="%g" r="3.5" fill="%s"/>' % (rail_x, at, colour))
        out.append('<text class="s" transform="translate(%d %g) rotate(-60)" fill="%s" style="fill:%s">%s</text>' % (rail_x - 2, top - 8, colour, colour, html.escape(name)))
    out.append('</svg>')
    return '\n'.join(out) + '\n'


# -- the recording -------------------------------------------------------------------------------------------------------------------


def record(path: str, width: int = 640, height: int = 360, frames: int = 200, software: bool = True) -> dict[str, Any]:
    """Draw the showcase hero with every ray option and the bounce light on, and write the passes of its richest frame to ``path``.

    The frame is drawn at ``width`` by ``height`` with ``temporalAA='taau'`` at half scale, so the passes at the render size are half that and the
    bloom's targets are the output's half.  It draws frames until one has the bounce light's passes, which wait for the ray scene to be built.
    """
    sys.path.insert(0, os.path.dirname(HERE))
    from OpenGLContext.bin.showcase import main as showcase_main  # noqa: PLC0415 kept with its use
    from OpenGLContext.bin.showcase.scene import Showcase  # noqa: PLC0415 kept with its use
    from OpenGLContext.debug.passlog import PassLog  # noqa: PLC0415 kept with its use
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 kept with its use

    scene = Showcase(detail=0.25, towers=2)
    scene.children[1] = Showcase.viewpoint('hero', 2.0)
    arguments = ['--taa', 'taau', '--render-scale', '0.5', '--gi']
    fields = showcase_main.definition_fields(showcase_main.arguments(arguments))
    fields.pop('api')
    fields.pop('windowsystem', None)
    with scene_context(scene.children, size=(width, height), api='vulkan', software=software, **fields) as context:
        log = PassLog.attach(context.windowsystem.device)
        for _ in range(400):
            drawn_image(context)
            if not context.shapesPreparing():
                break
        for _ in range(frames):
            drawn_image(context)
            if any(each.program.startswith('rt_gi:') for each in log.last_frame()):
                break
        richest = max(log.frames, key=len)
        data = {
            'scene': 'oglc-showcase hero path at 2 s, detail 0.25, towers 2',
            'arguments': arguments,
            'device': str(context.windowsystem.device.description),
            'output_size': [width, height],
            'render_size': [width // 2, height // 2],
            'passes': [{'kind': each.kind, 'recorder': each.recorder, 'program': each.program, 'size': list(each.size) if each.size else None,
                        'format': each.format, 'extra_colors': each.extra_colors, 'depth': each.depth, 'clears': each.clears} for each in richest],
        }
    with atomicfiles.staged_file(path, 'w') as handle:
        json.dump(data, handle, indent=1)
        handle.write('\n')
    return data


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or '').split('\n\n')[0])
    parser.add_argument('--record', metavar='JSON', help='draw a frame on a Vulkan device and write its passes here')
    parser.add_argument('--gpu', action='store_true', help='record on the GPU instead of the software rasteriser')
    parser.add_argument('--write', action='store_true', help='write the diagram and the table from docs/guide/frame-passes.json')
    options = parser.parse_args(argv)
    if options.record:
        record(options.record, software=not options.gpu)
    if options.write:
        with open(PASSES) as handle:
            data = json.load(handle)
        with atomicfiles.staged_file(DIAGRAM, 'w') as handle:
            handle.write(svg(data))
        with atomicfiles.staged_file(TABLE, 'w') as handle:
            handle.write(table(data))
    return 0


if __name__ == '__main__':
    sys.exit(main())
