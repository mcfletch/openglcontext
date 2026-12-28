"""The handlers that tolerate a failure raise it under the pytest plugin."""
import types

import pytest

from OpenGLContext import strictfailures
from OpenGLContext.passes import _flat
from OpenGLContext.passes.layerguard import LayerGuard

pytest_plugins = ['pytester']


def _refuse():
    raise KeyError('a defect')


def test_the_plugin_switches_strictness_on():
    with pytest.raises(KeyError):
        strictfailures.release_or_log('a texture', _refuse)


def test_a_layer_raises_and_stays_on():
    guard = LayerGuard('a layer')
    with pytest.raises(KeyError):
        guard.run(_refuse)
    assert not guard.failed


def test_a_node_that_fails_to_draw_raises():
    flat = object.__new__(_flat.FlatPass)
    with pytest.raises(KeyError):
        try:
            _refuse()
        except Exception as err:
            flat.renderFailed('opaque', types.SimpleNamespace(), err)


def test_a_failure_nothing_raised_is_only_recorded():
    flat = object.__new__(_flat.FlatPass)
    flat.renderFailed('opaque', types.SimpleNamespace(), ValueError('nothing to draw with'))
    assert len(flat.failures) == 1


@pytest.mark.tolerates_failures
def test_a_marked_test_is_tolerant():
    guard = LayerGuard('a layer')
    guard.run(_refuse)
    assert guard.failed


def test_tolerating_restores_strictness():
    with strictfailures.tolerating():
        strictfailures.release_or_log('a texture', _refuse)
    with pytest.raises(KeyError):
        strictfailures.release_or_log('a texture', _refuse)


def test_the_plugin_leaves_an_application_tolerant(pytester):
    pytester.makepyfile(test_inner='''
        from OpenGLContext import strictfailures

        def test_on():
            assert strictfailures._strict

        import pytest
        @pytest.mark.tolerates_failures
        def test_off():
            assert not strictfailures._strict
    ''')
    pytester.runpytest_subprocess('-p', 'OpenGLContext.testing.plugin').assert_outcomes(passed=2)
