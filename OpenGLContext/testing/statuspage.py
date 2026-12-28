"""One page showing every regression check on every graphics API

The checks are the glTF scenes, Web3D's X3D examples, the X3D node samples and
the scripts under ``tests``. Each run of one of them on one API leaves its
renders, and a verdict for each (:mod:`OpenGLContext.testing.verdicts`), in a
directory of its own under one root, :func:`run_directory`. :func:`write_page`
reads whatever is there and writes an HTML page over it: a grid of the checks by
the APIs with how many views have each verdict, and below it a row for each view
with its render on every API beside the reference another renderer drew.

``oglc-regression-status`` (:mod:`OpenGLContext.bin.regression_status`) draws the
runs and writes the page.
"""
from __future__ import annotations

import html
import json
import os
import urllib.parse
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, NamedTuple, Optional

from OpenGLContext import atomicfiles
from OpenGLContext.testing import verdicts

__all__ = ['Check', 'CHECKS', 'APIS', 'Run', 'run_directory', 'read_runs', 'write_page']

#: What a view is drawn with, in the order of the page's columns, and each one's heading. ``rays`` is
#: Vulkan with its ray-traced shadows, reflections and bounce light.
APIS: dict[str, str] = {
    'gl': 'OpenGL', 'gles': 'OpenGL ES', 'webgpu': 'WebGPU', 'vulkan': 'Vulkan', 'rays': 'Vulkan, rays',
}


class Check(NamedTuple):
    """One regression check: a set of views drawn and compared by one command"""

    title: str
    apis: tuple[str, ...]
    """The keys of :data:`APIS` it draws with."""


_EVERY = ('gl', 'gles', 'webgpu', 'vulkan')

CHECKS: dict[str, Check] = {
    'gltf': Check('glTF scenes', (*_EVERY, 'rays')),
    'samples': Check('X3D node samples', _EVERY),
    'x3d': Check('X3D examples', _EVERY),
    'scripts': Check('Scripts and tutorials', _EVERY),
}


@dataclass
class Run:
    """The latest verdicts of one check on one API"""

    check: str
    api: str
    views: list[verdicts.Verdict] = field(default_factory=list)

    @property
    def counts(self) -> Counter[str]:
        return Counter(view.verdict for view in self.views)

    @property
    def failed(self) -> int:
        """How many views fail the check"""
        return sum(view.verdict in verdicts.FAILURES for view in self.views)


def run_directory(root: str, check: str, api: str) -> str:
    """Where a run of `check` on `api` leaves its renders and verdicts under `root`"""
    return os.path.join(root, '%s-%s' % (check, api))


def read_runs(root: str) -> list[Run]:
    """Each check on each of its APIs, in the page's order; one that has not been drawn has no views"""
    return [Run(check, api, verdicts.read(run_directory(root, check, api)))
            for check, about in CHECKS.items() for api in about.apis]


def _link(path: Optional[str], base: str) -> Optional[str]:
    """`path` as a link from a page in `base`; None where there is no such file"""
    if not path or not os.path.exists(path):
        return None
    try:
        return urllib.parse.quote(os.path.relpath(path, base).replace(os.sep, '/'))
    except ValueError:  # another drive on Windows has no relative form
        return 'file:///' + urllib.parse.quote(path.replace(os.sep, '/'), safe='/:')


def page_data(runs: Sequence[Run], base: str) -> list[dict[str, Any]]:
    """What the page shows, by check: its APIs, and each view's cells by API with links from `base`"""
    found: dict[str, dict[str, Any]] = {}
    for run in runs:
        about = CHECKS[run.check]
        check = found.setdefault(run.check, {
            'key': run.check, 'title': about.title, 'apis': list(about.apis), 'runs': {}, 'views': {}})
        if not run.views:
            continue
        check['runs'][run.api] = {
            'devices': sorted({view.device for view in run.views if view.device}),
            'revisions': sorted({view.git for view in run.views if view.git}),
            'last': max(view.drawn_at for view in run.views).replace('T', ' ')}
        for view in run.views:
            row = check['views'].setdefault(view.slug, {'slug': view.slug, 'name': view.name, 'cells': {}})
            upstream = _link(view.upstream, base)
            if upstream and 'upstream' not in row:
                row['upstream'], row['label'] = upstream, view.upstream_label
            row['cells'][run.api] = {key: value for key, value in (
                ('verdict', view.verdict), ('detail', view.detail), ('percent', view.percent),
                ('result', _link(view.result, base)), ('baseline', _link(view.baseline, base)),
                ('difference', _link(view.difference, base))) if value not in (None, '')}
    for check in found.values():
        check['views'] = [check['views'][slug] for slug in sorted(check['views'], key=str.lower)]
    return list(found.values())


