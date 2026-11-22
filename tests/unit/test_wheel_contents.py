"""What the wheel carries of the files the engine opens by path at run time.

A source checkout has every file in the package directory; a wheel has the ones
``[tool.setuptools.package-data]`` names. A shader whose extension is not named
is present in every test run and absent from every install.
"""
import fnmatch
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest
from setuptools import find_packages

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / 'OpenGLContext'
SHADERS = sorted(path.name for path in (PACKAGE / 'shaders').iterdir() if path.is_file())


def package_data():
    with (ROOT / 'pyproject.toml').open('rb') as handle:
        return tomllib.load(handle)['tool']['setuptools']['package-data']['OpenGLContext']


@pytest.mark.parametrize('name', SHADERS)
def test_every_shader_file_is_in_the_wheel(name):
    relative = f'shaders/{name}'
    assert any(fnmatch.fnmatch(relative, pattern) for pattern in package_data()), (
        f'{relative} is opened at run time and no package-data pattern names it')


def test_the_shaders_directory_holds_shaders():
    """The parametrised cases above are no check at all if the directory is found empty."""
    assert len(SHADERS) > 20


#: Directories of ``OpenGLContext`` holding Python files that are not packages:
#: the test modules the package keeps beside its source, and the packaging recipe
#: the demos ship as data (``demos/packaging/*`` in package-data).
NOT_PACKAGES = frozenset(['OpenGLContext/tests', 'OpenGLContext/demos/packaging'])

#: The packages the render API and its backends are made of.
RENDER_PACKAGES = (
    'OpenGLContext.render',
    'OpenGLContext.renderapi',
    'OpenGLContext.renderapi.webgpu',
    'OpenGLContext.backends',
    'OpenGLContext.backends.common',
    'OpenGLContext.backends.gl',
    'OpenGLContext.backends.gl.compat',
    'OpenGLContext.backends.gles',
    'OpenGLContext.backends.webgpu',
    'OpenGLContext.backends.windowing',
)


def found_packages():
    with (ROOT / 'pyproject.toml').open('rb') as handle:
        find = tomllib.load(handle)['tool']['setuptools']['packages']['find']
    return set(find_packages(where=str(ROOT / find['where'][0]), include=find['include']))


@pytest.mark.parametrize('package', RENDER_PACKAGES)
def test_the_render_and_backend_packages_are_found_by_the_build(package):
    assert package in found_packages()


def test_every_directory_of_python_modules_is_a_package_or_named_here():
    """A directory with no ``__init__.py`` is left out of the wheel, modules and all."""
    missing = sorted(
        str(directory.relative_to(ROOT))
        for directory in PACKAGE.rglob('*')
        if directory.is_dir() and '__pycache__' not in directory.parts
        and any(directory.glob('*.py')) and not (directory / '__init__.py').exists()
        and str(directory.relative_to(ROOT)) not in NOT_PACKAGES)
    assert not missing, missing


def test_the_wgsl_shaders_are_all_in_one_directory_the_patterns_name():
    """A ``.wgsl`` file anywhere else would be matched by no ``shaders/*.wgsl`` pattern."""
    elsewhere = sorted(
        str(path.relative_to(PACKAGE)) for path in PACKAGE.rglob('*.wgsl')
        if path.parent != PACKAGE / 'shaders')
    assert not elsewhere, elsewhere


@pytest.mark.slow
def test_a_built_wheel_carries_the_backends_and_the_wgsl_shaders(tmp_path):
    """The patterns above describe the checkout; the wheel is what pip installs."""
    result = subprocess.run(
        [sys.executable, '-m', 'pip', 'wheel', '--no-deps', '--no-build-isolation',
         '-q', '-w', str(tmp_path), str(ROOT)],
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr[-4000:]
    (wheel,) = tmp_path.glob('*.whl')
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
    wanted = {f'OpenGLContext/shaders/{name}' for name in SHADERS if name.endswith('.wgsl')}
    for package in RENDER_PACKAGES:
        directory = PACKAGE.parent / package.replace('.', '/')
        wanted.update(
            str(path.relative_to(PACKAGE.parent)) for path in directory.glob('*.py'))
    assert any(name.endswith('.wgsl') for name in wanted)
    assert not wanted - names, sorted(wanted - names)
