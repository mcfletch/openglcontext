"""Which demo scripts can run on which graphics API, read from their source."""

from pathlib import Path

import pytest

from OpenGLContext.testing.scriptapi import script_api_reason

TESTS = Path(__file__).resolve().parents[1]


def _script(directory, name, text):
    path = directory / name
    path.write_text(text)
    return path


COMPATIBILITY = "class TestContext(Base):\n    profile = 'compatibility'\n"
RAW_GL = "from OpenGL.GL import *\nglClear(GL_COLOR_BUFFER_BIT)\n"
CONSTANTS = "from OpenGL.GL import *\nshape = IndexedPolygons(polygonSides=GL_QUADS)\n"


@pytest.mark.parametrize('text', [COMPATIBILITY, RAW_GL])
def test_desktop_gl_runs_every_script(tmp_path, text):
    assert script_api_reason(_script(tmp_path, 'demo.py', text), 'gl') is None


@pytest.mark.parametrize('api', ['gles', 'vulkan', 'webgpu'])
def test_a_compatibility_profile_needs_desktop_gl(tmp_path, api):
    reason = script_api_reason(_script(tmp_path, 'demo.py', COMPATIBILITY), api)
    assert 'compatibility profile' in reason and api in reason


def test_a_profile_given_to_a_definition_counts(tmp_path):
    path = _script(tmp_path, 'demo.py', "ContextDefinition(profile='compatibility')\n")
    assert 'compatibility profile' in script_api_reason(path, 'gles')


@pytest.mark.parametrize('text', [
    RAW_GL,
    "from OpenGL.GL import shaders\nshaders.compileShader('x', 1)\n",
    "from OpenGL.GL.shaders import *\ncompileShader('x', 1)\n",
    "from OpenGL import GL as gl\ngl.glClear(1)\n",
    "import OpenGL.GL\nOpenGL.GL.glClear(1)\n",
    "from OpenGL.GLU import *\ngluPerspective(1, 1, 1, 2)\n",
    "from OpenGL.arrays import vbo\nvbo.VBO([])\n",
])
def test_calls_to_desktop_opengl_need_desktop_gl(tmp_path, text):
    reason = script_api_reason(_script(tmp_path, 'demo.py', text), 'vulkan')
    assert 'desktop OpenGL' in reason


@pytest.mark.parametrize('text', [
    CONSTANTS,
    "from OpenGLContext.scenegraph.basenodes import *\nBox()\n",
    # the name of a function in a string or a comment is not a call
    "from OpenGL.GL import *\n'''glClear( )'''\n# glClear()\n",
])
def test_a_script_that_calls_no_opengl_runs_everywhere(tmp_path, text):
    assert script_api_reason(_script(tmp_path, 'demo.py', text), 'vulkan') is None


def test_a_script_inherits_what_the_script_it_imports_needs(tmp_path):
    _script(tmp_path, 'base_demo.py', COMPATIBILITY)
    path = _script(tmp_path, 'demo.py', 'from base_demo import TestContext\n')
    assert 'compatibility profile' in script_api_reason(path, 'webgpu')


def test_scripts_importing_each_other_are_read_once(tmp_path):
    _script(tmp_path, 'other.py', 'import demo\n')
    path = _script(tmp_path, 'demo.py', 'import other\n')
    assert script_api_reason(path, 'gles') is None


@pytest.mark.parametrize('name, skipped', [
    ('tutorials/shaders/shader_1.py', True),
    ('tutorials/shaders/shader_12.py', True),
    ('geometry.py', False),
    ('heightmap.py', False),
])
def test_the_demos_are_told_apart(name, skipped):
    assert bool(script_api_reason(TESTS / name, 'gles')) is skipped


GLSL_NODES = "Shape(appearance=Shader(objects=[GLSLObject(shaders=[GLSLShader(source=[''])])]))\n"


@pytest.mark.parametrize('api', ['vulkan', 'webgpu'])
def test_glsl_shader_nodes_need_an_api_that_runs_glsl(tmp_path, api):
    reason = script_api_reason(_script(tmp_path, 'demo.py', GLSL_NODES), api)
    assert 'GLSL' in reason and api in reason


def test_opengl_es_runs_glsl_shader_nodes(tmp_path):
    assert script_api_reason(_script(tmp_path, 'demo.py', GLSL_NODES), 'gles') is None


@pytest.mark.parametrize('name, skipped', [
    ('shaders.py', True),
    ('shadergeometry.py', True),
    ('shaderobjects.py', True),
    ('tutorials/world/x3d_shaders.py', True),
    ('tutorials/world/x3d_demo.py', False),
])
def test_the_demos_of_glsl_nodes_are_told_apart(name, skipped):
    reason = script_api_reason(TESTS / name, 'vulkan')
    assert (bool(reason) and ('GLSL' in reason or 'desktop' in reason)) is skipped
