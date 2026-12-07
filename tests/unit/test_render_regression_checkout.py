"""The regression commands draw with, and stamp, the checkout they were imported from."""
import os
import subprocess
import sys

import pytest

from OpenGLContext.testing import renderregression as RR


def _decoy_checkout(root):
    """A directory that looks like another source checkout: a ``tests`` directory and an
    ``OpenGLContext`` package that cannot be imported"""
    package = root / 'OpenGLContext'
    package.mkdir(parents=True)
    (package / '__init__.py').write_text('raise RuntimeError("drawn with the checkout it was run from")\n')
    (root / 'tests').mkdir()
    return root


def test_a_drawing_process_imports_the_engine_its_parent_imported(tmp_path):
    decoy = _decoy_checkout(tmp_path / 'other-checkout')
    command = RR.module_command('OpenGLContext.bin.gltf_regression', ['--help'])
    env = dict(os.environ)
    proc = subprocess.run(command, cwd=str(decoy), env=env, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    assert 'oglc-gltf-regression' in proc.stdout


def test_a_drawing_process_is_told_its_module_and_arguments_as_python_m_tells_them():
    command = RR.module_command('OpenGLContext.bin.view', ['Duck.glb', '--capture', 'o.png'])
    assert command[0] == sys.executable
    assert command[-3:] == ['Duck.glb', '--capture', 'o.png']
    assert 'OpenGLContext.bin.view' in command


def test_the_provenance_names_the_checkout_the_engine_was_imported_from(tmp_path, monkeypatch):
    package_tree = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(RR.__file__))))
    if not os.path.exists(os.path.join(package_tree, '.git')):
        pytest.skip('the engine is not imported from a git checkout')
    expected = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=package_tree,
                              capture_output=True, text=True).stdout.strip()
    decoy = _decoy_checkout(tmp_path / 'other-checkout')
    subprocess.run(['git', 'init', '-q'], cwd=str(decoy), check=True)
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q',
                    '--allow-empty', '-m', 'decoy'], cwd=str(decoy), check=True)
    monkeypatch.chdir(decoy)
    assert RR.source_root() == str(decoy)
    assert RR.provenance(lambda: {})['git'].startswith(expected)
