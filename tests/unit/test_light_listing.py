"""What the pass keeps of the lights it lists, and when it works it out again.

:class:`OpenGLContext.passes.lightclusterpass.ClusteredLightsMixin` reads a
light from its node once, and keeps the part of a view's listing that no
camera changes. Each test edits one thing those answers are made from.
"""
import pytest

from OpenGLContext.passes.lightclusterpass import ClusteredLightsMixin, read_light, shading_lights
from OpenGLContext.scenegraph.basenodes import PointLight, SpotLight, Transform
from OpenGLContext.scenegraph.nodepath import NodePath


def setting(node, name, value):
    return lambda: setattr(node, name, value)


def check(lister, path, edits, check_memo_inputs):
    check_memo_inputs(
        lambda: lister._lightValues(path),  # noqa: SLF001 the memo under test
        edits,
        fresh=lambda: read_light(path[-1], path.transformMatrix()))


def test_a_point_lights_values_follow_every_edit(check_memo_inputs):
    light = PointLight(location=(1, 2, 3), radius=10.0)
    parent = Transform(children=[light])
    check(ClusteredLightsMixin(), NodePath([parent, light]), {
        'color': setting(light, 'color', (1.0, 0.5, 0.0)),
        'intensity': setting(light, 'intensity', 3.0),
        'location': setting(light, 'location', (4, 5, 6)),
        'radius': setting(light, 'radius', 4.0),
        'attenuation': setting(light, 'attenuation', (0.0, 1.0, 0.0)),
        'ambientIntensity': setting(light, 'ambientIntensity', 0.5),
        'the parent transform': setting(parent, 'translation', (7, 0, 0)),
        # What the glTF loader and its animations write a light's range to
        'the glTF range': setting(light, '_gltf_range', 2.5),
        'the glTF range, animated': setting(light, '_gltf_range', 3.5),
    }, check_memo_inputs)


def test_a_spot_lights_cone_follows_every_edit(check_memo_inputs):
    light = SpotLight(location=(0, 3, 0), direction=(0, -1, 0), radius=10.0)
    check(ClusteredLightsMixin(), NodePath([light]), {
        'direction': setting(light, 'direction', (1, 0, 0)),
        'cutOffAngle': setting(light, 'cutOffAngle', 0.5),
        'beamWidth': setting(light, 'beamWidth', 0.25),
    }, check_memo_inputs)


def test_a_light_nothing_changed_is_not_read_again():
    light = PointLight(location=(1, 2, 3))
    path = NodePath([light])
    lister = ClusteredLightsMixin()
    first = lister._lightValues(path)  # noqa: SLF001 the memo under test
    assert lister._lightValues(path) is first  # noqa: SLF001 as above


class Pass(ClusteredLightsMixin):
    """The pass's side of the listing, with the frame's state set by hand"""

    def __init__(self, paths):
        self.every = paths
        self.limit = 1024
        self.headlight = False
        self._shadow_bindings = []
        self._controlledLights = {}

    def listing(self):
        lit = shading_lights(self.every)
        return self._listingOf(lit, self.limit, self.headlight)


def lamps(count):
    """Paths to `count` lamps, each under a transform."""
    found = []
    for n in range(count):
        light = PointLight(location=(n, 0, 0), radius=3.0)
        found.append(NodePath([Transform(children=[light]), light]))
    return found


def described(listing):
    return (list(map(id, listing.fixed)), list(map(id, listing.listed)), listing.lights,
            listing.positions.tolist(), listing.room, listing.groups,
            list(map(id, listing.group_nodes)), len(listing.scopes))


def test_the_listing_follows_everything_it_is_made_from(check_memo_inputs):
    paths = lamps(12)
    host = Pass(list(paths))
    first = paths[0][-1]

    def fresh():
        other = Pass(host.every)
        other.limit, other.headlight = host.limit, host.headlight
        other._shadow_bindings = host._shadow_bindings
        other._controlledLights = host._controlledLights
        return described(other.listing())

    check_memo_inputs(lambda: described(host.listing()), {
        'a light': setting(first, 'color', (1.0, 0.0, 0.0)),
        'a light switched off': setting(paths[1][-1], 'on', False),
        'a light added': lambda: host.every.extend(lamps(1)),
        'a shadow map': setting(host, '_shadow_bindings', [{'path': paths[3]}]),
        'a zone naming a light': setting(host, '_controlledLights', {first: ['zone']}),
        'a light scoped to its group': setting(paths[4][-1], 'global', False),
        'the headlight': setting(host, 'headlight', True),
        'the limit': setting(host, 'limit', 10),
    }, fresh=fresh)


def test_the_listing_of_lights_nothing_changed_is_kept():
    host = Pass(lamps(12))
    assert host.listing() is host.listing()


@pytest.mark.serial
def test_listing_lights_each_frame_costs_in_proportion_to_them(check_scaling):
    def prepare(count):
        host = Pass(lamps(count))
        host.listing()
        return host.listing

    check_scaling(prepare, n=200, most=7.0)


class SetPass(Pass):
    """A pass that lists the lights of a light set, as a frame does"""

    def __init__(self, paths):
        super().__init__(paths)
        self.reads = 0

    def layerPaths(self, _kind):
        return self.every

    def frame(self):
        return self._listingOf(self.lightSet().shading, self.limit, self.headlight)

    def _lightValues(self, path):
        self.reads += 1
        return super()._lightValues(path)


def test_a_frame_that_changes_no_light_reads_no_light():
    host = SetPass(lamps(40))
    first = host.frame()
    assert host.reads == 40
    assert host.frame() is first
    assert host.reads == 40


def test_a_frame_after_a_light_changed_reads_the_lights_again(check_memo_inputs):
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