def write_page(root: str, path: str, revision: str = '') -> list[Run]:
    """Write the page of the runs under `root` to `path`; the runs. `revision` is the engine's now, and a
    run drawn at another says so."""
    runs = read_runs(root)
    base = os.path.dirname(os.path.abspath(path))
    data = {'checks': page_data(runs, base), 'apis': APIS, 'verdicts': verdicts.VERDICTS, 'revision': revision,
            'failures': sorted(verdicts.FAILURES)}
    # `</script>` in a string would end the block it is in.
    text = json.dumps(data, separators=(',', ':')).replace('</', '<\\/')
    os.makedirs(base, exist_ok=True)
    atomicfiles.write_text(path, _PAGE.replace('@WRITTEN@', html.escape(
        '%s%s' % (datetime.now().strftime('%Y-%m-%d %H:%M'), ' at revision %s' % revision if revision else '')
    )).replace('@DATA@', text))
    return runs


_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OpenGLContext regression status</title>
<style>
:root { --bg:#f4f5f7; --card:#fff; --text:#1f2430; --soft:#5c6474; --line:#d9dde4; --accent:#1d5fbf;
  --ERROR:#b3261e; --REGRESSED:#c8372d; --UNBASELINED:#8a6100; --WAIVED:#2f6f8f; --SKIPPED:#6b7280; --RAN:#23793f; --MATCH:#23793f; }
@media (prefers-color-scheme: dark) { :root { --bg:#14161b; --card:#1d2027; --text:#e6e8ec; --soft:#9aa3b2; --line:#343a46;
  --accent:#7db0ff; --ERROR:#ff7b72; --REGRESSED:#ff8a7e; --UNBASELINED:#e0b252; --WAIVED:#7cc0de; --SKIPPED:#9aa3b2; --RAN:#6fcf8a; --MATCH:#6fcf8a; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text); font:15px/1.45 system-ui,sans-serif; }
main { padding:20px 24px 60px; }
h1 { font-size:22px; margin:0; } h2 { font-size:18px; margin:28px 0 8px; }
.soft { color:var(--soft); font-size:13px; }
#grid { overflow-x:auto; }
table.grid { border-collapse:collapse; margin:16px 0; background:var(--card); }
.grid th,.grid td { border:1px solid var(--line); padding:8px 12px; text-align:left; vertical-align:top; }
.grid td.none { color:var(--soft); }
button { font:inherit; color:inherit; background:none; border:0; padding:0; cursor:pointer; }
button:focus-visible,input:focus-visible,select:focus-visible,.tile:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
.count { display:block; font-variant-numeric:tabular-nums; text-align:left; } .count:hover { text-decoration:underline; }
.bar { position:sticky; top:0; z-index:5; display:flex; flex-wrap:wrap; gap:12px; align-items:center; padding:10px 0; background:var(--bg); border-bottom:1px solid var(--line); }
.bar input,.bar select { font:inherit; padding:5px 8px; color:var(--text); background:var(--card); border:1px solid var(--line); border-radius:4px; }
.bar input { width:240px; }
.view { padding:10px 0 14px; border-bottom:1px solid var(--line); content-visibility:auto; contain-intrinsic-size:auto 240px; }
.view h3 { font-size:14px; margin:0 0 6px; overflow-wrap:anywhere; }
.tiles { display:grid; gap:10px; grid-template-columns:repeat(var(--columns),minmax(130px,280px)); align-items:start; overflow-x:auto; }
.tile { min-width:0; text-align:left; } .tile img { display:block; width:100%; height:auto; background:#000; border:1px solid var(--line); }
.tile .blank { display:flex; align-items:center; justify-content:center; aspect-ratio:4/3; border:1px dashed var(--line); color:var(--soft); font-size:13px; }
.head { display:flex; justify-content:space-between; gap:6px; font-size:13px; } .word { font-weight:600; font-size:12px; }
.detail { font-size:12px; color:var(--soft); overflow-wrap:anywhere; display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden; }
dialog { width:96vw; height:94vh; max-width:none; max-height:none; border:0; padding:12px 16px; background:#111; color:#eee; }
dialog::backdrop { background:rgba(0,0,0,.7); }
.look { display:flex; flex-direction:column; height:100%; gap:8px; } .look img { flex:1; min-height:0; object-fit:contain; width:100%; }
.pick { display:flex; flex-wrap:wrap; gap:6px; } .pick button { padding:4px 10px; border:1px solid #555; border-radius:4px; }
.pick button[aria-pressed=true] { background:#eee; color:#111; } .pick button:disabled { opacity:.35; cursor:default; }
</style>
</head>
<body>
<main>
<h1>OpenGLContext regression status</h1>
<p class="soft">Written @WRITTEN@. Click a number to list its views, and a picture to compare it with its baseline.</p>
<div id="grid"></div>
<div class="bar">
<label>Check <select id="check"></select></label>
<label>API <select id="api"></select></label>
<label>Verdict <select id="verdict"></select></label>
<input id="text" type="search" placeholder="Part of a name" aria-label="Part of a name">
<span id="shown" class="soft" role="status"></span>
</div>
<div id="views"></div>
</main>
<dialog id="look"><div class="look">
<div class="head"><strong id="title"></strong><button id="close">Close</button></div>
<div class="pick" id="apis"></div><div class="pick" id="kinds"></div>
<div class="detail" id="words" style="color:#bbb"></div><img id="picture" alt="">
</div></dialog>
<script type="application/json" id="data">@DATA@</script>
<script>
const data = JSON.parse(document.getElementById('data').textContent);
const at = id => document.getElementById(id);
function make(tag, attributes, ...children) {
  const found = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {}))
    if (name === 'onclick') found.onclick = value; else found.setAttribute(name, value);
  found.append(...children.filter(child => child != null));
  return found;
}
const order = Object.keys(data.verdicts);
const checks = data.checks;

// The grid: how many views of each check have each verdict on each API.
const grid = make('table', {class: 'grid'});
grid.append(make('tr', {}, make('th', {}, 'Check'), ...Object.values(data.apis).map(name => make('th', {}, name))));
for (const check of checks) {
  const row = make('tr', {}, make('th', {}, check.title));
  for (const api of Object.keys(data.apis)) {
    if (!check.apis.includes(api)) { row.append(make('td', {class: 'none'}, 'does not apply')); continue; }
    const run = check.runs[api];
    if (!run) { row.append(make('td', {class: 'none'}, 'not run')); continue; }
    const cell = make('td');
    for (const verdict of order) {
      const count = check.views.filter(view => view.cells[api] && view.cells[api].verdict === verdict).length;
      if (count) cell.append(make('button', {class: 'count', style: `color:var(--${verdict})`, title: data.verdicts[verdict],
        onclick: () => { at('check').value = check.key; at('api').value = api; at('verdict').value = verdict; at('text').value = '';
                         show(); document.querySelector('.bar').scrollIntoView(); }}, `${count} ${verdict.toLowerCase()}`));
    }
    const other = data.revision && run.revisions.some(each => each !== data.revision);
    cell.append(make('div', {class: 'soft', title: run.devices.join('; ')}, run.last.slice(0, 16),
                     other ? make('div', {}, `drawn at ${run.revisions.join(', ')}`) : null));
    row.append(cell);
  }
  grid.append(row);
}
at('grid').append(grid);

const options = (id, entries) => at(id).append(...entries.map(([value, text]) => make('option', {value}, text)));
options('check', [['', 'all'], ...checks.map(check => [check.key, check.title])]);
options('api', [['', 'any'], ...Object.entries(data.apis)]);
options('verdict', [['', 'any'], ['failed', 'any failure'], ...order.map(verdict => [verdict, verdict.toLowerCase()])]);

const wanted = (cell, verdict) => cell && (!verdict || cell.verdict === verdict
  || (verdict === 'failed' && data.failures.includes(cell.verdict)));

function tile(check, view, api) {
  const cell = view.cells[api], name = data.apis[api];
  if (!cell) return make('div', {class: 'tile'}, make('div', {class: 'head'}, make('span', {}, name)),
                         make('div', {class: 'blank'}, check.runs[api] ? 'not drawn' : 'not run'));
  return make('button', {class: 'tile', title: cell.detail || '', onclick: () => look(check, view, api, 'result')},
    make('div', {class: 'head'}, make('span', {}, name),
         make('span', {class: 'word', style: `color:var(--${cell.verdict})`}, cell.verdict.toLowerCase())),
    cell.result ? make('img', {src: cell.result, loading: 'lazy', decoding: 'async', alt: `${view.name} on ${name}`})
                : make('div', {class: 'blank'}, 'no picture'),
    make('div', {class: 'detail'}, cell.detail || ''));
}

function show() {
  const [only, api, verdict] = ['check', 'api', 'verdict'].map(id => at(id).value);
  const text = at('text').value.toLowerCase();
  const parts = [];
  let count = 0;
  for (const check of checks) {
    if (only && check.key !== only) continue;
    const views = check.views.filter(view => (!text || view.name.toLowerCase().includes(text) || view.slug.toLowerCase().includes(text))
      && (api ? wanted(view.cells[api], verdict) : Object.values(view.cells).some(cell => wanted(cell, verdict))));
    if (!views.length) continue;
    count += views.length;
    const beside = views.some(view => view.upstream);
    parts.push(make('h2', {}, `${check.title} (${views.length})`));
    for (const view of views) {
      const tiles = make('div', {class: 'tiles', style: `--columns:${check.apis.length + beside}`},
                         ...check.apis.map(each => tile(check, view, each)));
      if (view.upstream) tiles.append(make('button', {class: 'tile', onclick: () => look(check, view, check.apis.find(each => view.cells[each]), 'upstream')},
        make('div', {class: 'head'}, make('span', {}, `Reference: ${view.label}`)), make('img', {src: view.upstream, loading: 'lazy', decoding: 'async', alt: `${view.name} by ${view.label}`})));
      parts.push(make('section', {class: 'view'}, make('h3', {}, view.name), tiles));
    }
  }
  at('views').replaceChildren(...parts);
  at('shown').textContent = `${count} view${count === 1 ? '' : 's'}`;
}
for (const id of ['check', 'api', 'verdict']) at(id).onchange = show;
at('text').oninput = show;

// One view large: its render, baseline and difference on each API, in the same place on the screen.
let seen = null;
function look(check, view, api, kind) {
  seen = {check, view, api, kind};
  const cell = view.cells[api];
  const pictures = {result: cell.result, baseline: cell.baseline, difference: cell.difference, upstream: view.upstream};
  if (!pictures[kind]) kind = seen.kind = Object.keys(pictures).find(each => pictures[each]) || 'result';
  at('title').textContent = view.name;
  const choice = (name, chosen, usable, act) => { const found = make('button', {'aria-pressed': chosen, onclick: act}, name); found.disabled = !usable; return found; };
  at('apis').replaceChildren(...check.apis.map(each => choice(data.apis[each], each === api, view.cells[each], () => look(check, view, each, seen.kind))));
  at('kinds').replaceChildren(...[['result', 'Render'], ['baseline', 'Baseline'], ['difference', 'Difference'], ['upstream', `Reference: ${view.label || 'none'}`]]
    .map(([each, name]) => choice(name, each === kind, pictures[each], () => look(check, view, api, each))));
  at('words').textContent = `${cell.verdict.toLowerCase()}${cell.detail ? ': ' + cell.detail : ''}`;
  at('picture').src = pictures[kind] || '';
  at('picture').alt = `${view.name}, ${kind}`;
  if (!at('look').open) at('look').showModal();
}
at('close').onclick = () => at('look').close();
at('look').onclick = event => { if (event.target === at('look')) at('look').close(); };
document.addEventListener('keydown', event => {
  if (!at('look').open || !seen || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
  const apis = seen.check.apis.filter(each => seen.view.cells[each]);
  const step = event.key === 'ArrowRight' ? 1 : apis.length - 1;
  look(seen.check, seen.view, apis[(apis.indexOf(seen.api) + step) % apis.length], seen.kind);
});
show();
</script>
</body>
</html>
"""
