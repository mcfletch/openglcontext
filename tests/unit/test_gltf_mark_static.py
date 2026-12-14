"""GLTFScene.mark_static: the meshes of a loaded model that never change, said to be static."""
import pytest

from OpenGLContext.loaders.gltf.loader import load_gltf
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.walk import reachable
from tests.unit.test_gltf_animation_render import (
    _morph_cube_glb, _skinned_bar_glb, _spinning_cube_glb,
)


def meshes(scene):
    return [node.geometry for node in reachable(scene.group)
            if isinstance(getattr(node, 'geometry', None), PBRMesh)]


def loaded(tmp_path, build):
    path = tmp_path / 'model.glb'
    path.write_bytes(build())
    return load_gltf(str(path))


def test_a_rigid_mesh_is_static_once_marked(tmp_path):
    scene = loaded(tmp_path, _spinning_cube_glb)
    found = meshes(scene)
    assert found and not any(mesh.static for mesh in found)
    assert scene.mark_static() == len(found)
    assert all(mesh.static for mesh in found)


def test_marking_leaves_the_mesh_shared_by_other_nodes_unique_false(tmp_path):
    scene = loaded(tmp_path, _spinning_cube_glb)
    scene.mark_static()
    assert not any(mesh.unique for mesh in meshes(scene))


@pytest.mark.parametrize('build', [_morph_cube_glb, _skinned_bar_glb], ids=['morphed', 'skinned'])
def test_a_deformed_mesh_is_left_as_it_is(tmp_path, build):
    scene = loaded(tmp_path, build)
    found = meshes(scene)
    assert found
    assert scene.mark_static() == 0
    assert not any(mesh.static for mesh in found)
