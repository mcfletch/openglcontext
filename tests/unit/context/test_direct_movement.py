"""The keyboard steps and turns of OpenGLContext.move.direct, on a real view platform."""
from types import SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.move.direct import Direct
from OpenGLContext.move.viewplatform import ViewPlatform


@pytest.fixture
def mover():
    direct = Direct.__new__(Direct)    # its __init__ binds the keys of a context
    direct.platform = ViewPlatform(position=(0, 0, 10), orientation=(0, 1, 0, 0))
    direct.redraws = 0

    def redraw(_force=0):
        direct.redraws += 1
    direct.context = SimpleNamespace(triggerRedraw=redraw)
    return direct


@pytest.mark.parametrize('command, moved', [
    ('forward', (0, 0, -0.5)), ('backward', (0, 0, 0.5)), ('left', (-0.5, 0, 0)), ('right', (0.5, 0, 0)), ('up', (0, 0.5, 0)),
    ('down', (0, -0.5, 0))])
def test_a_step_is_half_a_unit_along_an_axis_of_the_view(mover, command, moved):
    before = np.array(mover.platform.position[:3])
    getattr(mover, command)(None)
    assert np.array(mover.platform.position[:3]) - before == pytest.approx(moved, abs=1e-6)
    assert mover.redraws == 1


@pytest.mark.parametrize('there, back', [('turnleft', 'turnright'), ('turnup', 'turndown')])
def test_a_turn_and_its_opposite_leave_the_view_as_it_was(mover, there, back):
    start = mover.platform.quaternion.matrix()
    getattr(mover, there)(None)
    assert not np.allclose(mover.platform.quaternion.matrix(), start, atol=1e-3)
    getattr(mover, back)(None)
    assert np.allclose(mover.platform.quaternion.matrix(), start, atol=1e-5)
    assert mover.redraws == 2


def test_a_step_after_eight_turns_to_the_left_goes_along_minus_x_and_minus_z(mover):
    for _ in range(8):
        mover.turnleft(None)    # 1/32 of a half turn each: 45 degrees
    mover.forward(None)
    assert mover.platform.position[:3] == pytest.approx((-0.3536, 0, 10 - 0.3536), abs=1e-3)


def test_straighten_brings_the_horizon_level_again(mover):
    mover.turnup(None)
    mover.straighten(None)
    assert np.allclose(mover.platform.quaternion.matrix(), np.identity(4), atol=1e-5)


def test_faster_and_slower_change_the_step(mover):
    mover.faster(None)
    mover.faster(None)
    mover.slower(None)
    mover.forward(None)
    assert mover.platform.position[2] == pytest.approx(10 - 0.75)
