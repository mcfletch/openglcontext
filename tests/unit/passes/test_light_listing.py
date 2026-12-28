"""What the pass keeps of the lights it lists, and when it works it out again.

:class:`OpenGLContext.passes.lightclusterpass.ClusteredLightsMixin` keeps the
part of a view's listing that no camera changes, rewrites the row of a light
whose values changed, and uploads the rows it rewrote. Each test edits one thing
those answers are made from.
"""
import types

import numpy as np
import pytest

from OpenGLContext.passes import lightchoice, lightclusterpass, lightclusters
from OpenGLContext.passes.lightclusterpass import ClusteredLightsMixin, ListedLights
from OpenGLContext.passes.lighttable import LightTable
from OpenGLContext.scenegraph.basenodes import PointLight, Transform
from OpenGLContext.scenegraph.nodepath import NodePath


def setting(node, name, value):
    return lambda: setattr(node, name, value)


class Pass(ClusteredLightsMixin):
    """The pass's side of the listing, with the frame's state set by hand"""

    def __init__(self, paths):
        self.every = paths
        self.limit = 1024
        self.headlight = False
        self.shadowBindings = []
        self.zonePlanner = types.SimpleNamespace(controlledLights={})
        self.table = LightTable(lightclusterpass.read_light)

    def listing(self, camera=None):
        return self._listingOf(self.table.sync(self.every), self.limit, self.headlight, camera)


def lamps(count):
    """Paths to `count` lamps, each under a transform."""
    found = []
    for n in range(count):
        light = PointLight(location=(n, 0, 0), radius=3.0)
        found.append(NodePath([Transform(children=[light]), light]))
    return found


def described(listing):
    rows = listing.rows
    return (list(map(id, listing.fixed)), list(map(id, listing.listed)), rows.lights,
            rows.positions.tolist(), rows.records.tolist(), rows.reaches(1.0).tolist(), listing.room,
            listing.groups, list(map(id, listing.group_nodes)), len(listing.scopes))


def test_the_listing_follows_everything_it_is_made_from(check_memo_inputs):
    paths = lamps(12)
    host = Pass(list(paths))
    first = paths[0][-1]

    def fresh():
        other = Pass(host.every)
        other.limit, other.headlight = host.limit, host.headlight
        other.shadowBindings = host.shadowBindings
        other.zonePlanner = host.zonePlanner
        return described(other.listing())

    check_memo_inputs(lambda: described(host.listing()), {
        'a light': setting(first, 'color', (1.0, 0.0, 0.0)),
        'an intensity': setting(paths[5][-1], 'intensity', 4.0),
        'a radius': setting(paths[6][-1], 'radius', 9.0),
        'a light moved by its transform': setting(paths[7][0], 'translation', (0.0, 5.0, 0.0)),
        'a light switched off': setting(paths[1][-1], 'on', False),
        'a light added': lambda: host.every.extend(lamps(1)),
        'a shadow map': setting(host, 'shadowBindings', [{'path': paths[3]}]),
        'a zone naming a light': setting(host.zonePlanner, 'controlledLights', {first: ['zone']}),
        'a light scoped to its group': setting(paths[4][-1], 'global', False),
        'the headlight': setting(host, 'headlight', True),
        'the limit': setting(host, 'limit', 10),
    }, fresh=fresh)


def test_the_listing_of_lights_nothing_changed_is_kept():
    host = Pass(lamps(12))
    assert host.listing() is host.listing()


def test_a_light_that_changed_is_a_row_rewritten_in_the_listing_kept():
    paths = lamps(12)
    host = Pass(paths)
    first = host.listing()
    paths[5][-1].intensity = 4.0
    again = host.listing()
    assert again is first
    assert again.rows.take_touched().tolist() == [5]
    assert again.rows.records[5, 1, 3] == pytest.approx(4.0)
    assert again.rows.place_version == 0, 'a light that did not move leaves the grid alone'


def test_a_light_that_moved_makes_the_grid_again_and_leaves_the_other_rows():
    paths = lamps(12)
    host = Pass(paths)
    first = host.listing()
    before = first.rows.positions.copy()
    paths[2][0].translation = (0.0, 5.0, 0.0)
    again = host.listing()
    assert again is first
    assert again.rows.place_version == 1
    moved = np.flatnonzero((again.rows.positions != before).any(axis=1))
    assert moved.tolist() == [2]


