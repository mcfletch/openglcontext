"""The tests of a tier, chosen from what each one costs to run.

A tier is a budget of seconds and a limit under which a test counts as cheap.
:func:`choose` takes the tests a run collected and the cost table, and keeps,
in this order, as far as the budget reaches:

1. every test that costs no more than the cheap limit;
2. the cheapest test of each file not yet represented, cheapest files first,
   so that every module is imported and something in it runs;
3. the tests of the table's *reach*, in its order: those that run the most
   code nothing before them ran, for the seconds they cost;
4. the rest in an order fixed by a hash of their ids and the seed, skipping
   any that no longer fits.

The costs are the seconds each test took in a recorded run (setup, call and
teardown together), kept in ``tests/test-costs.json`` and written by
``pytest --record-costs tests/test-costs.json``.  A test that cost
:data:`LISTED` seconds or more has an entry of its own; the cheaper tests of a
file are one entry, their mean.  A test with no entry costs its file's mean
where the file has one, the mean of its file's listed tests where it has
none, and :data:`UNKNOWN_COST` where the table knows nothing of its file.

A module or class fixture is set up by the first test that asks for it, and
its seconds are that test's.  :func:`split_setup` takes the setup of each test
above its file's median as the file's *overhead*, which the first test chosen
from the file pays, so a file whose tests share an expensive fixture is not
costed by the test that happened to run first.

The reach is chosen from a coverage run that recorded which test ran each
line, by ``scripts/coverage_pass.py --reach``.

The plugin (:mod:`OpenGLContext.testing.plugin`) adds ``--tier``, which
deselects what a tier leaves out, ``--tier-costs`` naming another table,
``--tier-seed`` choosing another sample, and ``--record-costs``.  See
docs/testing.rst, *Tiers*.  No GL.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Optional

from OpenGLContext import atomicfiles

__all__ = ['bare_id', 'Tier', 'TIERS', 'LISTED', 'UNKNOWN_COST', 'CostTable', 'tier', 'choose', 'split_setup', 'read_costs', 'write_costs', 'write_table']

#: The seconds at or over which a test has an entry of its own in the table.
LISTED = 0.1

#: The seconds a test costs when the table knows nothing of its file.
UNKNOWN_COST = 0.05


@dataclass(frozen=True)
class Tier:
    """A budget in seconds of recorded cost, the cost at or under which every test is kept, and the most a test of the sample
    beyond those may cost."""

    budget: float
    cheap: float = 0.0
    dearest: float = math.inf


#: ``canary`` is about a minute run in one process: each file's cheapest test, then the reach.  ``commit`` is about fifteen
#: minutes across ten workers: every test under half a second and a sample of the rest of a minute or less, the cost recorded
#: under a parallel run's load.  ``full`` is every test.
TIERS: dict[str, Optional[Tier]] = {
    'canary': Tier(budget=45.0),
    'commit': Tier(budget=8000.0, cheap=0.5, dearest=60.0),
    'full': None,
}


def tier(name: str) -> Optional[Tier]:
    """The :class:`Tier` called ``name``, ``None`` for ``full``; a ``ValueError`` naming it for any other."""
    try:
        return TIERS[name]
    except KeyError:
        raise ValueError('there is no test tier %r: the tiers are %s' % (name, ', '.join(TIERS))) from None


def bare_id(nodeid: str) -> str:
    """``nodeid`` without the ``@group`` that a ``--dist loadgroup`` run ends the id of a grouped test with."""
    end = nodeid.rfind(']')
    return nodeid[:end + 1] if end >= 0 else nodeid.split('@', 1)[0]


def _file(nodeid: str) -> str:
    return nodeid.split('::', 1)[0]


@dataclass
class CostTable:
    """Each test that cost :data:`LISTED` seconds or more, by id, the mean of the cheaper tests of each file, each file's overhead, and
    the ids of the reach, those a tier takes first at the front."""

    tests: dict[str, float] = field(default_factory=dict)
    files: dict[str, float] = field(default_factory=dict)
    overheads: dict[str, float] = field(default_factory=dict)
    reach: list[str] = field(default_factory=list)
    _listed_means: dict[str, float] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        listed: dict[str, list[float]] = defaultdict(list)
        for nodeid, seconds in self.tests.items():
            listed[_file(nodeid)].append(seconds)
        self._listed_means = {name: sum(found) / len(found) for name, found in listed.items()}

    def cost(self, nodeid: str) -> float:
        """The seconds ``nodeid`` costs: its entry, its file's mean, the mean of its file's listed tests, or :data:`UNKNOWN_COST`."""
        nodeid = bare_id(nodeid)
        if nodeid in self.tests:
            return self.tests[nodeid]
        name = _file(nodeid)
        if name in self.files:
            return self.files[name]
        return self._listed_means.get(name, UNKNOWN_COST)

    def overhead(self, nodeid: str) -> float:
        """The seconds of setup the first test chosen from ``nodeid``'s file pays for the tests of the file."""
        return self.overheads.get(_file(nodeid), 0.0)

    @classmethod
    def measured(cls, spent: Mapping[str, float], overheads: Optional[Mapping[str, float]] = None) -> CostTable:
        """The table of a run that measured ``spent`` seconds by test id and ``overheads`` by file."""
        return cls().updated(spent, overheads)

    def updated(self, spent: Mapping[str, float], overheads: Optional[Mapping[str, float]] = None) -> CostTable:
        """This table with the tests ``spent`` measured: their entries replaced, the cheap mean of each file they are in made from the
        cheap tests measured there, and the overhead of each such file the one ``overheads`` gives, none where it gives none; the
        entries of tests and files not measured are kept."""
        spent = {bare_id(nodeid): seconds for nodeid, seconds in spent.items()}
        tests = {nodeid: seconds for nodeid, seconds in self.tests.items() if nodeid not in spent}
        cheap: dict[str, list[float]] = defaultdict(list)
        for nodeid, seconds in spent.items():
            if seconds >= LISTED:
                tests[nodeid] = float(seconds)
            else:
                cheap[_file(nodeid)].append(float(seconds))
        files = dict(self.files)
        for name, found in cheap.items():
            files[name] = sum(found) / len(found)
        given = overheads or {}
        kept = {name: seconds for name, seconds in self.overheads.items() if name not in {_file(nodeid) for nodeid in spent}}
        kept.update({name: float(seconds) for name, seconds in given.items() if seconds > 0})
        return CostTable(tests, files, kept, list(self.reach))


