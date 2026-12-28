"""A context's session record and per-frame hooks, held without a window."""
from contextlib import nullcontext
from types import SimpleNamespace

from OpenGLContext import telemetry
from OpenGLContext.context import Context
from OpenGLContext.sessionhooks import SessionHooks


class _Session:
    def __init__(self, fails=False):
        self.calls, self.fails = [], fails

    def mark(self, name, /, **fields):
        self.calls.append(('mark', name, fields))

    def reached(self, name):
        return False

    def overdue(self, name):
        return True

    def close(self, reason):
        self.calls.append(('close', reason))
        if self.fails:
            raise OSError('disk full')


def _hooks(**context):
    changes = []
    made = SessionHooks(SimpleNamespace(**context), changed=lambda: changes.append(made.session))
    return made, changes


def test_with_no_session_a_mark_goes_nowhere_and_nothing_is_waited_for():
    hooks, _ = _hooks()
    hooks.mark('level-loaded', name='ztn')
    assert hooks.reached('x') is True
    assert hooks.overdue('x') is False


def test_marks_and_questions_go_to_the_session():
    hooks, _ = _hooks()
    hooks.session = session = _Session()
    hooks.mark('level-loaded', name='ztn')
    assert session.calls == [('mark', 'level-loaded', {'name': 'ztn'})]
    assert (hooks.reached('x'), hooks.overdue('x')) == (False, True)


def test_stopping_closes_the_session_and_says_so_even_where_closing_fails():
    hooks, changes = _hooks()
    hooks.session = session = _Session(fails=True)
    hooks.stop('quit')
    assert session.calls == [('close', 'quit')]
    assert hooks.session is None and changes == [None]
    hooks.stop()
    assert changes == [None]


def test_starting_ends_the_session_before_it(monkeypatch):
    hooks, changes = _hooks()
    hooks.session = first = _Session()
    second = _Session()

    def start(context, path, **named):
        hooks.session = second
        return second

    monkeypatch.setattr(telemetry, 'start', start)
    assert hooks.start('s.jsonl') is second
    assert first.calls == [('close', 'stopped')]
    assert changes == [None, second]


def test_install_holds_what_the_environment_asked_for(monkeypatch):
    hooks, _ = _hooks()
    session = _Session()
    monkeypatch.setattr(telemetry, 'install', lambda context: session)
    hooks.install()
    assert hooks.session is session


def test_the_queue_is_run_and_framed_where_there_is_one():
    framed = []
    queue = SimpleNamespace(run=lambda: 3, frame=lambda: framed.append(1))
    hooks, _ = _hooks(renderQueue=queue)
    assert hooks.run_queue() == 3
    hooks.run_frame_hooks()
    assert framed == [1]
    bare, _ = _hooks()
    assert bare.run_queue() == 0
    bare.run_frame_hooks()


def test_a_phase_is_charged_to_the_trace_where_there_is_one():
    named = []
    hooks, _ = _hooks(loopTrace=SimpleNamespace(phase=lambda name: named.append(name) or nullcontext()))
    with hooks.phase('render'):
        pass
    assert named == ['render']
    bare, _ = _hooks(loopTrace=None)
    with bare.phase('render'):
        pass


def test_closing_the_journals_finishes_the_stall_journal_and_asks_the_context_to_stop():
    """An application that overrides stopTelemetry is told the session ended."""
    closed = []
    context = SimpleNamespace(
        stallJournal=SimpleNamespace(close=lambda: closed.append('stall')), stopTelemetry=closed.append)
    Context.closeJournals(context, 'interrupted')
    assert closed == ['stall', 'interrupted']
    context.stallJournal = None
    Context.closeJournals(context, 'quit')
    assert closed == ['stall', 'interrupted', 'quit']
