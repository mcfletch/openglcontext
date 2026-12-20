#! /usr/bin/env python
"""The size of the lit program, per set of optional parts, without drawing anything.

::

    python scripts/shader_cost.py                        # every named variant of the lit fragment shader
    python scripts/shader_cost.py plain zones            # some of them
    python scripts/shader_cost.py --parts clearcoat,sheen
    python scripts/shader_cost.py --eager --debug-views plain
    python scripts/shader_cost.py --source plain > plain.frag    # the assembled GLSL
    python scripts/shader_cost.py --edit 'old text=>new text' plain   # the variant with a text replaced, for measuring what a section costs
    python scripts/shader_cost.py --shaders OLD/OpenGLContext/shaders   # the variants of another copy of the shader sources
    python scripts/shader_cost.py --intel run.stderr             # a driver's own account of the programs it compiled

A variant is the fragment shader ``pbr.frag`` as the lit pass assembles it for a set of parts
(:data:`OpenGLContext.passes.shaderfeatures.SHADER_FEATURES`), with the defines of a driver that has cube-map arrays and units
to spare.  Each is compiled to SPIR-V by ``glslangValidator`` and optimised by ``spirv-opt -O``, which inlines every
function as a driver's front end does, and the table counts what is left:

``ops``
    instructions that make a value.  A driver turns each into the one to four scalar instructions of its own; a vector
    operation is four, so the figure is a relative size.  Intel's compiler reports about seven instructions for each.
``blocks``
    basic blocks, the branches of the program.
``loops``
    loops the optimiser kept.  A driver unrolls the ones with a constant trip count, so a loop here may be several copies
    there; a bound read from a uniform is not unrolled.
``samples``
    texture fetches.

The tools are looked for on ``PATH``; without them the sources are still made (``--source``).

``--intel FILE`` reads what Mesa's Intel driver writes when ``INTEL_DEBUG=fs`` is set (the process's standard error) and
tabulates each fragment program it compiled: the widths of the SIMD dispatch that compiled, the instructions, loops,
spills and fills and sends of the widest, and the widths that failed to allocate registers.  A program that compiles only
at SIMD8 runs eight pixels to each hardware thread.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from typing import NamedTuple, Optional

#: The parts of the lit program each named variant holds, besides the ones every program keeps.
#: ``all`` is every part the driver has units for; the others are what a kind of material asks for.
VARIANTS: dict[str, Optional[frozenset[str]]] = {
    'plain': frozenset(),
    'zones': frozenset({'zone-probes', 'zone-loops'}),
    'cutout': frozenset({'alpha-test'}),
    'extension-lobes': frozenset({'extension-lobes'}),
    'clearcoat': frozenset({'clearcoat'}),
    'sheen': frozenset({'sheen'}),
    'layers': frozenset({'texture-layers', 'extension-textures'}),
    'phong': frozenset({'phong'}),
    'glass': frozenset({'transmission', 'extension-lobes', 'extension-textures'}),
    'probe-grid': frozenset({'probe-grid'}),
    'all': None,
}

#: The sampler units the driver the variants are assembled for has.
TEXTURE_UNITS = 32

_VALUE = re.compile(r'^\s*%\S+ = Op(\w+)')
_SAMPLES = frozenset({'ImageSampleImplicitLod', 'ImageSampleExplicitLod', 'ImageSampleDrefImplicitLod', 'ImageSampleDrefExplicitLod',
                      'ImageSampleProjImplicitLod', 'ImageSampleProjExplicitLod', 'ImageFetch', 'ImageGather', 'ImageDrefGather'})


class SpirvCost(NamedTuple):
    """What a disassembled SPIR-V module holds"""

    ops: int
    blocks: int
    loops: int
    samples: int


def spirv_cost(disassembly: str) -> SpirvCost:
    """The instructions that make a value, the basic blocks, the loops and the texture fetches of a ``spirv-dis`` listing"""
    ops = blocks = loops = samples = 0
    for line in disassembly.splitlines():
        found = _VALUE.match(line)
        if found is not None:
            name = found.group(1)
            if name == 'Label':
                blocks += 1
            elif name not in ('Variable', 'Constant', 'ConstantComposite', 'ConstantTrue', 'ConstantFalse', 'Undef', 'ExtInstImport',
                              'TypeVoid', 'TypeBool', 'TypeInt', 'TypeFloat', 'TypeVector', 'TypeMatrix', 'TypeImage', 'TypeSampler',
                              'TypeSampledImage', 'TypeArray', 'TypeRuntimeArray', 'TypeStruct', 'TypePointer', 'TypeFunction',
                              'Function', 'FunctionParameter', 'SpecConstant'):
                ops += 1
                samples += name in _SAMPLES
        elif 'OpLoopMerge' in line:
            loops += 1
    return SpirvCost(ops, blocks, loops, samples)


def lit_source(parts: Optional[Iterable[str]], eager: bool = False, debug_views: bool = False,
               units: int = TEXTURE_UNITS) -> str:
    """The fragment shader of the lit program holding ``parts`` (None for every part), as the lit pass assembles it"""
    from OpenGLContext.passes.pbrpass import ALWAYS_COMPILED, PBRShaderProgram
    from OpenGLContext.passes.shadersource import load_fragment_source
    program = PBRShaderProgram()
    program.texture_budget = units
    program.shadow_cube_array = True
    program.set_shadow_reads('eager' if eager else 'lazy')
    program.set_debug_views(debug_views)
    wanted = None if parts is None else frozenset(parts) | ALWAYS_COMPILED
    lit = program._lit_parts(wanted)
    return load_fragment_source('pbr.frag', program.MAX_SHADOW_LIGHTS, True, extra_defines=lit.defines)


def edited(source: str, edits: Sequence[tuple[str, str]]) -> str:
    """``source`` with each (old, new) text replaced once; an old text that is not there is an error"""
    for old, new in edits:
        if old not in source:
            raise ValueError('the text to replace is not in the source: %r' % old[:60])
        source = source.replace(old, new, 1)
    return source


def tools_available() -> bool:
    """Whether ``glslangValidator``, ``spirv-opt`` and ``spirv-dis`` are on ``PATH``"""
    return all(shutil.which(tool) for tool in ('glslangValidator', 'spirv-opt', 'spirv-dis'))


def measure(source: str) -> SpirvCost:
    """The optimised SPIR-V size of a fragment shader; a ValueError carries the compiler's message where it does not compile"""
    with tempfile.TemporaryDirectory() as folder:
        text = os.path.join(folder, 'lit.frag')
        with open(text, 'w') as handle:
            handle.write(source)
        built = subprocess.run(['glslangValidator', '-G', '--aml', '--amb', '-S', 'frag', text, '-o', os.path.join(folder, 'a.spv')],
                               capture_output=True, text=True)
        if built.returncode:
            raise ValueError((built.stdout or built.stderr).strip()[:600])
        subprocess.run(['spirv-opt', '-O', os.path.join(folder, 'a.spv'), '-o', os.path.join(folder, 'b.spv')], check=True,
                       capture_output=True)
        listing = subprocess.run(['spirv-dis', os.path.join(folder, 'b.spv')], check=True, capture_output=True, text=True).stdout
    return spirv_cost(listing)


