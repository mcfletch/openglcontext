"""The catalogue of a frame's passes (``docbuild/framegraph.py``), the recording of the hero's frame and the diagram and table made from them."""
import dataclasses
import json
import pathlib

import pytest

from docbuild import framegraph
from OpenGLContext.testing.paths import tests_root

ROOT = tests_root(__file__).parent
RECORDING = ROOT / 'docs' / 'guide' / 'frame-passes.json'
SLANG = ROOT / 'OpenGLContext' / 'shaders' / 'slang'


@pytest.fixture(scope='module')
def recording():
    return json.loads(RECORDING.read_text())


def test_every_recorded_pass_is_in_the_catalogue(recording):
    assert len(recording['passes']) > 30
    for each in recording['passes']:
        assert framegraph.entry_for(each) in framegraph.CATALOGUE


def test_a_pass_the_catalogue_does_not_name_is_refused():
    with pytest.raises(KeyError, match='no entry for newpass:fragment'):
        framegraph.entry_for({'program': 'newpass:fragment', 'recorder': 'fullscreenpass.run'})


def test_each_catalogue_name_belongs_to_one_entry_and_each_group_and_resource_is_known():
    names = [name for entry in framegraph.CATALOGUE for name in entry.names]
    assert len(names) == len(set(names))
    groups = {key for key, _title in framegraph.GROUPS}
    assert {entry.group for entry in framegraph.CATALOGUE} <= groups
    rails = {name for name, _colour in framegraph.RAILS}
    crossing = {name for entry in framegraph.CATALOGUE for name in (*entry.reads, *entry.writes) if name in rails}
    assert crossing == rails


def test_each_program_of_the_catalogue_is_a_slang_module_with_that_entry():
    for entry in framegraph.CATALOGUE:
        for name in entry.names:
            if ':' in name and not name.startswith('devicepass.'):
                module, point = name.split(':')
                # an entry may be in a file the module includes
                text = ''.join(path.read_text() for path in [SLANG / (module + '.slang'), *SLANG.glob('_*.slang')])
                assert point in text, '%s has no %s' % (module, point)


def test_each_chapter_the_catalogue_names_is_a_page_of_the_guide():
    for entry in framegraph.CATALOGUE:
        assert (ROOT / 'docs' / (entry.chapter + '.rst')).is_file()
        assert entry.chapter in framegraph.CHAPTERS


def test_the_committed_diagram_and_table_are_those_of_the_recording(recording):
    assert pathlib.Path(framegraph.DIAGRAM).read_text() == framegraph.svg(recording)
    assert pathlib.Path(framegraph.TABLE).read_text() == framegraph.table(recording)


def test_runs_of_one_kind_of_pass_are_one_node(recording):
    nodes = framegraph.collapse(recording['passes'])
    assert sum(node.count for node in nodes) == len(recording['passes'])
    assert all(first.entry is not second.entry for first, second in zip(nodes, nodes[1:]))


def test_the_diagram_is_well_formed_svg(recording):
    from xml.etree import ElementTree
    root = ElementTree.fromstring(framegraph.svg(recording))
    assert root.tag.endswith('svg')
    assert root.findall('.//{http://www.w3.org/2000/svg}rect')


def test_a_frame_with_the_options_on_records_only_catalogued_passes(monkeypatch):
    pytest.importorskip('OpenGL.vk')
    import math

    from OpenGLContext.debug.passlog import PassLog
    from OpenGLContext.scenegraph.basenodes import (
        Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint,
    )
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
    from OpenGLContext.testing.glcontext import vulkan_unavailable
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    material = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.5))
    children = [
        Viewpoint(position=(0.0, 4.0, 8.0), orientation=(1.0, 0.0, 0.0, -math.radians(20))),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1.0, -1.0, -0.5), intensity=2.0),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(12.0, 0.2, 12.0)), appearance=material)]),
        Transform(translation=(0.0, 1.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 2.0, 2.0)), appearance=material)]),
    ]
    with scene_context(children, size=(96, 96), api='vulkan', software=True, reflections={'method': 'rays'}, occlusion={'method': 'rays'}, shadowing={'method': 'rays'}, quality={'temporalAA': 'taau', 'renderScale': 0.5}, fog={'enabled': True}, bloom=True) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('%s offers no ray queries' % (context.windowsystem.device.description,))
        log = PassLog.attach(context.windowsystem.device)
        for _ in range(4):
            drawn_image(context)
        recorded = max(log.frames, key=len)
    assert len(recorded) > 10
    for each in recorded:
        framegraph.entry_for(dataclasses.asdict(each))


@pytest.mark.parametrize('extra_colors, clears, entry', [(0, True, 'lit'), (0, False, 'blended'), (1, True, 'blended')])
def test_a_colour_pass_is_the_lit_pass_where_it_opens_the_picture_and_the_blended_one_over_it(extra_colors, clears, entry):
    record = {'program': '', 'recorder': 'devicepass.encode_step', 'extra_colors': extra_colors, 'clears': clears}
    assert framegraph.entry_for(record).id == entry
