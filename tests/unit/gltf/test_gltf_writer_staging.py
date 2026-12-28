"""Hidden nodes, zones inside a hierarchy, the nodes a zone shows, and punctual lights, written and read back.

A building that opens and closes is a document whose interior is shown by zones, one set of which
stands under a door node that starts hidden; the writer carries each of those and the loader reads them.
"""
import numpy as np
import pytest

from OpenGLContext.loaders.gltf import loader
from OpenGLContext.loaders.gltf.writer import (
    GLTFWriter, PunctualLight, SceneNode, ZoneNode, zone_box,
)
from OpenGLContext.loaders.gltf.scene import _light_node  # noqa: PLC2701 one KHR_lights_punctual entry built without a document around it
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.zone import LIGHTS, VISIBILITY


def _triangle(offset=0.0):
    return PBRMesh(positions=np.array([[0, 0, 0], [1, 0, 0], [0, 1, offset]], 'f4'),
                   normals=np.array([[0, 0, 1]] * 3, 'f4'), indices=np.array([0, 1, 2], 'u4'))


def _load(writer):
    return loader.load_gltf(writer.to_glb(), base_url='http://example/staging.glb')


class TestHiddenNodes:
    def test_a_node_written_hidden_is_read_hidden(self):
        writer = GLTFWriter()
        writer.add_node(SceneNode(mesh=_triangle(), name='attic', visible=False))
        document = writer.document()
        assert document['nodes'][0]['extensions']['KHR_node_visibility'] == {'visible': False}
        assert 'KHR_node_visibility' in document['extensionsUsed']

    def test_a_visible_node_carries_no_extension(self):
        writer = GLTFWriter()
        writer.add_node(SceneNode(mesh=_triangle(), name='hall'))
        assert 'extensions' not in writer.document()['nodes'][0]


class TestZonesInAHierarchy:
    def _building(self):
        interior = SceneNode(mesh=_triangle(), name='interior')
        door_view = SceneNode(name='door-view', translation=(0, 0, 8), zone=ZoneNode(
            'door-view', zone_box((6, 3, 14)), priority=3, shows=(interior,)))
        door_open = SceneNode(name='door-open', visible=False, children=[door_view])
        writer = GLTFWriter()
        writer.add_node(SceneNode(name='tavern', children=[interior, door_open]))
        return writer, interior

    def test_the_zone_is_a_child_placed_by_its_own_node(self):
        writer, _ = self._building()
        document = writer.document()
        names = [node.get('name') for node in document['nodes']]
        zone = document['nodes'][names.index('door-view')]
        assert zone['translation'] == [0.0, 0.0, 8.0]
        assert 'OGLC_zone' in zone['extensions']

    def test_the_zone_names_the_node_it_shows_by_index(self):
        writer, _ = self._building()
        document = writer.document()
        names = [node.get('name') for node in document['nodes']]
        block = document['nodes'][names.index('door-view')]['extensions']['OGLC_zone']
        assert block['extensions']['KHR_node_visibility'] == {
            'nodes': [names.index('interior')], 'visible': True}

    def test_the_loader_reads_the_visibility_setting(self):
        writer, _ = self._building()
        scene = _load(writer)
        zone, = scene.zones
        setting = zone.setting(VISIBILITY)
        assert setting is not None and bool(setting.visible) and len(setting.nodes) == 1

    def test_a_zone_that_shows_and_hides_is_refused(self):
        node = SceneNode(mesh=_triangle(), name='x')
        writer = GLTFWriter()
        writer.add_node(node)
        with pytest.raises(ValueError, match='shows and hides'):
            writer.add_zone(ZoneNode('both', zone_box((1, 1, 1)), shows=(node,), hides=(node,)))

    def test_a_zone_naming_a_node_never_written_is_refused(self):
        stranger = SceneNode(mesh=_triangle(), name='stranger')
        writer = GLTFWriter()
        writer.add_zone(ZoneNode('lost', zone_box((1, 1, 1)), shows=(stranger,)))
        with pytest.raises(ValueError, match='stranger'):
            writer.document()

    def test_the_document_can_be_made_twice(self):
        writer, _ = self._building()
        assert writer.document() == writer.document()


