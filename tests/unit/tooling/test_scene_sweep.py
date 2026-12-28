"""``scripts/scene_sweep.py``: the scenes it generates, the measurements it makes and the table it reports.

The scenes are built here and not drawn, except by one test that runs a measurement where the machine can render.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys
from types import ModuleType

import numpy as np
import pytest
from OpenGLContext.testing.paths import tests_root

SCRIPT = tests_root(__file__).parent / 'scripts' / 'scene_sweep.py'


@pytest.fixture(scope='module')
def sweep() -> ModuleType:
    spec = importlib.util.spec_from_file_location('scene_sweep_under_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def shapes_of(built):
    """The ``Shape`` nodes under a built scene's transforms, in order."""
    from OpenGLContext.scenegraph import basenodes
    found = []
    for child in built.children:
        for inner in getattr(child, 'children', None) or ():
            if isinstance(inner, basenodes.Shape):
                found.append(inner)
    return found


class TestScenes:
    def test_every_scene_of_every_axis_has_its_own_label(self, sweep):
        for axis, scenes in sweep.AXES.items():
            labels = [label for label, _ in scenes]
            assert len(labels) == len(set(labels)), axis

    def test_a_scene_changes_only_fields_that_params_has(self, sweep):
        names = {field.name for field in sweep.dataclasses.fields(sweep.Params)}
        for axis, scenes in sweep.AXES.items():
            for label, changes in scenes:
                assert set(changes) <= names, (axis, label)

    def test_an_unknown_scene_names_the_ones_there_are(self, sweep):
        with pytest.raises(KeyError, match='u10'):
            sweep.params_for('unique', 'nonesuch')

    def test_the_reference_is_the_defaults(self, sweep):
        assert sweep.params_for('reference', 'default') == sweep.Params()

    def test_the_unique_axis_keeps_the_shapes_and_the_triangles_and_varies_the_meshes(self, sweep):
        scenes = [sweep.params_for('unique', label) for label, _ in sweep.AXES['unique']]
        assert [p.unique for p in scenes] == [1, 10, 100, 1000, 1000]
        assert {(p.shapes, p.triangles) for p in scenes} == {(1000, 96)}

    def test_the_static_scenes_mark_their_meshes_static_as_a_loaded_document_does(self, sweep):
        assert not sweep.params_for('unique', 'u1000').static
        assert sweep.params_for('unique', 'u1000-static').static
        assert sweep.params_for('materials', 'tex1000-static').static

    def test_the_near_light_scenes_reach_a_few_metres(self, sweep):
        assert sweep.params_for('lights', 'point64').light_radius > 10
        assert sweep.params_for('lights', 'point64-near').light_radius < 10

    def test_the_size_axis_holds_the_total_triangles_within_a_few_per_cent(self, sweep):
        totals = []
        for label, _ in sweep.AXES['size']:
            params = sweep.params_for('size', label)
            rings, segments = sweep.sphere_dimensions(params.triangles)
            totals.append(params.shapes * 2 * segments * (rings - 1))
        assert max(totals) / min(totals) < 1.12

    @pytest.mark.parametrize('wanted', [12, 96, 192, 960, 9600])
    def test_a_sphere_has_about_the_triangles_asked_for(self, sweep, wanted):
        positions, normals, indices, texcoords = sweep.sphere_arrays(wanted, 3)
        assert len(indices) % 3 == 0
        assert abs(len(indices) // 3 - wanted) <= 0.12 * wanted
        assert indices.max() < len(positions) == len(normals) == len(texcoords)

    def test_two_seeds_make_meshes_that_share_no_vertex_data(self, sweep):
        first = sweep.sphere_arrays(96, 1)[0]
        second = sweep.sphere_arrays(96, 2)[0]
        assert first.shape == second.shape
        assert not np.allclose(first, second)

    def test_one_seed_makes_the_same_mesh_every_time(self, sweep):
        again = sweep.sphere_arrays(96, 5)
        for a, b in zip(sweep.sphere_arrays(96, 5), again, strict=True):
            assert np.array_equal(a, b)

    def test_a_sphere_is_closed_so_each_edge_is_in_two_triangles(self, sweep):
        _, _, indices, _ = sweep.sphere_arrays(192, 0)
        edges: dict[tuple[int, int], int] = {}
        for a, b, c in indices.reshape(-1, 3):
            for edge in ((a, b), (b, c), (c, a)):
                key = tuple(sorted((int(edge[0]), int(edge[1]))))
                edges[key] = edges.get(key, 0) + 1
        assert set(edges.values()) == {2}

    @pytest.mark.parametrize('count', [10, 400, 8000])
    def test_a_field_of_any_count_stands_inside_the_square_and_is_the_same_each_time(self, sweep, count):
        places = sweep.layout(count)
        assert places == sweep.layout(count)
        assert len(places) == count
        reach = sweep.FIELD * 1.05
        assert all(abs(x) <= reach and abs(z) <= reach and radius > 0.0 for x, _, z, radius in places)

    def test_the_share_of_shapes_follows_the_fraction(self, sweep):
        assert sum(sweep.share_of(i, 0.1) for i in range(1000)) == 100
        assert sum(sweep.share_of(i, 0.5) for i in range(1000)) == 500
        assert not any(sweep.share_of(i, 0.0) for i in range(1000))

    def test_the_screen_axis_sets_each_pass_in_the_environment(self, sweep):
        assert sweep.environment_for(sweep.params_for('screen', 'ssr'))['OPENGLCONTEXT_REFLECTIONS'] == 'screen'
        assert sweep.environment_for(sweep.params_for('screen', 'none'))['OPENGLCONTEXT_REFLECTIONS'] == 'off'
        assert sweep.environment_for(sweep.params_for('screen', 'taau'))['OPENGLCONTEXT_TAA'] == 'taau'

    def test_shadows_are_on_in_the_environment_only_for_a_scene_with_shadow_casters(self, sweep):
        assert sweep.environment_for(sweep.params_for('lights', 'point4'))['OPENGLCONTEXT_SHADOWS'] == '0'
        assert sweep.environment_for(sweep.params_for('shadows', 'point4'))['OPENGLCONTEXT_SHADOWS'] == '1'


class TestBuilding:
    def test_the_unique_axis_builds_as_many_meshes_as_it_says(self, sweep):
        for label, wanted in (('u1', 1), ('u10', 10), ('u100', 100)):
            built = sweep.build(sweep.params_for('unique', label))
            meshes = {id(shape.geometry): shape.geometry for shape in shapes_of(built) if shape.geometry.__class__.__name__ == 'PBRMesh'}
            assert len(meshes) == wanted
            assert built.summary['shapes'] == 1000

    def test_the_moving_axis_moves_that_many_transforms_a_frame(self, sweep):
        built = sweep.build(sweep.params_for('moving', 'n10'))
        before = [tuple(child.translation) for child in built.children if hasattr(child, 'translation')]
        built.update(30, 1.0 / 60.0)
        after = [tuple(child.translation) for child in built.children if hasattr(child, 'translation')]
        assert sum(a != b for a, b in zip(before, after, strict=True)) == 10
        assert built.summary['moving'] == 10

    def test_a_swaying_camera_moves_the_viewpoint_and_a_still_one_does_not(self, sweep):
        from OpenGLContext.scenegraph import basenodes
        for label, moves in (('sway', True), ('still', False)):
            built = sweep.build(sweep.params_for('camera', label))
            viewpoint = next(child for child in built.children if isinstance(child, basenodes.Viewpoint))
            start = tuple(viewpoint.position)
            built.update(20, 1.0 / 60.0)
            assert (tuple(viewpoint.position) != start) is moves

    def test_the_lights_are_as_many_and_of_the_kind_asked(self, sweep):
        from OpenGLContext.scenegraph import basenodes
        for label, kind, count in (('point16', basenodes.PointLight, 16), ('spot4', basenodes.SpotLight, 4), ('sun4', basenodes.DirectionalLight, 4)):
            built = sweep.build(sweep.params_for('lights', label))
            assert len([c for c in built.children if isinstance(c, kind)]) == count

    def test_blended_and_masked_shapes_are_the_share_asked_for(self, sweep):
        built = sweep.build(sweep.params_for('transparency', 'blend0.1'))
        modes = [str(shape.appearance.alphaMode) for shape in shapes_of(built)[1:]]
        assert modes.count('BLEND') == 40
        built = sweep.build(sweep.params_for('transparency', 'mask0.5'))
        modes = [str(shape.appearance.alphaMode) for shape in shapes_of(built)[1:]]
        assert modes.count('MASK') == 200

    def test_the_materials_axis_makes_that_many_appearances(self, sweep):
        built = sweep.build(sweep.params_for('materials', 'm100'))
        assert len({id(shape.appearance) for shape in shapes_of(built)[1:]}) == 100

    def test_a_scene_built_twice_has_the_same_places(self, sweep):
        def places() -> list[tuple[float, ...]]:
            built = sweep.build(sweep.params_for('unique', 'u10'))
            return [tuple(child.translation) for child in built.children if hasattr(child, 'translation')]
        assert places() == places()

    def test_the_tiny_scene_is_one_cube_and_one_light(self, sweep):
        from OpenGLContext.scenegraph import basenodes
        built = sweep.build(sweep.params_for('tiny', 'cube'))
        assert built.summary['shapes'] == 1
        assert len([c for c in built.children if isinstance(c, basenodes.DirectionalLight)]) == 1


class TestRunning:
    def test_a_run_is_the_reference_then_each_scene_on_each_api_and_size(self, sweep):
        todo = sweep.cases(['tiny'], ['gl', 'vulkan'], ['1920x1080', '3840x2160'])
        assert len(todo) == 2 * 2 * (1 + len(sweep.AXES['tiny']))
        assert todo[0] == sweep.Case('reference', 'default', 'gl', '1920x1080')

    def test_scenes_name_single_cases_without_the_reference(self, sweep):
        todo = sweep.cases([], ['gl'], ['1920x1080'], scenes=['shadows/spot4', 'tiny/cube'])
        assert todo == [sweep.Case('shadows', 'spot4', 'gl', '1920x1080'), sweep.Case('tiny', 'cube', 'gl', '1920x1080')]

    def test_an_unknown_scene_names_the_ones_there_are(self, sweep):
        with pytest.raises(ValueError, match='spot4'):
            sweep.cases([], ['gl'], ['1920x1080'], scenes=['shadows/nonesuch'])

    def test_an_unknown_axis_names_the_ones_there_are(self, sweep):
        with pytest.raises(ValueError, match='unique'):
            sweep.cases(['nonesuch'], ['gl'], ['1920x1080'])

    def test_a_pinned_ladder_and_the_tree_reach_the_child(self, sweep):
        environment = sweep.child_environment({'WAYLAND_DISPLAY': 'wayland-0', 'DISPLAY': ':0'}, 'gl', '/engine:/pyopengl', 'linux')
        assert environment['PYTHONPATH'] == '/engine:/pyopengl'
        assert environment['OPENGLCONTEXT_QUALITY_TARGET_MS'] == sweep.PINNED_TARGET
        assert environment['OPENGLCONTEXT_BACKEND'] == 'egl'
        assert 'WAYLAND_DISPLAY' not in environment and 'DISPLAY' not in environment

    def test_vulkan_and_windows_draw_on_the_offscreen_window_system(self, sweep):
        assert sweep.child_environment({}, 'vulkan', 'x', 'linux')['OPENGLCONTEXT_BACKEND'] == 'offscreen'
        assert sweep.child_environment({}, 'gl', 'x', 'win32')['OPENGLCONTEXT_BACKEND'] == 'offscreen'

    def test_an_unknown_api_is_refused(self, sweep):
        with pytest.raises(ValueError, match='vulkan'):
            sweep.child_environment({}, 'metal', 'x', 'linux')

    def test_trees_are_labelled_paths_and_a_label_is_used_once(self, sweep):
        assert sweep.parse_trees(['base=/a:/b', 'head=/c']) == [('base', '/a:/b'), ('head', '/c')]
        with pytest.raises(ValueError, match='LABEL'):
            sweep.parse_trees(['/a'])
        with pytest.raises(ValueError, match='one label'):
            sweep.parse_trees(['x=/a', 'x=/b'])

    def test_with_no_tree_the_checkout_the_script_is_in_is_drawn(self, sweep):
        (label, path), = sweep.parse_trees([])
        assert label == 'here' and str(SCRIPT.parents[1]) in path


class TestReporting:
    def test_the_summary_is_in_milliseconds_a_frame(self, sweep):
        report = sweep.summarise(blocks=[2.0, 1.0, 3.0], draws=[0.5, 0.7], updates=[0.1, 0.1], cpu_seconds=0.6, frames=300, gpu=[1.0, 3.0, 2.0])
        assert report['frame'] == 2.0 and report['frame_min'] == 1.0 and report['frame_max'] == 3.0
        assert report['cpu'] == pytest.approx(2.0) and report['gpu'] == 2.0 and report['draw'] == pytest.approx(0.6)

    def test_a_device_with_no_gpu_timer_has_no_gpu_figure(self, sweep):
        assert 'gpu' not in sweep.summarise(blocks=[1.0], draws=[1.0], updates=[0.0], cpu_seconds=0.1, frames=10, gpu=[])

    def test_nothing_timed_is_refused(self, sweep):
        with pytest.raises(ValueError, match='no frames'):
            sweep.summarise(blocks=[], draws=[], updates=[], cpu_seconds=0.0, frames=0, gpu=[])

    def test_the_change_is_the_medians_in_per_cent(self, sweep):
        assert sweep.compare([1.0, 2.0, 3.0], [3.0, 4.0, 5.0]) == 100.0
        assert sweep.compare([2.0], [1.0]) == -50.0
        assert sweep.compare([], [1.0]) is None and sweep.compare([0.0], [1.0]) is None

    def test_the_table_gives_each_trees_median_and_the_change_from_the_first(self, sweep):
        rows = [{'tree': tree, 'axis': 'unique', 'label': 'u10', 'api': 'gl', 'size': '1920x1080', 'frame': value}
                for tree, value in (('base', 2.0), ('head', 3.0), ('base', 2.2), ('head', 3.3))]
        rows.append({'tree': 'head', 'axis': 'unique', 'label': 'u100', 'api': 'gl', 'size': '1920x1080', 'error': 'exit 1'})
        text = sweep.table(rows)
        assert 'head/base' in text and '+50.0%' in text and 'u100' not in text

    def test_the_report_command_reads_a_file(self, sweep, tmp_path, capsys):
        path = tmp_path / 'run.jsonl'
        path.write_text(json.dumps({'tree': 'here', 'axis': 'tiny', 'label': 'cube', 'api': 'gl', 'size': '1920x1080', 'frame': 0.7}) + '\n')
        assert sweep.main(['report', str(path)]) == 0
        assert 'cube' in capsys.readouterr().out

    def test_a_quiet_gpu_is_waited_for_until_it_reads_idle(self, sweep, monkeypatch):
        readings = iter([80.0, 40.0, 2.0])
        monkeypatch.setattr(sweep, 'gpu_busy', lambda: next(readings))
        monkeypatch.setattr(sweep.time, 'sleep', lambda seconds: None)
        assert sweep.quiet_gpu(30.0) == 2.0


@pytest.mark.visual
def test_a_measurement_of_the_tiny_scene_reports_its_timings(tmp_path):
    """The worker draws a scene in a process of its own; it needs a context, so it skips where there is none."""
    from OpenGLContext.testing.glcontext import gl_available
    if not gl_available():
        pytest.skip('no GL context can be made here')
    import subprocess
    out = tmp_path / 'run.jsonl'
    done = subprocess.run([sys.executable, str(SCRIPT), 'run', '--axes', 'tiny', '--apis', 'gl', '--settle', '0.5', '--seconds', '0.5', '--min-frames', '10',
                           '--lock', '', '--busy-wait', '0', '--env', 'OPENGLCONTEXT_PROGRAM_CACHE=0', '--out', str(out), '--capture-dir', str(tmp_path / 'pictures')],
                          capture_output=True, text=True, timeout=300, check=False)
    assert done.returncode == 0, done.stderr
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [row['label'] for row in rows] == ['default', 'cube', 'cube-shadows']
    for row in rows:
        assert 'error' not in row, row
        assert row['frame'] > 0.0 and row['cpu'] > 0.0 and row['counts']['shapes'] >= 1
        assert row['linked_programs'] >= 1 and row['compiled_shaders'] >= row['linked_programs'], row
    assert len(list((tmp_path / 'pictures').glob('*.png'))) == 3


def test_every_scene_the_list_names_can_be_run_by_that_name(sweep):
    for axis, label in sweep.scene_names():
        case, = sweep.cases([], ['gl'], ['64x64'], ['%s/%s' % (axis, label)])
        assert (case.axis, case.label) == (axis, label)
