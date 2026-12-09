"""Drivers that fault on a recording the specification allows, and what the device records for them.

A quirk is a row of :data:`QUIRKS`: the driver it is for (``VkPhysicalDeviceDriverProperties.driverID`` and the driver
versions affected), the name the device tests, the reason and the evidence.  :func:`quirks_for` names the rows that hold for a
device from its identity, so a made-up identity selects them in a test and a driver that fixes the fault is retired by
setting ``fixed_in`` on its row.  :func:`override` applies ``OPENGLCONTEXT_VULKAN_QUIRKS``.  No Vulkan call is made here.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import NamedTuple, Optional

__all__ = ['COLOUR_AFTER_COLOURLESS', 'INTEL_PROPRIETARY_WINDOWS', 'QUIRKS', 'QUIRKS_VARIABLE', 'Identity', 'Quirk', 'grown_extent',
           'intel_windows_version', 'needs_dummy_colour', 'override', 'quirks_for']

#: Names the quirks to force on (``name``) or off (``-name``), joined by ``,``; with it unset the table decides.
QUIRKS_VARIABLE = 'OPENGLCONTEXT_VULKAN_QUIRKS'

#: A pass with colour attachments and no depth attachment, begun after a pass of the same command buffer with no colour attachment.
COLOUR_AFTER_COLOURLESS = 'colour-after-colourless'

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
    Quirk(COLOUR_AFTER_COLOURLESS, INTEL_PROPRIETARY_WINDOWS,
          'a pass with colour attachments and no depth attachment takes an access violation inside the driver at vkCmdBeginRendering '
          'when the pass before it in the command buffer had no colour attachment.  Intel UHD 630, driver 31.0.101.2114 (Vulkan 1.3.215), '
          'five runs of each: a depth-only pass then a colour-only pass crashes 5 of 5, also with every optional member of the '
          'VkRenderingInfo null; a colour-only pass alone, a colour and depth pass then a colour-only pass, two colour-only passes, '
          'a depth-only pass and a submit before the colour-only pass, a read-only depth attached to the colour-only pass, and a '
          'dummy colour attachment on the depth-only pass do not crash.  The validation layer reports nothing.'),
)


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


def needs_dummy_colour(active: Iterable[str], colour_attachments: int) -> bool:
    """Whether a pass with ``colour_attachments`` colour attachments is given a dummy one, on a device with the quirks ``active``.

    Every pass with none is, so that no pass of the command buffer is the colourless pass that precedes a colour-only one.
    """
    return COLOUR_AFTER_COLOURLESS in active and colour_attachments == 0


def grown_extent(held: Optional[tuple[int, int]], wanted: tuple[int, int]) -> tuple[int, int]:
    """The size of a dummy image that covers ``wanted``: ``held`` where it does, otherwise the larger of each side and each side doubled."""
    if held is not None and held[0] >= wanted[0] and held[1] >= wanted[1]:
        return held
    if held is None:
        return wanted
    return max(wanted[0], held[0] * 2), max(wanted[1], held[1] * 2)
