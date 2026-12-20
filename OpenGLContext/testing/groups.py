"""The scheduler of a ``--dist loadgroup`` run, which carries on past a worker that dies.

A ``loadgroup`` run hands out work a group at a time: the tests of one
``xdist_group`` mark, or one test with none. pytest-xdist's own scheduler
loses the run when a worker dies, a crash or a pytest-timeout ending the
process, in three ways this one does not:

- the test the worker died in is queued again, and kills the worker that
  takes it, until xdist stops replacing workers;
- the replacement is given one group, and a worker runs a test only once it
  holds the next one or has been told to stop. A group of one test, with
  nothing more to give, leaves the replacement waiting and the run with it;
- a second death while the replacement is still collecting gives work to a
  worker with no collection yet, and the run ends in an internal error.

Here the test a worker died in counts as run (xdist has already reported it
failed), every worker given work holds two tests or has been told to stop,
and a worker is given nothing until its collection is in.
:mod:`OpenGLContext.testing.plugin` makes it the scheduler of every
``loadgroup`` run.
"""
from __future__ import annotations

from typing import Any

from xdist.scheduler import LoadGroupScheduling

__all__ = ['GroupScheduling', 'scheduler_for']

#: A worker runs a test once it holds the test after it, which decides the
#: teardown of the fixtures the two do not share.
RUNNABLE = 2


class GroupScheduling(LoadGroupScheduling):
    """``LoadGroupScheduling`` that survives a worker's death."""

    def remove_node(self, node: Any) -> str | None:
        """The test ``node`` died in, or None where it finished its work."""
        workload = self.assigned_work.pop(node)
        crashed: str | None = next(
            (nodeid for unit in workload.values() for nodeid, done in unit.items() if not done),
            None,
        )
        if crashed is None:
            return None
        workload[self._split_scope(crashed)][crashed] = True
        self.workqueue.update(
            (scope, unit) for scope, unit in workload.items() if not all(unit.values())
        )
        for other in self.nodes:
            self._reschedule(other)
        return crashed

    def _reschedule(self, node: Any) -> None:
        """Give ``node`` work until it can run, or tell it to stop where none is left."""
        if node.shutting_down or node not in self.registered_collections:
            return
        super()._reschedule(node)
        while self.workqueue and self._pending_of(self.assigned_work[node]) < RUNNABLE:
            self._assign_work_unit(node)
        if not self.workqueue and not node.shutting_down:
            node.shutdown()


def scheduler_for(config: Any, log: Any) -> GroupScheduling | None:
    """The scheduler of a ``loadgroup`` run, or None for another distribution."""
    if config.getvalue('dist') != 'loadgroup':
        return None
    return GroupScheduling(config, log)
