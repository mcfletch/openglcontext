"""``python -m OpenGLContext.bin.choosecontext``: its buttons choose a window system and save it."""
import math

import pytest

from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.events import synthetic
from OpenGLContext.testing.glcontext import gl_available

pytestmark = pytest.mark.skipif(not gl_available(), reason='no GL target available')

SIZE = (640, 480)
#: Where the camera stands before the buttons, and its vertical field of view.
DISTANCE, FIELD_OF_VIEW = 10.0, math.pi / 3
PREVIOUS, NEXT, SAVE = (-4.0, -0.8), (4.0, -0.8), (0.0, -0.8)


@pytest.fixture
def chooser(tmp_path, monkeypatch):
    from OpenGLContext.bin import choosecontext

    monkeypatch.setattr(choosecontext.ChoiceContext, 'getUserAppDataDirectory', classmethod(lambda cls: str(tmp_path)))
    context = choosecontext.ChoiceContext(ContextDefinition(windowsystem='offscreen', api='gl', size=SIZE))
    context.OnDraw(force=1)
    yield context
    context.windowsystem.release()


def click(context, where):
    """Press and release button 0 over the point ``where`` of the plane the buttons are in, and wait for each to be delivered."""
    scale = SIZE[1] / 2 / (DISTANCE * math.tan(FIELD_OF_VIEW / 2))
    x, y = SIZE[0] / 2 + where[0] * scale, SIZE[1] / 2 + where[1] * scale
    for state in (1, 0):
        synthetic.dispatch(context, {'type': 'mousebutton', 'button': 0, 'state': state,
                                     'x': int(x), 'y': int(y), 'pick': True})
        context.OnDraw(force=1)
        context.flushPendingPicks()
        context.OnDraw(force=1)


def shown(context):
    return ''.join(context.currentChoiceText.string)


def test_the_arrows_step_through_the_registered_window_systems(chooser):
    names = [name for _, name in chooser.choices]
    first = names.index(shown(chooser))
    click(chooser, NEXT)
    assert shown(chooser) == names[(first + 1) % len(names)]
    click(chooser, PREVIOUS)
    click(chooser, PREVIOUS)
    assert shown(chooser) == names[(first - 1) % len(names)]


def test_save_writes_the_choice_as_the_preference(chooser, tmp_path):
    click(chooser, NEXT)
    assert not (tmp_path / 'defaultcontext.txt').exists()
    click(chooser, SAVE)
    assert (tmp_path / 'defaultcontext.txt').read_text() == shown(chooser)
    assert chooser.getWindowSystemPreference() == shown(chooser)
    assert shown(chooser) in chooser.savedText.string[0]