def test_a_light_that_shades_nothing_and_then_does_makes_the_listing_again():
    paths = lamps(4)
    paths.append(NodePath([lightclusterpass.light_module.SpotLight(location=(0, 3, 0), direction=(0, 0, 0))]))
    host = Pass(paths)
    first = host.listing()
    assert len(first.listed) == 4
    paths[4][-1].direction = (0.0, -1.0, 0.0)
    again = host.listing()
    assert again is not first
    assert len(again.listed) == 5


def listed_x(listing):
    return sorted(listing.rows.positions[:, 0].tolist())


def test_past_the_limit_the_lights_kept_are_the_nearest_to_the_camera():
    host = Pass(lamps(40))
    host.limit = 10
    near_start = host.listing(np.array([0.0, 0.0, 0.0]))
    assert listed_x(near_start) == [float(n) for n in range(10)]
    near_end = host.listing(np.array([39.0, 0.0, 0.0]))
    assert listed_x(near_end) == [float(n) for n in range(30, 40)]


def test_past_the_limit_a_strong_light_far_off_is_kept_before_a_weak_one_near():
    paths = lamps(40)
    paths[30][-1].intensity = 400.0
    host = Pass(paths)
    host.limit = 10
    found = listed_x(host.listing(np.array([0.0, 0.0, 0.0])))
    assert 30.0 in found
    assert 9.0 not in found


def test_past_the_limit_the_lights_are_kept_while_the_camera_has_not_moved_far():
    host = Pass(lamps(40))
    host.limit = 10
    first = host.listing(np.array([0.0, 0.0, 0.0]))
    assert first.hold > 0
    assert host.listing(np.array([first.hold * 0.5, 0.0, 0.0])) is first
    assert host.listing(np.array([first.hold * 2.0, 0.0, 0.0])) is not first


def test_under_the_limit_the_camera_makes_no_difference():
    host = Pass(lamps(12))
    first = host.listing(np.array([0.0, 0.0, 0.0]))
    assert host.listing(np.array([500.0, 0.0, 0.0])) is first
    assert first.camera is None


def test_past_the_limit_a_light_that_flickers_is_a_row_rewritten():
    paths = lamps(40)
    host = Pass(paths)
    host.limit = 10
    camera = np.array([0.0, 0.0, 0.0])
    first = host.listing(camera)
    paths[3][-1].intensity = 2.0
    assert host.listing(camera) is first
    assert first.rows.take_touched().tolist() == [3]


@pytest.mark.serial
def test_listing_lights_each_frame_costs_in_proportion_to_them(check_scaling):
    def prepare(count):
        host = Pass(lamps(count))
        host.listing()
        return host.listing

    check_scaling(prepare, n=200, most=7.0)


class SetPass(Pass):
    """A pass that lists the lights of a light set, as a frame does"""

    def layerPaths(self, _kind):
        return self.every

    def frame(self):
        return self._listingOf(self.lightSet(), self.limit, self.headlight)


@pytest.fixture
def reads(monkeypatch):
    """A list that takes a note of each light read from its node"""
    noted = []
    read = lightclusterpass.read_light

    def counted(node, matrix):
        noted.append(node)
        return read(node, matrix)

    monkeypatch.setattr(lightclusterpass, 'read_light', counted)
    return noted


def test_a_frame_that_changes_no_light_reads_no_light(reads):
    host = SetPass(lamps(40))
    first = host.frame()
    assert len(reads) == 40
    assert host.frame() is first
    assert len(reads) == 40


def test_a_frame_after_a_light_flickered_reads_that_light(reads):
    paths = lamps(40)
    host = SetPass(paths)
    first = host.frame()
    reads.clear()
    paths[9][-1].intensity = 2.0
    assert host.frame() is first
    assert reads == [paths[9][-1]]


