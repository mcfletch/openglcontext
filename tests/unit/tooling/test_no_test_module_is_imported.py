"""No module of the suite imports a test module.

What two test modules share lives in ``tests/helpers``, so a test module can be moved or split without changing another.
"""
import ast
import re
import tokenize

from OpenGLContext.testing.paths import tests_root

TESTS = tests_root(__file__)

#: An import from the suite in the text of a program.
CHILD_IMPORT = re.compile(r'^\s*(?:from|import)\s+(tests\.[\w.]+)', re.MULTILINE)


def _imported(tree):
    """The dotted names a module imports, including ``package.name`` for each ``from package import name``."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            package = node.module or ''
            yield package
            yield from ('%s.%s' % (package, alias.name) for alias in node.names)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # A program a test hands to a child process, which need not be whole.
            yield from CHILD_IMPORT.findall(node.value)


def test_no_module_imports_a_test_module():
    found = []
    for path in sorted(TESTS.rglob('*.py')):
        with tokenize.open(path) as source:
            try:
                tree = ast.parse(source.read())
            except (SyntaxError, UnicodeDecodeError):
                continue  # a tutorial script in an older encoding or grammar, which imports no test
        modules = {name for name in _imported(tree) if name.rsplit('.', 1)[-1].startswith('test_')}
        found.extend('%s imports %s' % (path.relative_to(TESTS), name) for name in sorted(modules))
    assert not found, 'put what is shared in tests/helpers:\n%s' % '\n'.join(found)


def test_an_import_in_the_text_of_a_child_program_is_found():
    module = 'tests.unit.a.test_b'
    source = "CHILD = \"\"\"\nimport sys\nfrom %s import C\n\"\"\"\nfrom tests.helpers.x import y\n" % module
    assert module in set(_imported(ast.parse(source)))
