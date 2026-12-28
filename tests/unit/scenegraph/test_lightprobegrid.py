"""The LightProbeGrid node: fields, layout, data, urls, and X3D in every encoding."""
import numpy as np
import pytest
from vrml import x3d as documents

from OpenGLContext.loaders import background, probegridfile
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import probegrid
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid, bound_grid


def probes(count, seed=3):
    rng = np.random.default_rng(seed)
    stored = rng.uniform(0.0, 0.2, (count, 9, 3)).astype('f4')
    stored[:, 0] += 1.0
    tiles = np.stack([np.full((count, 8, 8), 5.0), np.full((count, 8, 8), 25.5)], axis=-1).astype('f4')
    return stored, tiles


def grid(**named):
    named.setdefault('resolution', (3, 2, 2))
    named.setdefault('size', (4.0, 2.0, 2.0))
    return LightProbeGrid(**named)


def settle():
    assert background.wait_for_idle(10.0)


def test_the_node_is_registered_by_name():
    assert basenodes.LightProbeGrid is LightProbeGrid


def test_the_defaults_are_a_box_with_no_data():
    node = LightProbeGrid()
    assert tuple(node.center) == (0.0, 0.0, 0.0)
    assert tuple(node.size) == (8.0, 4.0, 8.0)
    assert node.counts == (5, 3, 5)
    assert node.bias == pytest.approx(probegrid.DEFAULT_BIAS)
    assert node.intensity == 1.0 and node.enabled and not node.tetrahedral
    assert node.coefficients is None and not node.filled
    assert node.margin == 0.0


def test_the_margin_reaches_the_layout_and_a_bad_one_is_none():
    assert LightProbeGrid(size=(4, 4, 4), resolution=(3, 3, 3), margin=0.5).layout.box_maximum == pytest.approx((2.5, 2.5, 2.5))
    assert LightProbeGrid(size=(4, 4, 4), resolution=(3, 3, 3), margin=-2.0).layout.box_maximum == pytest.approx((2.0, 2.0, 2.0))


def test_the_resolution_is_whole_probes_of_at_least_one():
    assert grid(resolution=(2.6, 0.2, -4.0)).counts == (3, 1, 1)
    assert grid(resolution=(float('nan'), 2.0, 2.0)).counts == (1, 2, 2)


def test_the_layout_follows_the_fields_and_a_negative_size_is_its_magnitude():
    layout = grid(center=(1.0, 2.0, 3.0), size=(-4.0, 2.0, 2.0)).layout
    assert layout.counts == (3, 2, 2)
    assert layout.positions()[0] == pytest.approx((-1.0, 1.0, 2.0))


def test_set_probes_fills_the_node_and_bumps_the_version():
    node = grid()
    before = node.version
    stored, tiles = probes(12)
    node.set_probes(stored, tiles)
    assert node.filled and node.version == before + 1
    assert node.coefficients.shape == (12, 9, 3) and node.visibility_tiles.shape == (12, 8, 8, 2)


def test_set_probes_refuses_a_shape_that_is_not_the_layouts():
    node = grid()
    with pytest.raises(ValueError):
        node.set_probes(probes(11)[0])
    with pytest.raises(ValueError):
        node.set_probes(probes(12)[0], probes(11)[1])


def test_a_disabled_node_is_not_filled():
    node = grid(enabled=False)
    node.set_probes(probes(12)[0])
    assert not node.filled


def test_a_change_of_resolution_leaves_stale_data_unused():
    node = grid()
    node.set_probes(probes(12)[0], probes(12)[1])
    node.resolution = (4, 2, 2)
    assert not node.filled and node.visibility_tiles is None


def test_update_probes_replaces_the_rows_it_is_given():
    node = grid()
    stored, tiles = probes(12)
    node.set_probes(stored, tiles)
    version = node.version
    node.update_probes([2, 5], np.zeros((2, 9, 3)), np.full((2, 8, 8, 2), 7.0))
    assert node.version == version + 1
    assert node.coefficients[2] == pytest.approx(0.0) and node.coefficients[3] == pytest.approx(stored[3])
    assert node.visibility_tiles[5] == pytest.approx(7.0)
    assert node.visibility_tiles[0] == pytest.approx(tiles[0])


def test_update_probes_without_visibility_records_makes_open_ones():
    node = grid()
    node.set_probes(probes(12)[0])
    node.update_probes([1], np.zeros((1, 9, 3)), np.full((1, 8, 8, 2), 3.0))
    assert node.visibility_tiles[1] == pytest.approx(3.0)
    assert node.visibility_tiles[0, 0, 0, 0] > 1e3


