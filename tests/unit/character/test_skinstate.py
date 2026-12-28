"""The pose counts and compute flags of skinned meshes as arrays by slot (``scenegraph/skinstate.py``)."""
import copy
import gc

import numpy as np

from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.skinstate import SKIN_STATE


def skinned() -> PBRMesh:
    positions = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], np.float32)
    return PBRMesh(positions=positions, normals=np.tile((0.0, 0.0, 1.0), (3, 1)).astype(np.float32), indices=np.array((0, 1, 2), np.uint32),
                   skin_joints=np.zeros((3, 4), np.uint32), skin_weights=np.tile((1.0, 0.0, 0.0, 0.0), (3, 1)).astype(np.float32))


def pose(mesh: PBRMesh) -> None:
    mesh.set_skin_matrices(np.tile(np.eye(4), (1, 1, 1)))


def test_a_mesh_posed_after_it_has_a_slot_writes_its_count_there():
    mesh = skinned()
    slot = mesh.skin_slot
    assert SKIN_STATE.versions[slot] == mesh.skin_version == 0
    pose(mesh)
    pose(mesh)
    assert SKIN_STATE.versions[slot] == mesh.skin_version == 2


def test_a_mesh_posed_before_it_has_a_slot_holds_its_count_from_the_first_ask():
    mesh = skinned()
    pose(mesh)
    assert SKIN_STATE.versions[mesh.skin_slot] == 1


def test_the_flag_of_a_pose_a_compute_shader_makes_follows_the_mesh():
    mesh = skinned()
    slot = mesh.skin_slot
    assert not SKIN_STATE.computed[slot]
    mesh.skin_from_gpu(None, 3, palette=_Palette())
    assert SKIN_STATE.computed[slot] and mesh.skin_is_computed
    mesh.release_skin_palette()
    assert not SKIN_STATE.computed[slot]


class _Palette:
    def reserve(self, mesh, joints):
        return 0


def test_slots_of_meshes_that_are_gone_are_given_again():
    gc.collect()  # what tests before this one left to collect holds slots too
    held = SKIN_STATE.held()
    meshes = [skinned() for _ in range(5)]
    slots = {each.skin_slot for each in meshes}
    assert len(slots) == 5 and SKIN_STATE.held() == held + 5
    del meshes
    gc.collect()
    assert SKIN_STATE.held() == held
    again = skinned()
    assert again.skin_slot in slots


def test_the_arrays_grow_past_their_first_size_and_keep_what_they_held():
    meshes = [skinned() for _ in range(600)]
    for each in meshes:
        pose(each)
    slots = SKIN_STATE.slots(meshes)
    assert (SKIN_STATE.versions[slots] == 1).all()


def test_a_copy_of_a_mesh_does_not_write_into_the_slot_of_the_mesh_it_was_made_from():
    mesh = skinned()
    slot = mesh.skin_slot
    twin = copy.copy(mesh)
    pose(twin)
    assert SKIN_STATE.versions[slot] == 0
    assert twin.skin_slot != slot and SKIN_STATE.versions[twin.skin_slot] == 1
