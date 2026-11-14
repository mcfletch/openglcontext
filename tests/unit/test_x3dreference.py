"""A node's page: its fields and events with the inherited ones, its place in
X3D's specification, and the page's list of the nodes the engine implements."""

import pytest

from OpenGLContext.loaders.x3d import prototypes
from OpenGLContext.scenegraph import basenodes
from vrml.x3d import components, xite

from docbuild import x3dreference


def declaration(name):
    return xite.declaration(name) or components.declaration(name)


def by_name(members):
    return {member.name: member for member in members}


class TestMembers:
    def test_a_node_lists_its_own_fields(self):
        size = by_name(x3dreference.members(basenodes.Box))['size']
        assert (size.type, size.access, size.default) == ('SFVec3f', 'initializeOnly', '2 2 2')
        assert size.declared_by == 'Box'
        assert size.notes == 'length'

    def test_inherited_fields_and_events_are_listed_with_what_declares_them(self):
        found = by_name(x3dreference.members(basenodes.TimeSensor))
        assert found['loop'].declared_by == 'TimeSensor'
        assert found['enabled'].declared_by == 'X3DSensorNode'
        assert found['metadata'].declared_by == 'X3DNode'
        assert (found['isActive'].access, found['isActive'].type) == ('outputOnly', 'SFBool')
        assert found['elapsedTime'].declared_by == 'X3DTimeDependentNode'
        assert found['cycleTime'].default == ''

    def test_each_name_is_listed_once_by_the_class_nearest_the_node(self):
        names = [member.name for member in x3dreference.members(basenodes.TimeSensor)]
        assert len(names) == len(set(names))
        assert names.index('loop') < names.index('enabled') < names.index('metadata')

    def test_what_every_python_node_has_is_not_a_field_of_the_document(self):
        names = {member.name for member in x3dreference.members(basenodes.Box)}
        assert not names & {'DEF', 'externalURL', 'rootSceneGraph'}

    @pytest.mark.parametrize('node, name, default', [
        ('Box', 'solid', 'true'),
        ('Transform', 'rotation', '0 0 1 0'),
        ('Transform', 'children', '[]'),
        ('Shape', 'geometry', 'NULL'),
        ('Viewpoint', 'description', '""'),
        ('Viewpoint', 'position', '0 0 10'),
    ])
    def test_a_default_is_written_as_a_document_writes_it(self, node, name, default):
        assert by_name(x3dreference.members(getattr(basenodes, node)))[name].default == default

    def test_a_range_is_in_the_notes(self):
        notes = by_name(x3dreference.members(basenodes.TimeSensor))['cycleInterval'].notes
        assert '0' in notes and notes


class TestSpecification:
    def test_a_node_of_the_specification_links_to_its_entry(self):
        assert x3dreference.specification('Box') == (
            'https://www.web3d.org/documents/specifications/19775-1/V4.0/Part01/components/geometry3D.html#Box')

    def test_a_node_the_draft_adds_links_to_the_draft(self):
        assert '4.1' in x3dreference.specification('GaussianSplats')

    def test_a_node_of_the_engine_has_no_specification(self):
        assert x3dreference.specification('Cloth') is None

    def test_every_node_the_engine_implements_has_a_page_to_read_but_its_own(self):
        found = {name for name in prototypes() if name != 'X3DScene'
                 and not x3dreference.specification(name) and not x3dreference.xite_page(name)}
        assert {declaration(name).COMPONENT[0] for name in found} == {'OpenGLContext'}

    def test_a_node_of_x_ite_links_to_its_documentation(self):
        assert x3dreference.xite_page('BlendMode').startswith('https://create3000.github.io/x_ite/')
        assert x3dreference.xite_page('Box') is None


class TestSection:
    def test_a_node_class_gets_the_specification_and_every_field(self):
        text = '\n'.join(x3dreference.section(basenodes.TimeSensor))
        assert 'time.html#TimeSensor' in text
        for name in ('cycleInterval', 'enabled', 'metadata', 'isActive', 'elapsedTime'):
            assert '``%s``' % name in text
        assert 'X3DSensorNode' in text

    def test_a_class_that_is_not_a_node_has_no_section(self):
        assert x3dreference.section(dict) == []

    def test_a_node_of_the_engines_own_has_fields_and_no_specification(self):
        text = '\n'.join(x3dreference.section(prototypes()['Cloth']))
        assert '``pinned``' in text
        assert 'web3d.org' not in text

    def test_the_fields_of_a_nodes_declaration_are_the_nodes_own(self):
        text = '\n'.join(x3dreference.section(basenodes.Box))
        assert 'Declared by this node:' in text
        assert 'Inherited from :py:class:`Box' not in text
        assert text.index('``size``') < text.index('Inherited from')

    def test_the_rows_of_a_table_are_in_name_order(self):
        text = '\n'.join(x3dreference.section(basenodes.TimeSensor))
        own = text.split('Inherited from')[0]
        names = [line.split('``')[1] for line in own.split('\n') if line.startswith('   * - ``')]
        assert names == sorted(names, key=str.lower) and len(names) == 6

    def test_an_empty_cell_leaves_no_trailing_space(self):
        for block in x3dreference.section(basenodes.TimeSensor):
            assert [line for line in block.split('\n') if line != line.rstrip()] == []


class TestImplementedNodes:
    def test_every_implemented_node_is_listed_under_its_component(self):
        listed = {name: component for component, names in x3dreference.implemented()
                  for name, _target in names}
        found = {name: declaration(name).COMPONENT[0] for name in prototypes() if name != 'X3DScene'}
        assert listed == found

    def test_each_name_points_at_the_class_that_implements_it(self):
        for _component, names in x3dreference.implemented():
            for name, target in names:
                cls = prototypes()[name]
                assert target == '%s.%s' % (cls.__module__, cls.__qualname__)

    def test_the_engines_and_x_ites_own_components_come_last(self):
        components_listed = [component for component, _names in x3dreference.implemented()]
        assert components_listed[-2:] == ['OpenGLContext', 'X_ITE']
        assert components_listed[:-2] == sorted(components_listed[:-2], key=str.lower)

    def test_the_page_text_links_every_name(self):
        text = '\n'.join(x3dreference.implemented_rst())
        assert ':py:class:`Box <OpenGLContext.scenegraph.box.Box>`' in text
        assert text.startswith('- CADGeometry - ')
