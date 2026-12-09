"""Drivers that fault on a recording the specification allows, and what the device records for them.

A quirk is a row of :data:`QUIRKS`: the driver it is for (``VkPhysicalDeviceDriverProperties.driverID`` and the driver
versions affected), the name the device tests, the reason and the evidence.  :func:`quirks_for` names the rows that hold for a
device from its identity, so a made-up identity selects them in a test and a driver that fixes the fault is retired by
setting ``fixed_in`` on its row.  :func:`override` applies ``OPENGLCONTEXT_VULKAN_QUIRKS``.  No Vulkan call is made here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple, Optional

__all__ = ['COLOUR_ONLY_AFTER_DEPTH', 'INTEL_PROPRIETARY_WINDOWS', 'QUIRKS', 'QUIRKS_VARIABLE', 'RESET_RULE', 'RESET_SIZE',
           'Identity', 'PassSignature', 'PassTracker', 'Quirk', 'ResetRule', 'grown_extent', 'intel_windows_version', 'override', 'quirks_for']

#: Names the quirks to force on (``name``) or off (``-name``), joined by ``,``; with it unset the table decides.
QUIRKS_VARIABLE = 'OPENGLCONTEXT_VULKAN_QUIRKS'

#: A pass with one colour attachment and no depth attachment, begun after a pass with a depth attachment and another number of colour attachments.
COLOUR_ONLY_AFTER_DEPTH = 'colour-only-after-depth'

#: ``VK_DRIVER_ID_INTEL_PROPRIETARY_WINDOWS``.
INTEL_PROPRIETARY_WINDOWS = 5


class Identity(NamedTuple):
    """What a driver says it is: ``VkPhysicalDeviceDriverProperties.driverID`` and ``VkPhysicalDeviceProperties.driverVersion``."""

    driver_id: int
    driver_version: int


@dataclass(frozen=True)
class Quirk:
    """One fault of one driver."""

    name: str
    driver_id: int
    reason: str
    #: The first ``driverVersion`` that does not have the fault; ``None`` while no driver is known not to.
    fixed_in: Optional[int] = None

    def holds_for(self, identity: Identity) -> bool:
        """Whether ``identity`` is a driver this row is for."""
        return identity.driver_id == self.driver_id and (self.fixed_in is None or identity.driver_version < self.fixed_in)


def intel_windows_version(build: int, revision: int) -> int:
    """The ``driverVersion`` of Intel's Windows driver ``31.0.<build>.<revision>``: the build in the bits above 14 and the revision below."""
    return (build << 14) | revision


QUIRKS = (
    Quirk(COLOUR_ONLY_AFTER_DEPTH, INTEL_PROPRIETARY_WINDOWS,
          'a pass with one colour attachment and no depth attachment takes an access violation inside the driver at vkCmdBeginRendering '
          'when an earlier pass of the command buffer had a depth attachment and a number of colour attachments other than one, and no pass '
          'with one colour attachment and a depth attachment came between.  Intel UHD 630, driver 31.0.101.2114 (Vulkan 1.3.215), three fresh '
          'processes of each: depth only, two colours and depth, and three colours and depth, then colour-only, crash 3 of 3 (ClearCoatTest at '
          'the composite of the order-independent transparency); a pass with two colours and no depth between them does not cure it; a pass '
          'with one colour and depth between them, a submit between them, and one colour and depth then colour-only do not crash; a pass with no '
          'draws, one colour attachment and one depth attachment, load and store DONT_CARE, recorded before the colour-only pass, cures it at the '
          'size of the passes (16x16 and 900x640).  The validation layer reports nothing.'),
)



class PassSignature(NamedTuple):
    """What a render pass has: how many colour attachments and whether a depth attachment."""

    colours: int
    depth: bool


@dataclass(frozen=True)
class ResetRule:
    """When :data:`COLOUR_ONLY_AFTER_DEPTH` records a reset pass.

    A command buffer is *tainted* by a pass that has a depth attachment and a number of colour attachments other than ``cured_by_colours``,
    and cured by a pass with a depth attachment and that number.  A pass with ``colours`` colour attachments and no depth attachment
    that is begun while the buffer is tainted is preceded by a reset pass.
    """

    colours: int = 1
    cured_by_colours: int = 1

    def taints(self, signature: 'PassSignature') -> bool:
        """Whether a pass with ``signature`` taints the command buffer."""
        return signature.depth and signature.colours != self.cured_by_colours

    def cures(self, signature: 'PassSignature') -> bool:
        """Whether a pass with ``signature`` cures it."""
        return signature.depth and signature.colours == self.cured_by_colours

    def resets_before(self, signature: 'PassSignature') -> bool:
        """Whether a pass with ``signature`` is the kind a reset pass precedes."""
        return not signature.depth and signature.colours == self.colours


#: The condition the reset pass is recorded under.
RESET_RULE = ResetRule()
#: The size of the reset pass's render area and of the images it draws into; ``None`` is the render area of the pass that follows it.
RESET_SIZE: Optional[tuple[int, int]] = None


class PassTracker:
    """Whether the command buffer is tainted, for the render passes of one command buffer in the order they begin.

    A device whose driver has :data:`COLOUR_ONLY_AFTER_DEPTH` makes one for each command buffer and asks :meth:`begin` of every render
    pass; where ``active`` is false it answers false and keeps nothing.  A submit ends the command buffer and its tracker.
    """

    def __init__(self, active: bool, rule: ResetRule = RESET_RULE) -> None:
        self.active = active
        self.rule = rule
        self.tainted = False

    def begin(self, following: PassSignature) -> bool:
        """Whether a reset pass is recorded before ``following``.  The reset pass cures the buffer, as a pass of the kind it is."""
        if not self.active:
            return False
        reset = self.tainted and self.rule.resets_before(following)
        if reset or self.rule.cures(following):
            self.tainted = False
        elif self.rule.taints(following):
            self.tainted = True
        return reset


def quirks_for(identity: Identity, table: tuple[Quirk, ...] = QUIRKS) -> frozenset[str]:
    """The names of the rows of ``table`` that hold for ``identity``."""
    return frozenset(each.name for each in table if each.holds_for(identity))


def override(found: frozenset[str], text: str, table: tuple[Quirk, ...] = QUIRKS) -> frozenset[str]:
    """``found`` with the names in ``text`` added, and those of them written ``-name`` removed; ``ValueError`` for a name no row has."""
    known = {each.name for each in table}
    result = set(found)
    for word in (part.strip().lower() for part in text.split(',')):
        if not word:
            continue
        name = word.lstrip('-')
        if name not in known:
            raise ValueError('%s names %s; the quirks are %s' % (QUIRKS_VARIABLE, name, ', '.join(sorted(known))))
        if word.startswith('-'):
            result.discard(name)
        else:
            result.add(name)
    return frozenset(result)


def grown_extent(held: Optional[tuple[int, int]], wanted: tuple[int, int]) -> tuple[int, int]:
    """The size of a reset pass's image that covers ``wanted``: ``held`` where it does, otherwise the larger of each side and each side doubled."""
    if held is not None and held[0] >= wanted[0] and held[1] >= wanted[1]:
        return held
    if held is None:
        return wanted
    return max(wanted[0], held[0] * 2), max(wanted[1], held[1] * 2)