def test_a_frame_after_a_light_changed_makes_the_listing_of_what_it_is_now(check_memo_inputs):
    paths = lamps(12)
    host = SetPass(paths)

    def fresh():
        other = Pass(paths)
        other.limit, other.headlight = host.limit, host.headlight
        return described(other.listing())

    check_memo_inputs(lambda: described(host.frame()), {
        'a light': setting(paths[0][-1], 'color', (1.0, 0.0, 0.0)),
        'a light switched off': setting(paths[1][-1], 'on', False),
        'a light moved': setting(paths[2][0], 'translation', (0.0, 5.0, 0.0)),
        'a light added': lambda: paths.extend(lamps(1)),
        'a light removed': lambda: paths.pop(0),
    }, fresh=fresh)


class Buffer:
    """Stands for the texel buffer: ``write(data, offset)`` into an array of RGBA32F texels, each write noted"""

    def __init__(self, texels):
        self.texels = texels.copy()
        self.writes = []

    def write(self, data, offset=0):
        first = offset // 16
        self.texels[first:first + len(data)] = data
        self.writes.append((first, len(data)))


class Recorded(ListedLights):
    """The listed lights' buffer as the texels it was written with, with no GL"""

    def _upload(self, texels):
        self._buffer = Buffer(texels)


def texels_of(rows, scale=1.0):
    """What a buffer holds when everything is made again from `rows`"""
    reaches = rows.reaches(scale)
    grid = lightclusters.LightGrid.build(rows.positions, reaches)
    return lightclusters.pack(grid, rows.positions, reaches, rows.records).texels


def test_a_light_that_flickered_is_the_only_texels_written():
    paths = lamps(40)
    host = Pass(paths)
    held = Recorded()
    held.update(host.listing().rows, 1.0, lambda: None)
    buffer = held._buffer
    paths[9][-1].intensity = 3.0
    paths[10][-1].color = (0.5, 0.0, 0.0)
    paths[30][-1].intensity = 0.5
    listing = host.listing()
    held.update(listing.rows, 1.0, lambda: None)
    assert held._buffer is buffer
    assert buffer.writes == [(9 * 6, 12), (30 * 6, 6)]
    assert np.array_equal(buffer.texels, texels_of(listing.rows))
    held.update(listing.rows, 1.0, lambda: None)
    assert len(buffer.writes) == 2, 'rows nothing changed are not written'


def test_many_lights_that_flickered_are_written_in_one_span():
    paths = lamps(100)
    host = Pass(paths)
    held = Recorded()
    held.update(host.listing().rows, 1.0, lambda: None)
    buffer = held._buffer
    for n in range(0, 100, 3):
        paths[n][-1].intensity = 2.0
    listing = host.listing()
    held.update(listing.rows, 1.0, lambda: None)
    assert buffer.writes == [(0, 99 * 6 + 6 - 0)]
    assert np.array_equal(buffer.texels, texels_of(listing.rows))


def test_a_light_that_moved_has_the_grid_and_the_buffer_made_again():
    paths = lamps(40)
    host = Pass(paths)
    held = Recorded()
    held.update(host.listing().rows, 1.0, lambda: None)
    paths[4][0].translation = (50.0, 0.0, 0.0)
    listing = host.listing()
    held.update(listing.rows, 1.0, lambda: None)
    assert np.array_equal(held._buffer.texels, texels_of(listing.rows))


def test_a_view_of_another_scale_makes_the_grid_again():
    host = Pass(lamps(40))
    held = Recorded()
    rows = host.listing().rows
    held.update(rows, 1.0, lambda: None)
    held.update(rows, 2.0, lambda: None)
    assert np.array_equal(held._buffer.texels, texels_of(rows, 2.0))


def test_the_reach_of_every_light_is_that_of_each_in_turn():
    lights = [lightclusterpass.read_light(path[-1], path.transformMatrix()) for path in lamps(5)]
    ranged = [light.__class__(**{**light.__dict__, 'light_range': 2.0 + n}) for n, light in enumerate(lights)]
    unbounded = [light.__class__(**{**light.__dict__, 'radius': 0.0}) for light in lights]
    rows = lightchoice.LightRows(lights + ranged + unbounded, [0] * 15)
    for scale in (1.0, 2.5, 0.0):
        assert rows.reaches(scale).tolist() == [light.reach(scale) for light in rows.lights]
