"""The command line, ``help()`` and ``main()`` that a windowed demo command shares.

A demo is a plain object that holds no GL: ``KEYS`` (each key and what it does),
``children`` (the scene) and ``press(key, definition)``, which applies a key and
returns what it now is as one line. :func:`parser` is its command line, with
``--api`` and ``--size``; :func:`main` opens the window.
"""
from __future__ import annotations

import argparse
import logging
from collections.abc import Callable, Sequence
from typing import Any, ClassVar, Optional

from OpenGLContext import apioption

__all__ = ['Demo', 'main', 'parser', 'window_size']


class Demo:
    """The base of a demo: the keys and their listing."""

    #: Each key :meth:`press` answers, and what it does.
    KEYS: ClassVar[dict[str, str]] = {}

    @classmethod
    def help(cls) -> str:
        """The keys, one to a line."""
        return '\n'.join('  %s -- %s' % item for item in cls.KEYS.items())


def window_size(text: str) -> tuple[int, int]:
    """The width and height of a ``WxH`` string."""
    width, height = (int(part) for part in text.lower().split('x'))
    return width, height


def _size(text: str) -> str:
    try:
        window_size(text)
    except ValueError:
        raise argparse.ArgumentTypeError('%r is not WxH' % text) from None
    return text


def parser(prog: str, doc: Optional[str], demo: type[Demo], *, api: Optional[str] = 'vulkan',
           apis: Optional[Sequence[str]] = None, size: str = '1280x720') -> argparse.ArgumentParser:
    """The command line of ``prog``: the first paragraph of ``doc``, the demo's keys, ``--api`` and ``--size``.

    ``api`` is what ``--api`` is when it is not given (``None`` for the
    platform's default), and ``apis`` limits what it takes.
    """
    found = argparse.ArgumentParser(
        prog=prog, description=(doc or '').split('\n\n')[0], epilog='keys:\n' + demo.help(),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    found.add_argument('--size', default=size, type=_size, metavar='WxH', help='the window size in pixels')
    apioption.add_api_argument(found, choices=apis)
    found.set_defaults(api=api)
    return found


def main(options: argparse.Namespace, make: Callable[[], Any], *, prog: str, title: str, fields: dict[str, Any],
         step: Optional[Callable[[Any, float, float], bool]] = None) -> int:
    """Open a window on the demo ``make`` returns, with the context definition ``fields``.

    ``step(demo, elapsed, seconds)`` is called while the window is idle, with the
    time since the window opened and since the last call, and returns whether to
    draw again.
    """
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.events import systemtime
    from OpenGLContext.scenegraph import basenodes

    class DemoContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.demo = make()
            self.sg = basenodes.sceneGraph(children=self.demo.children)
            self._started = self._last = systemtime.systemTime()
            for key in self.demo.KEYS:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('%s\n%s' % (prog, self.demo.help()))

        def OnKey(self, event: Any) -> None:
            said = self.demo.press(event.name, self.contextDefinition)
            if said:
                print(said)
                self.triggerRedraw(True)

        def OnIdle(self, *arguments: Any) -> int:
            if step is None:
                return BaseContext.OnIdle(self, *arguments)
            now = systemtime.systemTime()
            moved = step(self.demo, now - self._started, now - self._last)
            self._last = now
            if moved:
                self.triggerRedraw(True)
            return int(moved)

    logging.basicConfig(level=logging.INFO)
    apioption.apply_api(options.api)
    width, height = window_size(options.size)
    DemoContext.ContextMainLoop(definition=ContextDefinition(
        title=title, size=(width, height), **{**apioption.definition_fields(options.api), **fields}))
    return 0
