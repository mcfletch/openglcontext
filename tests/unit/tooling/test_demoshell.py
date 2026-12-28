"""The parser, help text and window set-up that the demo commands share (``OpenGLContext.bin.demoshell``)."""
from typing import Any, ClassVar

import pytest

from OpenGLContext.bin import demoshell
from OpenGLContext.context import Context
from OpenGLContext.contextdefinition import ContextDefinition


class Lamp(demoshell.Demo):
    """A demo of one switch."""

    KEYS: ClassVar[dict[str, str]] = {'l': 'the lamp on and off'}

    def __init__(self) -> None:
        self.children: list[Any] = []
        self.on = False

    def press(self, key: str, definition: Any) -> str:
        self.on = not self.on
        return 'lamp %s' % ('on' if self.on else 'off')


def parsed(argv, **named):
    return demoshell.parser('oglc-lamp', 'A lamp.\n\nMore.', Lamp, **named).parse_args(argv)


def test_the_parser_has_the_size_and_draws_with_vulkan_by_default():
    options = parsed([])
    assert (options.api, options.size) == ('vulkan', '1280x720')
    assert parsed(['--api', 'gl', '--size', '64x32']).size == '64x32'


def test_a_demo_can_take_the_platforms_api_or_offer_only_some():
    assert parsed([], api=None).api is None
    with pytest.raises(SystemExit):
        parsed(['--api', 'gl'], apis=('vulkan', 'webgpu'))


def test_help_names_the_program_its_first_paragraph_and_its_keys(capsys):
    with pytest.raises(SystemExit):
        parsed(['--help'])
    said = capsys.readouterr().out
    assert 'oglc-lamp' in said and 'A lamp.' in said and 'More.' not in said
    assert '  l -- the lamp on and off' in said


def test_a_size_that_is_not_width_by_height_is_refused():
    assert demoshell.window_size('640X360') == (640, 360)
    with pytest.raises(SystemExit):
        parsed(['--size', '640'])


class Window:
    """What the demo's context uses of a Context, with no window."""

    def __init__(self) -> None:
        self.contextDefinition = ContextDefinition()
        self.handlers: dict[str, Any] = {}
        self.redraws = 0

    def addEventHandler(self, kind, name, function):
        self.handlers[name] = function

    def triggerRedraw(self, force):
        self.redraws += 1


def test_main_opens_a_window_of_the_size_and_api_and_hands_keys_to_the_demo(monkeypatch, capsys):
    opened: dict[str, Any] = {}
    monkeypatch.setattr(Context, 'ContextMainLoop', classmethod(lambda cls, definition: opened.update(cls=cls, definition=definition)))
    monkeypatch.setattr(demoshell.apioption, 'apply_api', lambda api: opened.update(applied=api))
    stepped: list[tuple[float, float]] = []

    def step(demo, elapsed, seconds):
        stepped.append((elapsed, seconds))
        return True

    options = parsed(['--size', '64x32'])
    assert demoshell.main(options, Lamp, prog='oglc-lamp', title='A lamp', fields={'bloom': True}, step=step) == 0
    definition = opened['definition']
    assert (definition.title, tuple(definition.size), definition.api, definition.bloom) == ('A lamp', (64, 32), 'vulkan', True)
    assert opened['applied'] == 'vulkan'
    window = Window()
    window.OnKey = lambda event: opened['cls'].OnKey(window, event)
    opened['cls'].OnInit(window)
    assert 'oglc-lamp' in capsys.readouterr().out
    window.handlers['l'](type('Event', (), {'name': 'l'})())
    assert window.demo.on and window.redraws == 1 and 'lamp on' in capsys.readouterr().out
    assert opened['cls'].OnIdle(window) == 1
    assert window.redraws == 2 and stepped[0][0] >= 0.0 and stepped[0][1] >= 0.0
