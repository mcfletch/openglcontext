"""A demo's context keeps the definition its class declares

A ``definition=`` passed to ``ContextMainLoop`` is the context's definition in
place of the class's ``contextDefinition``
(:meth:`~OpenGLContext.context.Context.resolveDefinition`), so a script that
does both runs with none of what its class declared.
"""
import ast
import importlib.util
import os

import pytest

from OpenGLContext.testing.paths import tests_root

HERE = str(tests_root(__file__))
ROOT = os.path.dirname(HERE)
SOURCES = [os.path.join(HERE, 'tutorials'), os.path.join(ROOT, 'OpenGLContext', 'bin')]


def _scripts():
    for source in SOURCES:
        for directory, _, names in os.walk(source):
            for name in sorted(names):
                if name.endswith('.py'):
                    yield os.path.join(directory, name)


def _declaring(tree):
    """The names of the classes of ``tree`` that assign ``contextDefinition`` in their body"""
    return {
        node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
        for statement in node.body if isinstance(statement, ast.Assign)
        for target in statement.targets
        if isinstance(target, ast.Name) and target.id == 'contextDefinition'
    }


def _passing_a_definition(tree):
    """The names of the classes of ``tree`` whose ``ContextMainLoop`` is passed a definition"""
    return {
        node.func.value.id for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == 'ContextMainLoop' and isinstance(node.func.value, ast.Name)
        and (node.args or any(keyword.arg == 'definition' for keyword in node.keywords))
    }


@pytest.mark.parametrize('path', list(_scripts()), ids=lambda path: os.path.relpath(path, ROOT))
def test_the_declared_definition_is_the_one_run(path):
    with open(path, encoding='utf-8') as handle:
        tree = ast.parse(handle.read())
    assert not _declaring(tree) & _passing_a_definition(tree)


def test_the_crowd_demo_keeps_the_scene_out_of_its_physics():
    """The ground and the figures' own meshes are not bodies in the crowd's world"""
    path = os.path.join(HERE, 'tutorials', 'core_context', 'crowd_demo.py')
    spec = importlib.util.spec_from_file_location('crowd_demo_definition', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    definition = module.TestContext.resolveDefinition()
    assert definition.physics.colliders == 'explicit'
    assert definition.windowsystem == 'glfw' and definition.renderer == 'pbr'
