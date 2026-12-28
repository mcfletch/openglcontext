"""Drawing a pass's opaque shapes each with the lit program holding the parts it needs.

With ``shaderFeatures`` of ``auto`` the lit program is made in as many variants as the
scene has combinations of optional parts
(:meth:`~OpenGLContext.passes.pbrpass.PBRShaderProgram.variant_for`). A
:class:`VariantSelection` is the pass's side of that for one run of draws: which variant
each shape is drawn with, the order that groups the shapes by it, and the switch from one
to the next.

A program holds its own uniform state, and a pass remembers what it has set for the
draws that follow (the zones and light mask, the reflection and the probe a mirror reads, the local fog, the clip
planes). The memos belong to the program the draw is made with, so a switch keeps the
memos of the program it leaves and takes up those of the one it enters.

See ``docs/ubershader.rst``.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from operator import itemgetter
from typing import Any, Optional

from OpenGLContext import renderoptions
from OpenGLContext.passes import shaderfeatures, shapestate
from OpenGLContext.passes.shaderfeatures import CUTOUT_ALPHA_PARTS, CUTOUT_DEPTH
from OpenGLContext.scenegraph import rendermodes

__all__ = ['PASS_MEMOS', 'SHARED_MEMOS', 'CutoutDepthSelection', 'VariantSelection']

#: The attributes of a pass that say what its draws have left set on the program.
PASS_MEMOS: tuple[str, ...] = ('_zoneApplied', '_reflection_applied', '_probe_applied')

#: The attributes of a pass that say what its draws have left in a shared uniform block (the
#: light mask, the local fog, the clip planes).  Every program reads that state, so a switch
#: of program leaves these as they are.
SHARED_MEMOS: tuple[str, ...] = ('_lightsOffApplied', '_localFogApplied', '_clipApplied')


_STALE = object()

#: What each memo is set to for a program whose state it no longer describes: a value no
#: draw leaves it at, so that the next draw sets the state it wants and the memo with it.
STALE_MEMOS: dict[str, Any] = {'_zoneApplied': _STALE, '_reflection_applied': _STALE, '_probe_applied': _STALE}


class VariantSelection:
    """Which lit program each draw of one run is made with, and the switch between them"""

    def __init__(self, owner: Any, shader: Any) -> None:
        self.owner = owner
        self.shader = shader
        self._frame = shaderfeatures.frame_needs(
            environment_zones=bool(getattr(getattr(owner, 'zonePlanner', None), 'environmentZones', ())),
            own_zone_probes=bool(getattr(owner, 'environmentZonesHaveProbes', lambda: False)()),
            probe_grid=bool(getattr(owner, '_probeGridActive', False)),
            vertex_lighting=renderoptions.option_choice(owner, 'drawing.vertexLighting'))
        self._by_needs: dict[frozenset[str], Any] = {}
        self._by_node: dict[Any, Any] = {}
        self._baseline: Optional[tuple[Any, ...]] = None
        self._saved: dict[Any, tuple[Any, ...]] = {}
        self._current = shader.variant
        self.used: list[Any] = []
        self._begun = False

    @classmethod
    def for_pass(cls, owner: Any, shader: Any, picking: bool) -> Optional[VariantSelection]:
        """The selection for a run of ``owner``'s opaque draws, or None where they use one program

        One program serves a program that is not automatic, a pass that is writing object
        ids for picking, and a frame with texture projectors, whose uniforms are set on the
        one program the frame is set up on.
        """
        if (picking or not getattr(shader, 'automatic', False)
                or not hasattr(shader, 'variant_for') or shader.program_set
                or getattr(owner, 'castProjectors', None)):
            return None
        if shader.variant is None:
            return None
        return cls(owner, shader)

    # -- which variant ------------------------------------------------------
    def _variant_for(self, needs: frozenset[str]) -> Any:
        found = self._by_needs.get(needs)
        if found is None:
            found = self._by_needs[needs] = self.shader.variant_for(needs | self._frame)
            if found not in self.used:
                self.used.append(found)
                if self._begun:
                    self._prepare_late(found)
        return found

    def _prepare_late(self, variant: Any) -> None:
        """Give ``variant``, first asked for after :meth:`begin`, the frame's state

        It holds what was last drawn with it, which may be a zone's capture or an earlier frame. The copy of the
        full program's values includes what that program's last draw was handed, so the memos are stale.
        """
        if variant is self.shader.base_variant:
            return
        self.shader.prepare_variants((variant,))
        self._saved[variant] = tuple(STALE_MEMOS[name] for name in PASS_MEMOS)

    def variant_for_needs(self, needs: frozenset[str]) -> Any:
        """The variant a draw needing the parts ``needs`` is made with"""
        return self._variant_for(needs)

    def order_key(self) -> tuple[Any, ...]:
        """A value that is the same while the same shapes are given the same variants: what an order of shapes by
        program was made under
        """
        return (self._frame, getattr(self.shader, 'variants_version', 0))

    def needs_seen(self) -> frozenset[frozenset[str]]:
        """The parts the shapes asked about so far need, for :meth:`note` to ask again for an order that is kept"""
        return frozenset(self._by_needs)

    def note(self, needs: Iterable[frozenset[str]]) -> None:
        """Make the variants for ``needs`` in use, as asking about the shapes that need them does"""
        for each in needs:
            self._variant_for(each)

    def variant_of(self, node: Any) -> Any:
        """The variant a draw of ``node`` is made with; None for a node that draws with a program of its own"""
        if getattr(getattr(node, 'geometry', None), 'drawsOwnProgram', False):
            return None
        found = self._by_node.get(node)
        if found is None:
            found = self._by_node[node] = self._variant_for(shaderfeatures.shape_needs(node))
        return found

    def variant_of_group(self, group: Any) -> Any:
        """The variant an instanced group is made with: the parts any of its members needs"""
        stamp = shapestate.generation()
        held = group.needs
        if held is not None and held[0] == stamp:
            return self._variant_for(held[1])
        needs: frozenset[str] = frozenset()
        seen: set[Any] = set()
        for member in group.members:
            appearance = getattr(member[5], 'drawnAppearance', None)
            if appearance in seen:
                continue
            seen.add(appearance)
            needs |= shaderfeatures.shape_needs(member[5])
        group.needs = (stamp, needs)
        return self._variant_for(needs)

    def program_key(self, record: Sequence[Any]) -> Any:
        """What groups ``record`` with the shapes drawn by the same program, for the sort"""
        return self.variant_of(record[5])

    def ordered(self, singles: Sequence[Any]) -> list[Any]:
        """``singles``, ``(index, record)`` pairs, with the shapes of one program together

        The programs come in the order their first shape does, and a shape with a blend or
        depth state of its own stays after the others.
        """
        rank: dict[Any, int] = {}
        keyed = []
        moded = rendermodes.mode_memo()
        for item in singles:
            record = item[1]
            program = rank.setdefault(self.program_key(record), len(rank))
            keyed.append(((moded(getattr(record[5], 'appearance', None)), program), item))
        keyed.sort(key=itemgetter(0))
        return [item for _key, item in keyed]

    def grouped(self, groups: Iterable[Any]) -> list[Any]:
        """Instanced ``groups`` with those drawn by one program together, in the order each program first appears"""
        rank: dict[Any, int] = {}
        keyed = []
        for group in groups:
            variant = self.variant_of_group(group)
            rank.setdefault(variant, len(rank))
            keyed.append((rank[variant], group))
        keyed.sort(key=lambda item: item[0])
        return [group for _rank, group in keyed]

    # -- the switch ----------------------------------------------------------
    def begin(self) -> None:
        """Give every variant in use the state the frame set up, and note the memos each starts from

        Called once the base program holds what the draws start from, before the first;
        a second call changes nothing.
        """
        if self._begun:
            return
        self._begun = True
        self.shader.prepare_variants(self.used)
        self._baseline = self._memos()
        self._current = self.shader.variant

    def select(self, variant: Any) -> Optional[int]:
        """Draw with ``variant`` from here on; the program

        A variant of None is a draw that uses no lit program, which leaves the current one.
        """
        if variant is None or variant is self._current:
            current: Optional[int] = self.shader.program
            return current
        self._saved[self._current] = self._memos()
        program: Optional[int] = self.shader.select_variant(variant)
        self._restore(self._saved.get(variant, self._baseline))
        self._current = variant
        return program

    def finish(self) -> None:
        """Put the base program back with the memos it was left with"""
        base = self.shader.base_variant
        if base is not None:
            self.select(base)
        # A variant is left as its last draw set it, and the next frame's first draw by the
        # full program must set what it wants where a variant's state was not the baseline.
        for variant, held in self._saved.items():
            if variant is base:
                continue
            for name, value, start in zip(PASS_MEMOS, held, self._baseline or held, strict=True):
                if value is not start and value != start:
                    setattr(self.owner, name, STALE_MEMOS[name])

    def _memos(self) -> tuple[Any, ...]:
        return tuple(getattr(self.owner, name, None) for name in PASS_MEMOS)

    def _restore(self, held: Optional[tuple[Any, ...]]) -> None:
        if held is None:
            return
        for name, value in zip(PASS_MEMOS, held, strict=True):
            setattr(self.owner, name, value)



class CutoutDepthSelection(VariantSelection):
    """The programs of the depth pass of the alpha-masked surfaces: each ends once its alpha test is made

    A shape is drawn with the program holding the parts that decide its alpha (its test, and the layers and maps
    it is read through) and ending the fragment shader after the test, so the lighting, shadows and reflections
    its lit program holds are not in it and a hole in a leaf costs the colour map's read alone.
    """

    def __init__(self, owner: Any, shader: Any) -> None:
        super().__init__(owner, shader)
        self._frame = frozenset()

    @classmethod
    def for_depth(cls, owner: Any, shader: Any) -> Optional[CutoutDepthSelection]:
        """The selection for the depth pass of ``owner``'s masked surfaces, or None where the lit program is one for all
        of them
        """
        if (not getattr(shader, 'automatic', False) or not hasattr(shader, 'variant_for') or shader.program_set
                or shader.variant is None):
            return None
        return cls(owner, shader)

    def _variant_for(self, needs: frozenset[str]) -> Any:
        return super()._variant_for((needs & CUTOUT_ALPHA_PARTS) | {CUTOUT_DEPTH})