# -- what a driver says about the programs it compiled ------------------------------------------

_NATIVE = re.compile(r'^Native code for (?P<name>.*?) \(src_hash (?P<hash>0x[0-9a-f]+)\)')
_SIMD = re.compile(r'^SIMD(?P<width>\d+) shader: (?P<instructions>\d+) instructions\. (?P<loops>\d+) loops\. (?P<cycles>\d+) cycles\. '
                   r'(?P<spills>\d+):(?P<fills>\d+) spills:fills, (?P<sends>\d+) sends')
_FAILED = re.compile(r'^SIMD(?P<width>\d+) FS compile failed')


class DriverProgram(NamedTuple):
    """One fragment program as the driver compiled it"""

    name: str
    source_hash: str
    widths: tuple[int, ...]            # the SIMD widths that compiled
    failed: tuple[int, ...]            # the widths that did not
    instructions: int                  # of the widest that compiled
    loops: int
    cycles: int
    spills: int
    fills: int
    sends: int


def parse_driver_report(text: str) -> list[DriverProgram]:
    """The fragment programs in the standard error of a process run with ``INTEL_DEBUG=fs``, in the order compiled

    A program is every consecutive listing with one source hash, one per SIMD width that compiled. A width that failed
    is reported before the listings of the program it belongs to.
    """
    programs: list[DriverProgram] = []
    failed: list[int] = []
    current: Optional[dict] = None
    pending: Optional[tuple[str, str]] = None

    def close() -> None:
        nonlocal current
        if current is not None:
            programs.append(DriverProgram(
                current['name'], current['hash'], tuple(sorted(current['sizes'])), tuple(sorted(current['failed'])),
                *current['sizes'][max(current['sizes'])]))
            current = None

    for line in text.splitlines():
        miss = _FAILED.match(line)
        if miss is not None:
            failed.append(int(miss.group('width')))
            continue
        native = _NATIVE.match(line)
        if native is not None:
            pending = (native.group('name'), native.group('hash'))
            continue
        simd = _SIMD.match(line)
        if simd is None or pending is None:
            continue
        name, source_hash = pending
        pending = None
        if current is None or current['hash'] != source_hash:
            close()
            current = {'name': name, 'hash': source_hash, 'sizes': {}, 'failed': failed}
            failed = []
        current['sizes'][int(simd.group('width'))] = tuple(int(simd.group(key)) for key in (
            'instructions', 'loops', 'cycles', 'spills', 'fills', 'sends'))
    close()
    return programs


