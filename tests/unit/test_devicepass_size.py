"""The device pass holds the order of a frame and the planning of its views; its stages are in modules of their own."""
import ast

from OpenGLContext.testing.paths import tests_root

#: The most statements ``passes/device/devicepass.py`` has, which wrapping a line does not change.  A stage that keeps
#: its own state goes in a module of ``passes/device``.
LIMIT = 1432

SOURCE = tests_root(__file__).parent / 'OpenGLContext' / 'passes' / 'device' / 'devicepass.py'


def test_the_device_pass_stays_within_its_size():
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    statements = sum(isinstance(node, ast.stmt) for node in ast.walk(tree))
    assert statements <= LIMIT, '%s has %d statements of at most %d' % (SOURCE.name, statements, LIMIT)
