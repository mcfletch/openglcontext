"""The session check that fails a run when a test leaves a Jolt world alive."""

import gc

import pytest

pytest.importorskip('pyjoltphysics')

from OpenGLContext.physics.service import Physics  # noqa: E402 only once the module is known to import
from OpenGLContext.physics.settings import PhysicsDefinition  # noqa: E402 only once the module is known to import
from tests.unit.conftest import live_worlds  # noqa: E402 only once the module is known to import


def test_a_service_held_after_its_test_is_a_live_world():
    held = Physics(PhysicsDefinition(mode='inline'))
    before = len(live_worlds())
    assert before >= 1
    held.close()
    del held
    gc.collect()
    assert len(live_worlds()) == before - 1


def test_no_world_is_alive_when_every_service_is_let_go():
    Physics(PhysicsDefinition(mode='inline')).close()
    gc.collect()
    held = len(live_worlds())
    Physics(PhysicsDefinition(mode='inline')).close()
    assert len(live_worlds()) == held
