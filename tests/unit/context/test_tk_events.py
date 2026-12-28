"""The engine's events made from Tk's (OpenGLContext.events.tkevents), from the fields of a Tk event and with no Tk."""
from types import SimpleNamespace

import pytest

from OpenGLContext.events import tkevents
from OpenGLContext.events.mouseevents import WHEEL_DOWN, WHEEL_UP


def tk(**named):
    return SimpleNamespace(**{'state': 0, 'x': 30, 'y': 20, 'num': 1, 'keysym': 'a', 'char': 'a', **named})


@pytest.fixture
def context():
    return SimpleNamespace(currentPass='the pass', getViewPort=lambda: (640, 480))


@pytest.mark.parametrize('state, modifiers', [
    (0, (False, False, False)), (tkevents.SHIFT_FLAG, (True, False, False)), (tkevents.CTRL_FLAG, (False, True, False)),
    (tkevents.ALT_FLAG, (False, False, True)), (tkevents.CAPS_LOCK_FLAG | tkevents.NUM_LOCK_FLAG, (False, False, False)),
    (tkevents.SHIFT_FLAG | tkevents.ALT_FLAG, (True, False, True)), ('??', (False, False, False))])
def test_the_modifiers_are_shift_control_and_alt(state, modifiers):
    assert tkevents.modifiersOf(tk(state=state)) == modifiers


@pytest.mark.parametrize('keysym, char, name', [
    ('Return', '\r', '<return>'), ('KP_Enter', '\r', '<return>'), ('Prior', '', '<pageup>'), ('q', 'q', 'q'), ('F13', '', '<F13>')])
def test_a_key_is_named_by_its_keysym_then_its_character(keysym, char, name, context):
    assert tkevents.keyName(tk(keysym=keysym, char=char)) == name
    event = tkevents.tkKeyboardEvent(context, tk(keysym=keysym, char=char, state=tkevents.CTRL_FLAG), state=1)
    assert (event.name, event.state, event.modifiers) == (name, 1, (False, True, False))


def test_a_keypress_is_the_character_typed(context):
    event = tkevents.tkKeypressEvent(context, tk(keysym='A', char='A', state=tkevents.SHIFT_FLAG))
    assert (event.name, event.modifiers, event.renderingPass) == ('A', (True, False, False), 'the pass')


@pytest.mark.parametrize('num, button', [(1, 0), (2, 2), (3, 1), (8, 8)])
def test_a_button_has_the_engines_number_and_a_point_counted_from_the_bottom(num, button, context):
    event = tkevents.tkMouseButtonEvent(context, tk(num=num), state=0)
    assert (event.button, event.state, event.getPickPoint()) == (button, 0, (30, 460))


@pytest.mark.parametrize('turn', [WHEEL_UP, WHEEL_DOWN])
def test_a_wheel_notch_is_the_button_it_was_made_with(turn, context):
    event = tkevents.tkWheelEvent(context, tk(), button=turn, state=1)
    assert (event.button, event.state, event.getPickPoint()) == (turn, 1, (30, 460))


def test_a_move_names_the_buttons_held(context):
    held = tkevents.LEFT_DOWN_FLAG | tkevents.MIDDLE_DOWN_FLAG | tkevents.SHIFT_FLAG
    event = tkevents.tkMouseMoveEvent(context, tk(state=held))
    assert (event.buttons, event.modifiers, event.getPickPoint()) == ((0, 2), (True, False, False), (30, 460))
    assert tkevents.tkMouseMoveEvent(context, tk(state='??')).buttons == ()
