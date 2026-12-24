"""The per-user application data directory"""

import os

from OpenGLContext import contextconfig, userpaths


def test_a_directory_another_process_made_meanwhile_is_used(tmp_path, monkeypatch):
    monkeypatch.setattr(userpaths, 'appdatadirectory', lambda: str(tmp_path))
    path = os.path.join(str(tmp_path), 'OpenGLContext')
    os.mkdir(path)
    # The other process makes it between the look and the making.
    monkeypatch.setattr(contextconfig.os.path, 'isdir', lambda name: False)
    assert contextconfig.ContextConfigMixin.getUserAppDataDirectory() == path


def test_a_directory_that_is_not_there_is_made(tmp_path, monkeypatch):
    monkeypatch.setattr(userpaths, 'appdatadirectory', lambda: str(tmp_path / 'config'))
    path = contextconfig.ContextConfigMixin.getUserAppDataDirectory()
    assert os.path.isdir(path)