def choose(collected: Iterable[str], table: CostTable, *, budget: float, cheap: float = 0.0, dearest: float = math.inf,
           seed: int = 0) -> list[str]:
    """The ids of ``collected`` a tier of ``budget`` seconds keeps, in the order they were collected: every test at or under
    ``cheap``, each file's cheapest test, the tests of the table's reach, and a sample of the rest at or under ``dearest``."""
    names = list(collected)
    price = {name: table.cost(name) for name in names}
    kept: set[str] = set()
    paid: set[str] = set()
    spent = 0.0

    def costs(name: str) -> float:
        return price[name] + (0.0 if _file(name) in paid else table.overhead(name))

    def keep(name: str) -> None:
        nonlocal spent
        spent += costs(name)
        kept.add(name)
        paid.add(_file(name))

    for name in names:
        if price[name] <= cheap and spent + costs(name) <= budget:
            keep(name)
    cheapest: dict[str, str] = {}
    for name in names:
        held = cheapest.get(_file(name))
        if held is None or price[name] < price[held]:
            cheapest[_file(name)] = name
    represented = {_file(name) for name in kept}
    for name in sorted(cheapest.values(), key=lambda name: (costs(name), name)):
        if _file(name) not in represented and spent + costs(name) <= budget:
            keep(name)
    collected_as = {bare_id(name): name for name in names}
    reach = [collected_as[name] for name in table.reach if name in collected_as]
    for name in (*reach, *sorted(names, key=lambda name: _order(name, seed))):
        if name not in kept and price[name] <= dearest and spent + costs(name) <= budget:
            keep(name)
    return [name for name in names if name in kept]


def split_setup(phases: Mapping[str, Mapping[str, float]]) -> tuple[dict[str, float], dict[str, float]]:
    """``(spent, overheads)`` from the seconds of each test's ``setup``, ``call`` and ``teardown``: each test's seconds with its setup
    held to its file's median setup, and each file's setup above that median, the most any one test of it paid, where that is more
    than nothing."""
    setups: dict[str, list[float]] = defaultdict(list)
    for nodeid, phase in phases.items():
        setups[_file(nodeid)].append(float(phase.get('setup', 0.0)))
    medians = {name: sorted(found)[len(found) // 2] for name, found in setups.items()}
    spent: dict[str, float] = {}
    overheads: dict[str, float] = {}
    for nodeid, phase in phases.items():
        name = _file(nodeid)
        setup = float(phase.get('setup', 0.0))
        spent[nodeid] = min(setup, medians[name]) + float(phase.get('call', 0.0)) + float(phase.get('teardown', 0.0))
        above = setup - medians[name]
        if above > 0:
            overheads[name] = max(overheads.get(name, 0.0), above)
    return spent, overheads


def _order(nodeid: str, seed: int) -> bytes:
    return hashlib.blake2b(('%d:%s' % (seed, nodeid)).encode('utf-8'), digest_size=8).digest()


def read_costs(path: Path | str) -> CostTable:
    """The cost table at ``path``; an empty one where there is none."""
    try:
        with open(path, encoding='utf-8') as source:
            found = json.load(source)
    except FileNotFoundError:
        return CostTable()
    tests, files, overheads = ({str(name): float(seconds) for name, seconds in found.get(part, {}).items()}
                               for part in ('tests', 'files', 'overheads'))
    return CostTable(tests, files, overheads, [str(name) for name in found.get('reach', [])])


def write_costs(path: Path | str, spent: Mapping[str, float], *, overheads: Optional[Mapping[str, float]] = None,
                merge: bool = False) -> CostTable:
    """Write the table of the ``spent`` seconds by test id and the ``overheads`` by file to ``path``, in hundredths of a second sorted
    by name, and return it; ``merge`` updates the table already there (:meth:`CostTable.updated`) in place of starting a new one."""
    table = (read_costs(path) if merge else CostTable()).updated(spent, overheads)
    write_table(path, table)
    return table


def write_table(path: Path | str, table: CostTable) -> None:
    """Write ``table`` to ``path``, one entry a line, so that a change to it reads as a difference of the entries that changed."""
    text = json.dumps({
        'tests': {name: round(table.tests[name], 2) for name in sorted(table.tests)},
        'files': {name: round(table.files[name], 3) for name in sorted(table.files)},
        'overheads': {name: round(table.overheads[name], 2) for name in sorted(table.overheads)},
        **({'reach': table.reach} if table.reach else {}),
    }, indent=0)
    atomicfiles.write_text(str(path), text + '\n')