def driver_table(programs: Sequence[DriverProgram], minimum: int = 0) -> str:
    """The programs of ``programs`` of at least ``minimum`` instructions as a table, the largest first"""
    rows = sorted((p for p in programs if p.instructions >= minimum), key=lambda p: -p.instructions)
    lines = ['%-12s %-10s %7s %6s %6s %6s %7s' % ('src_hash', 'simd', 'instrs', 'loops', 'spills', 'fills', 'sends')]
    for program in rows:
        simd = ','.join(str(w) for w in program.widths) + (' (%s failed)' % ','.join(str(w) for w in program.failed) if program.failed else '')
        lines.append('%-12s %-10s %7d %6d %6d %6d %7d' % (program.source_hash, simd, program.instructions, program.loops,
                                                         program.spills, program.fills, program.sends))
    return '\n'.join(lines)


# -- the command ---------------------------------------------------------------------------------

def _edits(items: Sequence[str]) -> list[tuple[str, str]]:
    pairs = []
    for item in items:
        old, arrow, new = item.partition('=>')
        if not arrow:
            raise SystemExit('--edit takes "old text=>new text", not %r' % item)
        pairs.append((old, new))
    return pairs


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('::')[0].strip())
    parser.add_argument('variants', nargs='*', help='variants to measure: %s (default: all of them)' % ', '.join(VARIANTS))
    parser.add_argument('--parts', help='measure the program holding exactly these parts, comma separated')
    parser.add_argument('--eager', action='store_true', help='read the shadow maps of every slot before the light walk')
    parser.add_argument('--debug-views', action='store_true', help='compile the code of the debug views in')
    parser.add_argument('--source', action='store_true', help='print the assembled GLSL of the first variant and stop')
    parser.add_argument('--edit', action='append', default=[], help='"old=>new": replace a text of the source before measuring')
    parser.add_argument('--shaders', metavar='DIR', help='read the shader sources from DIR, a copy of OpenGLContext/shaders')
    parser.add_argument('--intel', nargs='+', metavar='FILE', help='tabulate the programs in INTEL_DEBUG=fs output')
    parser.add_argument('--minimum', type=int, default=0, help='with --intel, leave out programs of fewer instructions')
    args = parser.parse_args(argv)
    if args.intel:
        for path in args.intel:
            with open(path, errors='replace') as handle:
                print('%s\n%s\n' % (path, driver_table(parse_driver_report(handle.read()), args.minimum)))
        return 0
    if args.shaders:
        from OpenGLContext.passes import shadersource
        shadersource.SHADER_DIR = args.shaders
    chosen: dict[str, Optional[frozenset[str]]] = dict(VARIANTS)
    if args.parts is not None:
        chosen = {args.parts or 'none': frozenset(p for p in args.parts.split(',') if p)}
    elif args.variants:
        unknown = [name for name in args.variants if name not in VARIANTS]
        if unknown:
            parser.error('unknown variant %s; the variants are %s' % (', '.join(unknown), ', '.join(VARIANTS)))
        chosen = {name: VARIANTS[name] for name in args.variants}
    edits = _edits(args.edit)
    if args.source:
        name, parts = next(iter(chosen.items()))
        sys.stdout.write(edited(lit_source(parts, args.eager, args.debug_views), edits))
        return 0
    if not tools_available():
        print('glslangValidator, spirv-opt and spirv-dis are needed on PATH', file=sys.stderr)
        return 1
    print('%-18s %8s %7s %7s %6s %8s' % ('variant', 'source', 'ops', 'blocks', 'loops', 'samples'))
    for name, parts in chosen.items():
        source = edited(lit_source(parts, args.eager, args.debug_views), edits)
        try:
            cost = measure(source)
        except ValueError as error:
            print('%-18s does not compile: %s' % (name, error))
            continue
        print('%-18s %6dKB %7d %7d %6d %8d' % (name, len(source) // 1024, cost.ops, cost.blocks, cost.loops, cost.samples), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