class TestPunctualLights:
    def _lit(self):
        lamp = SceneNode(name='lamp', translation=(0, 2, 0), light=PunctualLight(
            'point', (1.0, 0.7, 0.4), 40.0, range=9.0))
        writer = GLTFWriter()
        writer.add_node(lamp)
        return writer, lamp

    def test_the_light_is_written_once_for_nodes_that_share_it(self):
        writer, _ = self._lit()
        light = PunctualLight('point', (1.0, 0.7, 0.4), 40.0, range=9.0)
        writer.add_node(SceneNode(name='lamp2', light=light))
        document = writer.document()
        assert len(document['extensions']['KHR_lights_punctual']['lights']) == 1

    def test_a_spot_light_carries_its_cone(self):
        writer = GLTFWriter()
        writer.add_node(SceneNode(name='spot', light=PunctualLight('spot', outer_cone=0.6, inner_cone=0.2)))
        entry = writer.document()['extensions']['KHR_lights_punctual']['lights'][0]
        assert entry['spot'] == {'innerConeAngle': 0.2, 'outerConeAngle': 0.6}

    def test_a_point_light_says_whether_it_casts_shadows(self):
        writer = GLTFWriter()
        writer.add_node(SceneNode(name='fire', light=PunctualLight('point', cast_shadows=True)))
        writer.add_node(SceneNode(name='candle', light=PunctualLight('point', cast_shadows=False)))
        writer.add_node(SceneNode(name='lamp', light=PunctualLight('point')))
        entries = writer.document()['extensions']['KHR_lights_punctual']['lights']
        assert [entry.get('castShadows') for entry in entries] == [True, False, None]
        casting = [bool(_light_node(entry, np.eye(4)).shadows) for entry in entries]
        assert casting == [True, False, False]

    def test_a_zone_lights_what_is_inside(self):
        writer, lamp = self._lit()
        writer.add_zone(ZoneNode('room', zone_box((4, 3, 4)), lights=(lamp,)))
        zone, = _load(writer).zones
        assert zone.setting(LIGHTS) is not None


class TestSharedMeshGroups:
    def test_nodes_sharing_a_set_of_primitives_share_one_mesh(self):
        group = [_triangle(), _triangle(0.5)]
        writer = GLTFWriter()
        for x in range(5):
            writer.add_node(SceneNode(mesh=group, name='chair%d' % x, translation=(x, 0, 0)))
        assert len(writer.document()['meshes']) == 1

    def test_different_primitive_sets_stay_apart(self):
        writer = GLTFWriter()
        writer.add_node(SceneNode(mesh=[_triangle(), _triangle(1.0)]))
        writer.add_node(SceneNode(mesh=[_triangle(), _triangle(1.0)]))
        assert len(writer.document()['meshes']) == 2


class TestLevelsOnANode:
    def _chain(self, coverage=None):
        finest = SceneNode(mesh=_triangle(), name='table', translation=(1, 0, 2),
                           lod=[SceneNode(mesh=_triangle(0.5), name='table-1'), SceneNode(mesh=_triangle(1.0), name='table-2')],
                           lod_coverage=coverage)
        writer = GLTFWriter()
        writer.add_node(SceneNode(name='room', children=[finest]))
        return writer

    def test_the_levels_are_named_and_scheduled(self):
        document = self._chain([0.3, 0.1, 0.0]).document()
        node = next(n for n in document['nodes'] if n.get('name') == 'table')
        assert len(node['extensions']['MSFT_lod']['ids']) == 2
        assert node['extras']['MSFT_screencoverage'] == [0.3, 0.1, 0.0]
        assert 'MSFT_lod' in document['extensionsUsed']

    def test_the_levels_are_not_children_of_the_room(self):
        document = self._chain().document()
        room = next(n for n in document['nodes'] if n.get('name') == 'room')
        assert len(room['children']) == 1

    def test_the_loader_builds_a_switch_for_the_node(self):
        scene = _load(self._chain([0.3, 0.1, 0.0]))
        from OpenGLContext.scenegraph.lod import ScreenCoverageLOD
        found = []
        pending = [scene.group]
        while pending:
            node = pending.pop()
            if isinstance(node, ScreenCoverageLOD):
                found.append(node)
            pending.extend(getattr(node, 'children', None) or ())
            pending.extend(getattr(node, 'level', None) or ())
        assert len(found) == 1 and len(found[0].level) == 3

    def test_the_wrong_number_of_figures_is_refused(self):
        with pytest.raises(ValueError, match='coverage figures'):
            self._chain([0.3, 0.1]).document()