def test_update_probes_refuses_a_grid_with_no_data_and_a_wrong_shape():
    node = grid()
    with pytest.raises(ValueError):
        node.update_probes([0], np.zeros((1, 9, 3)))
    node.set_probes(probes(12)[0])
    with pytest.raises(ValueError):
        node.update_probes([0, 1], np.zeros((1, 9, 3)))


def test_sample_is_the_reference_lookup_scaled_by_intensity():
    node = grid(intensity=2.0, interpolation='TETRAHEDRAL')
    stored, tiles = probes(12)
    node.set_probes(stored, tiles)
    points = np.array([[0.3, 0.2, -0.1], [-1.5, 0.5, 0.4]])
    normals = np.array([[0.0, 1.0, 0.0], [1.0, 0.0, 0.0]])
    expected = probegrid.sample_irradiance(node.layout, stored, tiles, points, normals, 'tetrahedral', node.bias) * 2.0
    assert node.sample(points, normals) == pytest.approx(expected)
    assert grid().sample(points, normals) == pytest.approx(0.0)


def test_embed_writes_data_urls_and_reading_them_gives_the_data_back_to_half_precision():
    node = grid()
    stored, tiles = probes(12)
    node.set_probes(stored, tiles)
    node.embed()
    assert node.irradiance[0].startswith('data:') and node.visibility[0].startswith('data:')
    other = grid(irradiance=list(node.irradiance), visibility=list(node.visibility))
    settle()
    assert other.filled
    assert other.coefficients == pytest.approx(stored, abs=2e-3)
    assert other.visibility_tiles == pytest.approx(tiles, abs=1e-2)


def test_a_file_of_the_wrong_kind_is_refused():
    other = np.zeros((12, 8, 8, 2), 'f4')
    node = grid(irradiance=[probegridfile.data_uri(probegridfile.encode_visibility((3, 2, 2), other))])
    settle()
    assert not node.filled


def test_a_file_made_for_other_counts_does_not_fill_the_node():
    wrong_counts = probegridfile.data_uri(probegridfile.encode_irradiance((2, 2, 3), probes(12)[0]))
    node = grid(irradiance=[wrong_counts])
    settle()
    assert node.coefficients is not None and not node.filled
    node.resolution = (2, 2, 3)
    assert node.filled


def test_the_first_url_that_reads_is_used():
    good = probegridfile.data_uri(probegridfile.encode_irradiance((3, 2, 2), probes(12)[0]))
    node = grid(irradiance=['data:application/octet-stream;base64,AAAA', good])
    settle()
    assert node.filled


def test_clearing_the_url_drops_what_it_gave():
    node = grid(irradiance=[probegridfile.data_uri(probegridfile.encode_irradiance((3, 2, 2), probes(12)[0]))])
    settle()
    assert node.filled
    node.irradiance = []
    assert not node.filled


def test_bound_grid_passes_over_empty_and_disabled_nodes():
    empty, off, full = grid(), grid(enabled=False), grid()
    for each in (off, full):
        each.set_probes(probes(12)[0])
    paths = [[empty], [off], [full]]
    assert bound_grid(paths)[1] is full
    assert bound_grid([[empty], [off]]) is None
    assert bound_grid(None) is None


class Placed(list):
    """A path of nodes that stands where a matrix puts it."""

    def __init__(self, nodes, x=0.0):
        super().__init__(nodes)
        self.matrix = np.identity(4)
        self.matrix[3, 0] = x

    def transformMatrix(self):
        return self.matrix


def test_bound_grid_chooses_the_grid_that_holds_the_camera_and_otherwise_the_nearest():
    """A world with a grid for each tile is lit by the tile the camera is in."""
    west, east = grid(), grid()
    for each in (west, east):
        each.set_probes(probes(12)[0])
    paths = [Placed([west], -10.0), Placed([east], 10.0)]
    assert bound_grid(paths, (-9.0, 0.0, 0.0))[1] is west
    assert bound_grid(paths, (9.5, 0.0, 0.0))[1] is east
    assert bound_grid(paths, (3.0, 0.0, 0.0))[1] is east          # nearer the east box than the west one
    assert bound_grid(paths, (-3.0, 0.0, 0.0))[1] is west
    assert bound_grid(paths)[1] is west                            # no camera: the first filled


def test_bound_grid_prefers_the_smaller_of_two_grids_that_hold_the_camera():
    wide, small = grid(size=(40.0, 2.0, 2.0)), grid()
    for each in (wide, small):
        each.set_probes(probes(12)[0])
    assert bound_grid([Placed([wide]), Placed([small])], (0.0, 0.0, 0.0))[1] is small


