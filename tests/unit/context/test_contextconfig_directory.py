"""The per-user application data directory"""

import os

from OpenGLContext import contextconfig, userpaths


def test_a_directory_another_process_made_meanwhile_is_used(tmp_path, monkeypatch):
    monkeypatch.setattr(userpaths, 'appdatadirectory', lambda: str(tmp_path))
    make = os.mkdir

    def made_by_the_other_first(path, *args, **named):
        make(path, *args, **named)
        raise FileExistsError(17, 'File exists', path)

    monkeypatch.setattr(os, 'mkdir', made_by_the_other_first)
    path = os.path.join(str(tmp_path), 'OpenGLContext')
    assert contextconfig.ContextConfigMixin.getUserAppDataDirectory() == path


def test_a_directory_that_is_not_there_is_made(tmp_path, monkeypatch):
    monkeypatch.setattr(userpaths, 'appdatadirectory', lambda: str(tmp_path / 'config'))
    path = contextconfig.ContextConfigMixin.getUserAppDataDirectory()
    assert os.path.isdir(path)
