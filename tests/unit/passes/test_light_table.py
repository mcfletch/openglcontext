"""The set of a scene's lights a pass keeps between frames.

:class:`OpenGLContext.passes.lighttable.LightTable` answers the same
:class:`~OpenGLContext.passes.lighttable.LightSet` for as long as no light is
added, removed, switched, edited or moved, so what a frame works out from the
lights is worked out once for each set. Each test edits one thing a set is
made from.
"""
import operator

import numpy as np
import pytest

from OpenGLContext.passes import lighttable
from OpenGLContext.passes.lightclusterpass import read_light
from OpenGLContext.passes.lighttable import LightTable, shading_lights
from OpenGLContext.scenegraph.basenodes import DirectionalLight, PointLight, SpotLight, Transform
from OpenGLContext.scenegraph.nodepath import NodePath


def setting(node, name, value):
    return lambda: setattr(node, name, value)


def ranged(node, reach):
    """What a glTF animation does to a light's range: the range, then the radius it is read with"""
    def edit():
        node._gltf_range = reach
        node.radius = reach
    return edit


def lamps(count):
    """Paths to `count` point lights, each under a transform of its own."""
    found = []
    for n in range(count):
        light = PointLight(location=(n, 0, 0), radius=3.0)
        found.append(NodePath([Transform(children=[light]), light]))
    return found


def test_a_set_nothing_changed_is_answered_again():
    paths = lamps(12)
    table = LightTable()
    first = table.sync(paths)
    assert table.sync(paths) is first
    assert table.sync(list(paths)) is first


def test_the_set_is_replaced_by_every_edit_that_changes_what_it_is_made_of(check_memo_inputs):
    paths = lamps(12)
    light = paths[0][-1]
    table = LightTable()
    check_memo_inputs(lambda: id(table.sync(paths)), {
        'shadows': setting(light, 'shadows', False),
        'global': setting(light, 'global', False),
        'a light switched off': setting(paths[1][-1], 'on', False),
        'a light switched on': setting(paths[1][-1], 'on', True),
        'a light added': lambda: paths.append(lamps(1)[0]),
        'a light removed': lambda: paths.pop(5),
        'the lights in another order': lambda: paths.reverse(),
    })


def reading(paths):
    return [read_light(path[-1], path.transformMatrix()) if lighttable.shades(path[-1]) else None
            for path in paths]


def test_the_values_of_a_set_follow_every_edit_to_a_light_it_is_read_from(check_memo_inputs):
    paths = lamps(12)
    spot = SpotLight(location=(0, 3, 0), direction=(0, -1, 0))
    paths.append(NodePath([spot]))
    light = paths[0][-1]
    table = LightTable(read_light)
    first = table.sync(paths)
    check_memo_inputs(lambda: table.sync(paths).values, {
        'color': setting(light, 'color', (1.0, 0.5, 0.0)),
        'intensity': setting(light, 'intensity', 3.0),
        'location': setting(light, 'location', (4, 5, 6)),
        'radius': setting(light, 'radius', 4.0),
        'attenuation': setting(light, 'attenuation', (0.0, 1.0, 0.0)),
        'ambientIntensity': setting(light, 'ambientIntensity', 0.5),
        'the parent transform': setting(paths[2][0], 'translation', (7, 0, 0)),
        'the glTF range': ranged(paths[3][-1], 2.5),
        'the glTF range, animated': ranged(paths[3][-1], 3.5),
        'a cone': setting(spot, 'cutOffAngle', 0.5),
        'a beam': setting(spot, 'beamWidth', 0.25),
        'a direction': setting(spot, 'direction', (1, 0, 0)),
    }, fresh=lambda: reading(paths))
    assert table.sync(paths) is first, 'edits to values leave the set as it is'


def test_the_places_and_strengths_of_a_set_follow_every_edit(check_memo_inputs):
    paths = lamps(8)
    table = LightTable(read_light)
    table.sync(paths)

    def asked():
        found = table.sync(paths)
        return found.places.tolist(), found.strengths.tolist()

    def fresh():
        values = reading(paths)
        return ([[np.nan] * 3 if value is None else list(value.position) for value in values],
                [0.0 if value is None else value.intensity * max(value.color) for value in values])

    check_memo_inputs(asked, {
        'intensity': setting(paths[1][-1], 'intensity', 3.0),
        'color': setting(paths[2][-1], 'color', (0.5, 0.25, 0.0)),
        'location': setting(paths[3][-1], 'location', (9.0, 9.0, 9.0)),
        'the parent transform': setting(paths[4][0], 'translation', (0.0, 7.0, 0.0)),
        'a light switched off': setting(paths[5][-1], 'on', False),
    }, fresh=fresh, same=lambda a, b: np.allclose(a[0], b[0], equal_nan=True) and np.allclose(a[1], b[1]))


def test_a_set_names_the_rows_read_again_since_a_revision():
    paths = lamps(30)
    table = LightTable(read_light)
    lights = table.sync(paths)
    assert lights.revision == 0
    assert lights.changes_since(0) == ()
    paths[4][-1].intensity = 2.0
    assert table.sync(paths) is lights
    assert lights.revision == 1
    paths[9][-1].color = (0.0, 1.0, 0.0)
    paths[11][-1].intensity = 0.5
    table.sync(paths)
    assert lights.revision == 2
    assert lights.changes_since(1) == {9, 11}
    assert lights.changes_since(0) == {4, 9, 11}
    assert lights.changes_since(2) == ()
    assert lights.changes_since(5) is None