DOCUMENT = '''#X3D V4.0 utf8
PROFILE Immersive
DEF probes LightProbeGrid {
  center 1 2 3
  size 4 2 2
  resolution 3 2 2
  bias 0.35
  intensity 1.5
  interpolation "TETRAHEDRAL"
  irradiance "%s"
  visibility "%s"
}
'''


def _document():
    stored, tiles = probes(12)
    return (DOCUMENT % (probegridfile.data_uri(probegridfile.encode_irradiance((3, 2, 2), stored)),
                        probegridfile.data_uri(probegridfile.encode_visibility((3, 2, 2), tiles)))).encode()


def test_a_classic_document_names_the_node_and_its_data_reads():
    scene = Loader.loads(_document(), 'probes.x3dv')
    assert [str(p) for p in scene.problems if p.severity != 'info'] == []
    node = scene.getDEF('probes')
    assert type(node) is LightProbeGrid
    settle()
    assert node.filled and node.tetrahedral
    assert tuple(node.center) == (1.0, 2.0, 3.0) and node.bias == pytest.approx(0.35)


@pytest.mark.parametrize('encoding', ['classic', 'xml', 'json'])
def test_the_node_is_written_in_its_component_and_read_back(encoding):
    scene = Loader.loads(_document(), 'probes.x3dv')
    settle()
    text = documents.dumps(scene, encoding=encoding)
    assert 'OpenGLContext' in text and 'LightProbeGrid' in text
    again = Loader.loads(text.encode('utf-8'), 'again.' + {'classic': 'x3dv', 'xml': 'x3d', 'json': 'x3dj'}[encoding])
    assert [str(p) for p in again.problems if p.severity != 'info'] == []
    node = again.getDEF('probes')
    settle()
    assert type(node) is LightProbeGrid and node.filled
    assert node.counts == (3, 2, 2) and node.interpolation == 'TETRAHEDRAL' and node.intensity == pytest.approx(1.5)
    assert node.coefficients == pytest.approx(scene.getDEF('probes').coefficients)


def test_the_classic_text_names_the_component():
    text = documents.dumps(Loader.loads(_document(), 'probes.x3dv'), encoding='classic')
    assert 'COMPONENT OpenGLContext:1' in text


def test_a_file_beside_the_document_is_read_relative_to_it(tmp_path):
    stored, _tiles = probes(12)
    (tmp_path / 'room.probes').write_bytes(probegridfile.encode_irradiance((3, 2, 2), stored))
    path = tmp_path / 'room.x3dv'
    path.write_text('#X3D V4.0 utf8\nPROFILE Immersive\nDEF probes LightProbeGrid { size 4 2 2 resolution 3 2 2 '
                    'irradiance "room.probes" }\n')
    scene = Loader(str(path))[2].read()
    loaded = Loader.loads(scene, str(path))
    settle()
    assert loaded.getDEF('probes').filled


def test_embed_keeps_the_data_and_the_version_it_holds():
    node = grid()
    node.set_probes(probes(12)[0])
    before, version = node.coefficients.copy(), node.version
    node.embed()
    settle()
    assert node.version == version and node.coefficients == pytest.approx(before)


def test_changes_since_names_the_probes_of_the_updates_after_a_version():
    node = grid()
    node.set_probes(probes(12)[0])
    first = node.version
    node.update_probes([4, 2], np.zeros((2, 9, 3)))
    second = node.version
    node.update_probes([2, 7], np.zeros((2, 9, 3)))
    assert list(node.changes_since(first)) == [2, 4, 7]
    assert list(node.changes_since(second)) == [2, 7]
    assert list(node.changes_since(node.version)) == []


def test_changes_since_answers_none_where_the_data_was_replaced_or_the_log_is_past():
    node = grid()
    node.set_probes(probes(12)[0])
    old = node.version
    node.set_probes(probes(12, seed=9)[0])
    node.update_probes([1], np.zeros((1, 9, 3)))
    assert node.changes_since(old) is None
    assert list(node.changes_since(node.version - 1)) == [1]
    first = node.version
    for _ in range(70):
        node.update_probes([0], np.zeros((1, 9, 3)))
    assert node.changes_since(first) is None


def test_the_node_holds_a_copy_of_what_it_is_given():
    node = grid()
    stored, tiles = probes(12)
    node.set_probes(stored, tiles)
    node.update_probes([0], np.zeros((1, 9, 3)), np.zeros((1, 8, 8, 2)))
    assert stored[0, 0, 0] != 0.0 and tiles[0, 0, 0, 0] != 0.0
