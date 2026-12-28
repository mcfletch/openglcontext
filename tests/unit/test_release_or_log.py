"""``release_or_log``: one object's failed release does not stop the others."""
import logging

import pytest

from OpenGLContext import strictfailures


def test_release_is_called_with_its_arguments():
    seen = []
    strictfailures.release_or_log('a list', seen.extend, [1, 2])
    assert seen == [1, 2]


@pytest.mark.tolerates_failures
def test_a_failed_release_is_logged_and_not_raised(caplog):
    def refuse():
        raise RuntimeError('the driver refuses')

    with caplog.at_level(logging.DEBUG, logger=strictfailures.__name__):
        strictfailures.release_or_log('a texture', refuse)
    [record] = caplog.records
    assert record.levelno == logging.DEBUG
    assert record.getMessage() == 'releasing a texture failed'
    assert record.exc_info[1].args == ('the driver refuses',)
