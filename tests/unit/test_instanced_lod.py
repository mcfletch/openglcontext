"""InstancedLOD: a set of placements, each drawn at the level its own size on screen asks for."""
import numpy as np

from OpenGLContext.scenegraph import lod
from OpenGLContext.scenegraph.instancedshape import InstancedLOD, InstancedShape, placement_matrices
from OpenGLContext.passes.levelchoice import LevelChoice
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.walk import reachable


def _mesh():
    return PBRMesh(positions=np.array([[-1, 0, 0], [1, 0, 0], [0, 1, 0]], 'f'),
                   indices=np.array([0, 1, 2], 'u4'))


def _node(distances, **named):
    """Three levels of one triangle, placed at ``distances`` down -Z; radius 1."""
    places = placement_matrices(translations=[(0.0, 0.0, -d) for d in distances])
    return InstancedLOD(
        levels=[[InstancedShape(geometry=_mesh())] for _ in range(3)],
        placements=places, screenCoverage=named.pop('screenCoverage', [0.2, 0.05, 0.0]),
        radius=1.0, **named)


def _viewer(z=0.0):
    view = np.identity(4)
    view[3, 2] = -z
    return lod.Viewer(view, 0.5)


def _held(node):
    """The distances down -Z of what each level draws."""
    return [[] if (found := level.children[0].instancePlacements()) is None
            else sorted(float(-m[3, 2]) for m in found)
            for level in node.levelNodes()]


def test_every_placement_is_at_the_finest_level_until_a_camera_is_asked():
    assert _held(_node([5, 20, 100])) == [[5, 20, 100], [], []]


def test_each_placement_takes_the_level_its_own_distance_asks_for():
    node = _node([5, 20, 100])
    assert node.partition(np.identity(4), [_viewer()])
    assert _held(node) == [[5], [20], [100]]
    assert not node.partition(np.identity(4), [_viewer()])


def test_a_placement_under_the_last_coverage_is_in_no_level():
    node = _node([5, 100], screenCoverage=[0.2, 0.1, 0.05])
    node.partition(np.identity(4), [_viewer()])
    assert _held(node) == [[5], [], []]


def test_several_cameras_draw_the_finest_any_asks_for():
    node = _node([5, 100])
    node.partition(np.identity(4), [_viewer(), _viewer(z=-99.0)])
    assert _held(node) == [[5, 100], [], []]


def test_the_band_holds_a_placement_near_a_threshold():
    node = _node([9.5], hysteresis=0.2)
    node.partition(np.identity(4), [_viewer()])
    node.partition(np.identity(4), [_viewer(z=1.5)])     # 11 m: past 10, inside the band
    assert _held(node)[0] == [9.5]
    node.partition(np.identity(4), [_viewer(z=5.0)])
    assert _held(node)[1] == [9.5]


def test_all_the_levels_are_children_of_the_scene():
    node = _node([5, 100])
    assert len(node.renderedChildren()) == 3
    assert node.levelNodes()[1].children[0].drawsNothing()


def test_a_pass_partitions_it_along_with_its_other_levelled_nodes():
    node = _node([5, 20, 100])
    plain = lod.LOD(level=[InstancedShape(), InstancedShape()], range=[1.0])

    class Path(list):
        def transformMatrix(self):
            return np.identity(4)

    assert LevelChoice().choose([Path([node]), Path([plain])], [_viewer()], 0)
    assert _held(node) == [[5], [20], [100]]


def test_a_gltf_node_with_instances_and_levels_loads_as_one(tmp_path):
    from OpenGLContext.loaders.gltf import load_gltf
    from OpenGLContext.loaders.gltf.writer import GLTFWriter, InstanceSet, SceneNode

    node = SceneNode(mesh=_mesh(), name='tree',
                     instances=InstanceSet(translations=np.array([(0, 0, -5), (0, 0, -100)], 'f')),
                     lod=[SceneNode(mesh=_mesh())], lod_coverage=[0.2, 0.0])
    writer = GLTFWriter()
    writer.add_node(node)
    path = tmp_path / 'forest.glb'
    path.write_bytes(writer.to_glb())
    found = [each for each in reachable(load_gltf(str(path)).group) if isinstance(each, InstancedLOD)]
    assert len(found) == 1
    found[0].partition(np.identity(4), [_viewer()])
    assert _held(found[0]) == [[5], [100]]


def test_a_reader_of_the_geometry_gets_every_placement_at_full_detail():
    from OpenGLContext.loaders.assets import merged_mesh

    node = _node([5, 20, 100])
    node.partition(np.identity(4), [_viewer()])
    found = merged_mesh(node)[1]
    assert len(found) == 9          # three placements of one triangle


def test_collision_meets_every_placement():
    from OpenGLContext.physics.gltf_world import iter_meshes

    node = _node([5, 20, 100])
    node.partition(np.identity(4), [_viewer()])
    found = [site.node for site in iter_meshes(node)]
    assert [len(each.instancePlacements()) for each in found] == [3]


def test_a_set_wholly_far_away_and_then_near_takes_each_level_in_turn():
    node = _node([100, 120])
    node.partition(np.identity(4), [_viewer()])
    assert _held(node) == [[], [], [100, 120]]
    node.partition(np.identity(4), [_viewer(z=-105.0)])
    assert _held(node) == [[100], [120], []]


def test_a_set_that_moves_is_placed_again():
    node = _node([100])
    node.partition(np.identity(4), [_viewer()])
    near = np.identity(4)
    near[3, 2] = 95.0
    node.partition(near, [_viewer(z=1.0)])
    assert _held(node)[0] == [100]