def test_a_set_that_has_forgotten_a_revision_says_so():
    paths = lamps(3)
    table = LightTable(read_light)
    lights = table.sync(paths)
    for n in range(lighttable._LOG_LENGTH + 5):
        paths[0][-1].intensity = 1.0 + n
        table.sync(paths)
    assert lights.changes_since(0) is None
    assert lights.changes_since(lights.revision - 2) == {0}


def test_a_flicker_reads_the_light_that_flickered_and_no_other():
    paths = lamps(40)
    read = []

    def counted(node, matrix):
        read.append(node)
        return read_light(node, matrix)

    table = LightTable(counted)
    table.sync(paths, 1)
    assert len(read) == 40
    read.clear()
    paths[7][-1].intensity = 2.0
    paths[8][-1].color = (0.5, 0.5, 0.5)
    table.sync(paths, 1)
    assert read == [paths[7][-1], paths[8][-1]]
    read.clear()
    table.sync(paths, 1)
    assert not read


def test_a_set_made_again_reads_only_the_lights_that_were_edited():
    paths = lamps(40)
    read = []

    def counted(node, matrix):
        read.append(node)
        return read_light(node, matrix)

    table = LightTable(counted)
    first = table.sync(paths, 1)
    read.clear()
    paths[3][-1].on = False
    again = table.sync(paths, 1)
    assert again is not first
    assert read == [], 'the light switched off shades nothing, and the others are as they were'
    assert again.values[3] is None
    assert again.values[4] is first.values[4]


@pytest.mark.serial
def test_a_flicker_costs_the_same_whatever_the_number_of_lights(check_scaling):
    def prepare(count):
        paths = lamps(count)
        table = LightTable(read_light)
        table.sync(paths, 1)
        light = paths[0][-1]
        flicker = [1.0]

        def frame():
            flicker[0] += 0.5
            light.intensity = flicker[0]
            return table.sync(paths, 1)
        return frame

    check_scaling(prepare, n=200, most=2.5)


def test_the_shading_lights_are_those_that_are_on_and_shade(check_memo_inputs):
    paths = lamps(6)
    table = LightTable()

    def asked():
        return [id(path) for path in table.sync(paths).shading]

    def fresh():
        return [id(path) for path in shading_lights(paths)]

    check_memo_inputs(asked, {
        'a light switched off': setting(paths[1][-1], 'on', False),
        'a light switched on': setting(paths[1][-1], 'on', True),
        'a light removed': lambda: paths.pop(0),
        'a light added': lambda: paths.append(NodePath([DirectionalLight()])),
    }, fresh=fresh)


def test_a_still_frame_asks_no_light_anything(monkeypatch):
    paths = lamps(200)
    table = LightTable()
    first = table.sync(paths)
    assert len(first.shading) == 200
    asked = []
    real = lighttable.shades
    monkeypatch.setattr(lighttable, 'shades', lambda node: asked.append(node) or real(node))
    for _frame in range(3):
        again = table.sync(paths)
        assert again is first
        assert again.shading is first.shading
    assert not asked


def test_what_a_set_is_asked_for_is_made_once_for_it():
    paths = lamps(4)
    table = LightTable()
    lights = table.sync(paths)
    made = []

    def make():
        made.append(1)
        return ['answer']
    assert lights.derived('answer', make) is lights.derived('answer', make)
    assert len(made) == 1
    setting(paths[0][-1], 'on', False)()
    other = table.sync(paths)
    assert other is not lights
    assert other.derived('answer', make) is not lights.derived('answer', make)
    assert len(made) == 2


@pytest.mark.serial
def test_a_still_frame_costs_the_same_whatever_the_number_of_lights(check_scaling):
    def prepare(count):
        paths = lamps(count)
        table = LightTable()
        table.sync(paths, 1)
        return lambda: table.sync(paths, 1).shading

    check_scaling(prepare, n=200, most=2.0)


def test_a_still_frame_that_names_its_generation_compares_no_path(monkeypatch):
    paths = lamps(200)
    table = LightTable()
    first = table.sync(paths, 7)
    seen = []
    real = operator.is_
    monkeypatch.setattr(operator, 'is_', lambda a, b: seen.append(1) or real(a, b))
    for _frame in range(3):
        assert table.sync(paths, 7) is first
    assert not seen


def test_a_new_generation_compares_the_paths_again(check_memo_inputs):
    paths = lamps(6)
    table = LightTable()
    generation = [0]
    check_memo_inputs(lambda: id(table.sync(paths, generation[0])), {
        'a light removed': lambda: (paths.pop(0), generation.__setitem__(0, 1)),
        'a light added': lambda: (paths.append(lamps(1)[0]), generation.__setitem__(0, 2)),
    })
    same = table.sync(paths, 3)
    assert table.sync(list(paths), 4) is same


def test_a_moved_light_is_found_without_asking_each_light():
    paths = lamps(50)
    table = LightTable(read_light)
    first = table.sync(paths, 1)
    was = first.values[17]
    paths[17][0].translation = (3.0, 0.0, 0.0)
    assert table.sync(paths, 1) is first
    assert first.changes_since(0) == {17}
    assert first.values[17] != was
    assert first.values[17] == read_light(paths[17][-1], paths[17].transformMatrix())
