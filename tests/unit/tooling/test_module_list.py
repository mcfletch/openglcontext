"""The module list, ``docs/modules.rst``, made from the engine's docstrings."""
import pytest

from OpenGLContext.testing.paths import tests_root

ROOT = tests_root(__file__).parent

modulelist = pytest.importorskip(
    'docbuild.modulelist', reason='docbuild/ not in this checkout')


@pytest.fixture
def package(tmp_path):
    """A small package: two modules, one sub-package."""
    top = tmp_path / 'Engine'
    (top / 'part').mkdir(parents=True)
    (top / '__init__.py').write_text('"""An engine."""\n')
    (top / 'wheel.py').write_text(
        '"""A wheel, e.g. of a cart, turned by\n:func:`~Engine.axle.turn`. More."""\n')
    (top / 'part' / '__init__.py').write_text('"""Parts of an engine."""\n')
    (top / 'part' / 'cog.py').write_text("'''A ``cog`` of *teeth* and name_'''\n")
    return top


def test_every_module_of_the_engine_has_a_docstring():
    missing = [module.name for module in modulelist.modules(ROOT / 'OpenGLContext')
               if not module.summary]
    assert not missing, 'modules with no docstring: %s' % missing


def test_a_summary_is_the_first_sentence(package):
    found = {module.name: module.summary for module in modulelist.modules(package)}
    assert found['Engine.wheel'] == (
        'A wheel, e.g. of a cart, turned by :func:`~Engine.axle.turn`.')
    assert sorted(found) == [
        'Engine', 'Engine.part', 'Engine.part.cog', 'Engine.wheel']


def test_the_page_has_a_section_a_package_and_a_line_a_module(package):
    page = modulelist.render(package)
    assert 'Engine\n------\n\nAn engine.\n' in page
    assert 'Engine.part\n-----------\n\nParts of an engine.\n' in page
    assert '* :py:mod:`Engine.wheel` - A wheel, e.g. of a cart, turned by ``turn``.\n' in page
    assert '* :py:mod:`Engine.part.cog` - A ``cog`` of \\*teeth\\* and name\\_\n' in page


def test_a_module_without_a_docstring_is_named_on_the_page(package):
    (package / 'bare.py').write_text('x = 1\n')
    assert '* :py:mod:`Engine.bare`\n' in modulelist.render(package)


def test_the_page_is_written(package, tmp_path):
    target = tmp_path / 'modules.rst'
    modulelist.write(target, package)
    assert target.read_text(encoding='utf-8') == modulelist.render(package)
