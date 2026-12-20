"""The walk of the scene a WebGPU frame draws from, kept while nothing that shapes it changes.

:class:`~OpenGLContext.passes.webgpuscene.SceneWalk` answers what :func:`~OpenGLContext.passes.webgpuscene.walk`
answers, from the last frame's walk while no node was added, removed or re-chosen.  Each test edits one input in
turn and holds the answer to the walk made afresh
(:func:`OpenGLContext.testing.memo.check_memo_inputs`), or counts the nodes a frame visited.  None of it needs a device.
"""
import pytest

from OpenGLContext.passes import webgpuscene
from OpenGLContext.scenegraph import basenodes, grouping, unattached
from OpenGLContext.scenegraph.lod import LOD
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling


def _box():
    return basenodes.Shape(geometry=basenodes.Box())


def _joints(depth, leaf=None):
    """A chain of ``depth`` Transforms with ``leaf`` (a shape or nothing) at the end: a joint hierarchy."""
    node = leaf
    for _ in range(depth):
        node = basenodes.Transform(children=[node] if node is not None else [])
    return node


def _figures(count, joints=20):
    """``count`` figures, each a chain of joints with a shape at its end, and every light of the scene."""
    return [_joints(joints, _box()) for _ in range(count)] + [basenodes.PointLight(location=(0, 3, 0))]


@pytest.fixture
def visits(monkeypatch):
    """A counter of the nodes whose children the walk asked for."""
    counted = [0]
    original = grouping.ChildrenTypedField.byType

    def counting(self, client, types):
        counted[0] += 1
        return original(self, client, types)

    monkeypatch.setattr(grouping.ChildrenTypedField, 'byType', counting)
    return counted


def _shapes(walked):
    return [node for node, _path in walked.shapes]


def _lights(walked):
    return [node for node, _path in walked.lights]


class TestTheWalkIsKept:
    def test_a_second_walk_of_an_unchanged_scene_visits_no_node(self, visits):
        nodes = _figures(5)
        walk = webgpuscene.SceneWalk()
        first = walk.walked(nodes)
        assert visits[0] >= 5 * 20
        visits[0] = 0
        again = walk.walked(nodes)
        assert visits[0] == 0
        assert _shapes(again) == _shapes(first) and len(_shapes(again)) == 5
        assert _lights(again) == _lights(first)

    def test_the_candidates_are_sorted_into_lists_again_only_where_a_geometry_or_a_light_changed(self, monkeypatch):
        sorted_lights = []
        original = webgpuscene.is_projector
        monkeypatch.setattr(webgpuscene, 'is_projector', lambda node: sorted_lights.append(node) or original(node))
        light = basenodes.PointLight(location=(0, 3, 0))
        shape = basenodes.Shape()
        nodes = [*_figures(3)[:-1], light, shape]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        assert len(sorted_lights) == 1
        sorted_lights.clear()
        walk.walked(nodes)
        assert sorted_lights == []
        light.on = False
        assert _lights(walk.walked(nodes)) == [] and len(sorted_lights) == 1
        sorted_lights.clear()
        shape.geometry = basenodes.Sphere()
        # The light is in another top-level node, whose lists stand.
        assert shape in _shapes(walk.walked(nodes)) and sorted_lights == []

    def test_a_shape_at_the_end_of_a_joint_hierarchy_is_found_with_its_path(self):
        deep = _box()
        walked = webgpuscene.SceneWalk().walked([_joints(30, deep)])
        assert _shapes(walked) == [deep]
        assert len(walked.shapes[0][1]) == 31

    def test_a_walk_is_a_list_of_its_own_to_change(self):
        walk = webgpuscene.SceneWalk()
        nodes = _figures(2)
        walk.walked(nodes).shapes.clear()
        assert len(walk.walked(nodes).shapes) == 2

    def test_paths_are_the_same_objects_from_walk_to_walk(self):
        walk = webgpuscene.SceneWalk()
        nodes = _figures(3)
        first = walk.walked(nodes)
        assert all(a[1] is b[1] for a, b in zip(first.shapes, walk.walked(nodes).shapes, strict=True))

    def test_a_still_scene_costs_the_same_visits_at_any_size(self, visits):
        def prepare(n):
            nodes = _figures(n)
            walk = webgpuscene.SceneWalk()
            walk.walked(nodes)

            def work():
                visits[0] = 0
                walk.walked(nodes)
                return visits[0]
            return work

        check_scaling(prepare, n=10, most=1.0, measure='count')


class TestAFrameAsksOnlyWhatChooses:
    def test_a_still_scene_asks_the_nodes_that_choose_whether_their_choice_stands_and_no_other_part_at_any_size(self, monkeypatch):
        asked = [0]
        original = webgpuscene._Structure.current

        def counting(self):
            asked[0] += 1
            return original(self)

        monkeypatch.setattr(webgpuscene._Structure, 'current', counting)

        def prepare(n):
            nodes = [*_figures(n), LOD(range=[10.0], level=[_box(), _box()])]
            walk = webgpuscene.SceneWalk()
            walk.walked(nodes)

            def work():
                asked[0] = 0
                walk.walked(nodes)
                return asked[0]
            return work

        found = check_scaling(prepare, n=10, most=1.0, measure='count')
        assert found.ratio == 1.0
        assert prepare(3)() == 1


class TestAChoiceWalksOnlyWhatHoldsIt:
    def test_a_level_changing_visits_the_nodes_of_its_own_top_level_node_and_no_others(self, visits):
        chain = LOD(level=[basenodes.Group(children=[_box()]), basenodes.Group(children=[_box(), _box()])], range=[10.0])
        nodes = [*_figures(20), chain]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        visits[0] = 0
        chain.show(1)
        walked = walk.walked(nodes)
        assert 0 < visits[0] <= 6
        fresh = webgpuscene.walk(nodes)
        assert len(_shapes(walked)) == 22 and _shapes(walked) == _shapes(fresh)
        assert all(len(a[1]) == len(b[1]) and all(x is y for x, y in zip(a[1], b[1], strict=True)) for a, b in zip(walked.shapes, fresh.shapes, strict=True))
        visits[0] = 0
        walk.walked(nodes)
        assert visits[0] == 0

    def test_the_walk_after_several_choices_is_the_walk_made_afresh(self):
        switches = [basenodes.Switch(choice=[_box(), _box(), basenodes.Group(children=[_box(), basenodes.PointLight(location=(0, 1, 0))])], whichChoice=0)
                    for _ in range(6)]
        chains = [LOD(level=[_box(), _box()], range=[10.0]) for _ in range(6)]
        nodes = [*_figures(4), *switches, *chains]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        for step in range(12):
            switches[step % 6].whichChoice = (step % 3)
            chains[(step * 5) % 6].show(step % 2)
            walked, fresh = walk.walked(nodes), webgpuscene.walk(nodes)
            assert [n for n, _p in walked.shapes] == [n for n, _p in fresh.shapes]
            assert [n for n, _p in walked.lights] == [n for n, _p in fresh.lights]
            assert [p[-1] for p in walked.levelled] == [p[-1] for p in fresh.levelled]


def _building():
    """A building: its walls, and a LOD of a detailed level and a plain one."""
    levels = [basenodes.Group(children=[_box(), _box(), _box()]), basenodes.Group(children=[_box()])]
    chain = LOD(level=levels, range=[10.0])
    return basenodes.Group(children=[_box(), chain]), chain


class TestALevelChangingWalksOnlyTheLevel:
    """A town is one top-level node holding many LOD nodes: one of them changing level walks the level it changed to and no more of the town."""

    def _town(self, buildings=40, streamed=False):
        made = [_building() for _ in range(buildings)]
        chains = [chain for _group, chain in made]
        group = basenodes.Group(children=[each for each, _chain in made])
        top = _Streaming(children=[group]) if streamed else group
        nodes = [top, basenodes.PointLight(location=(0, 3, 0))]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        return walk, nodes, chains

    @pytest.mark.parametrize('streamed', [False, True])
    def test_one_building_changing_level_visits_the_new_level_and_no_other_building(self, visits, streamed):
        walk, nodes, chains = self._town(streamed=streamed)
        chains[17].show(1)
        visits[0] = 0
        walked = walk.walked(nodes)
        assert 0 < visits[0] <= 3
        assert len(_shapes(walked)) == 40 * 4 - 2
        assert _answers(walked) == _answers(webgpuscene.walk(nodes))

    @pytest.mark.parametrize('streamed', [False, True])
    def test_a_walk_after_levels_changed_and_changed_back_is_the_walk_made_afresh(self, streamed):
        walk, nodes, chains = self._town(buildings=12, streamed=streamed)
        for step in range(30):
            chains[(step * 7) % 12].show(step % 2)
            chains[(step * 5 + 1) % 12].show((step // 2) % 2)
            _as_afresh(walk, nodes)

    def test_several_buildings_changing_level_in_one_frame_visit_only_their_levels(self, visits):
        walk, nodes, chains = self._town()
        for number in (3, 11, 29):
            chains[number].show(1)
        visits[0] = 0
        walk.walked(nodes)
        assert 0 < visits[0] <= 9
        assert _answers(walk.walked(nodes)) == _answers(webgpuscene.walk(nodes))

    def test_a_level_that_holds_a_level_choosing_node_is_followed_down(self, visits):
        inner = LOD(level=[_box(), basenodes.Group(children=[_box(), _box()])], range=[10.0])
        outer = LOD(level=[basenodes.Group(children=[inner, _box()]), _box()], range=[10.0])
        nodes = [basenodes.Group(children=[_building()[0] for _ in range(20)] + [outer])]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        inner.show(1)
        visits[0] = 0
        found = _as_afresh(walk, nodes)
        assert len(_shapes(found)) == 20 * 4 + 3
        outer.show(1)
        _as_afresh(walk, nodes)
        inner.show(0)
        outer.show(0)
        _as_afresh(walk, nodes)

    def test_a_kept_building_keeps_its_paths_when_another_changes_level(self):
        walk, nodes, chains = self._town()
        before = {id(node): path for node, path in walk.walked(nodes).shapes}
        chains[5].show(1)
        after = walk.walked(nodes).shapes
        assert len(after) == 40 * 4 - 2
        assert sum(before.get(id(node)) is path for node, path in after) == len(after) - 1

    @pytest.mark.parametrize('bunch', [2, 3, 16])
    def test_the_parts_of_a_tile_are_merged_in_bunches_that_make_the_walk_made_afresh(self, monkeypatch, visits, bunch):
        monkeypatch.setattr(webgpuscene, 'BUNCH', bunch)
        walk, nodes, chains = self._town(buildings=37)
        for step in range(40):
            chains[(step * 11) % 37].show(step % 2)
            visits[0] = 0
            _as_afresh(walk, nodes)
        chains[3].show(1 - chains[3].whichLevel)
        visits[0] = 0
        walk.walked(nodes)
        assert 0 < visits[0] <= 3

    def test_the_levels_a_walk_has_are_the_levels_the_nodes_show(self):
        walk, nodes, chains = self._town(buildings=6)
        chains[2].show(1)
        found = walk.walked(nodes)
        assert [path[-1] for path in found.levelled] == chains


class TestAFrameReadsNoFieldThatWasNotSet:
    """Whether a shape has a geometry and a light is on is read of every candidate only after one of those fields was set."""

    @staticmethod
    def counted(monkeypatch):
        """A counter of the candidates that were asked what they say."""
        reads = [0]
        original = webgpuscene._Structure.said_by_nodes

        def counting(self):
            reads[0] += len(self.candidates)
            return original(self)

        monkeypatch.setattr(webgpuscene._Structure, 'said_by_nodes', counting)
        return reads

    def test_a_still_scene_reads_its_candidates_once(self, monkeypatch):
        reads = self.counted(monkeypatch)
        walk = webgpuscene.SceneWalk()
        nodes = _figures(4)
        first = walk.walked(nodes)
        for _frame in range(3):
            assert _shapes(walk.walked(nodes)) == _shapes(first)
        assert reads[0] == 4 + 1

    @pytest.mark.parametrize('edit', ['geometry set', 'geometry deleted', 'light off'])
    def test_a_field_set_reads_them_again(self, monkeypatch, edit):
        reads = self.counted(monkeypatch)
        walk = webgpuscene.SceneWalk()
        shape, light = _box(), basenodes.PointLight(location=(0, 3, 0))
        nodes = [shape, light]
        walk.walked(nodes)
        if edit == 'geometry set':
            shape.geometry = None
        elif edit == 'geometry deleted':
            del shape.geometry
        else:
            light.on = False
        walked = walk.walked(nodes)
        assert reads[0] == 2 * 2
        assert (_shapes(walked), _lights(walked)) == (_shapes(webgpuscene.walk(nodes)), _lights(webgpuscene.walk(nodes)))

    def test_a_geometry_that_is_no_field_is_asked_every_frame(self):
        class Computed(basenodes.Group):
            """A shape whose geometry is a property over a plain attribute, which sends no message."""

            held = None

            @property
            def geometry(self):
                return self.held

        computed = Computed()
        walk = webgpuscene.SceneWalk()
        assert _shapes(walk.walked([computed])) == []
        computed.held = basenodes.Box()
        assert _shapes(walk.walked([computed])) == [computed]
        computed.held = None
        assert _shapes(walk.walked([computed])) == []


class TestTheWalkFollowsTheScene:
    def test_every_edit_that_changes_the_walk_changes_the_answer(self):
        box = _box()
        group = basenodes.Group(children=[box])
        later = _box()
        switch = basenodes.Switch(choice=[_box(), _box()], whichChoice=0)
        light = basenodes.PointLight(location=(0, 1, 0))
        shape = basenodes.Shape()
        levels = LOD(level=[_box(), _box()], range=[10.0])
        nodes = [group, switch, light, shape, levels]
        walk = webgpuscene.SceneWalk()
        replaced = _box()

        def answer(walked):
            return ([n for n, _p in walked.shapes], [n for n, _p in walked.lights])

        check_memo_inputs(
            lambda: answer(walk.walked(nodes)),
            [
                ('a child appended to a group', lambda: group.children.append(later)),
                ('a child removed from a group', lambda: group.children.remove(box)),
                ('the children of a group replaced', lambda: setattr(group, 'children', [replaced])),
                ('a switch choosing another child', lambda: setattr(switch, 'whichChoice', 1)),
                ('a light turned off', lambda: setattr(light, 'on', False)),
                ('a light turned on', lambda: setattr(light, 'on', True)),
                ('a shape given a geometry', lambda: setattr(shape, 'geometry', basenodes.Sphere())),
                ('a shape whose geometry is taken away', lambda: setattr(shape, 'geometry', None)),
                ('a shape given a geometry again', lambda: setattr(shape, 'geometry', basenodes.Box())),
                ('a shape whose geometry is deleted', lambda: delattr(shape, 'geometry')),
                ('a level of detail showing its other level', lambda: levels.show(1)),
                ('a node added to the scene', lambda: nodes.append(_box())),
                ('a node removed from the scene', lambda: nodes.pop()),
            ],
            fresh=lambda: answer(webgpuscene.walk(nodes)),
        )

    def test_a_node_that_chooses_its_own_children_is_asked_every_frame(self):
        class Quiet(basenodes.Group):
            """Chooses what it draws by a plain attribute, which sends no message."""

            chosen = ()

            def renderedChildren(self, types=None):
                return list(self.chosen)

        first, second = _box(), _box()
        quiet = Quiet()
        quiet.chosen = [first]
        walk = webgpuscene.SceneWalk()
        assert _shapes(walk.walked([quiet])) == [first]
        quiet.chosen = [second]
        assert _shapes(walk.walked([quiet])) == [second]

    def test_a_still_scene_does_not_ask_its_switches_and_levels_what_they_draw(self, monkeypatch):
        switch = basenodes.Switch(choice=[_box(), _box()], whichChoice=0)
        levels = [LOD(level=[_box(), _box()], range=[10.0]) for _ in range(5)]
        nodes = [switch, *levels]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        walk.walked(nodes)
        asked = []
        for cls in (basenodes.Switch, LOD):
            original = cls.renderedChildren
            monkeypatch.setattr(cls, 'renderedChildren', lambda self, *a, _o=original, **k: asked.append(self) or _o(self, *a, **k))
        for _ in range(3):
            walk.walked(nodes)
        assert asked == []
        switch.whichChoice = 1
        assert _shapes(walk.walked(nodes))[0] is switch.choice[1]
        levels[2].show(1)
        asked.clear()
        walk.walked(nodes)
        assert asked, 'a level that changed is asked'

    def test_a_scene_with_other_nodes_is_walked_again(self):
        walk = webgpuscene.SceneWalk()
        first, second = _box(), _box()
        assert _shapes(walk.walked([first])) == [first]
        assert _shapes(walk.walked([second])) == [second]


class TestAHiddenNodeIsNotWalked:
    """A node whose ``visible`` is false (``KHR_node_visibility``, X3D's ``visible``) and everything under it is out of the frame."""

    @staticmethod
    def hidden_group():
        shown, hidden = _box(), _box()
        group = basenodes.Transform(children=[hidden])
        group.visible = False
        return shown, hidden, group

    def test_the_shapes_under_it_are_left_out(self):
        shown, hidden, group = self.hidden_group()
        walked = webgpuscene.walk([shown, group])
        assert [node for node, _path in walked.shapes] == [shown]

    def test_a_hidden_shape_is_left_out(self):
        shown, hidden, _group = self.hidden_group()
        hidden.visible = False
        assert [node for node, _path in webgpuscene.walk([shown, hidden]).shapes] == [shown]

    def test_the_lights_under_it_are_left_out(self):
        light = basenodes.PointLight(location=(0, 3, 0))
        group = basenodes.Transform(children=[light])
        group.visible = False
        assert webgpuscene.walk([group]).lights == []

    def test_a_kept_walk_follows_the_node_being_shown_and_hidden(self):
        shown, hidden, group = self.hidden_group()
        walk = webgpuscene.SceneWalk()
        nodes = [shown, group]
        assert [node for node, _path in walk.walked(nodes).shapes] == [shown]
        group.visible = True
        assert [node for node, _path in walk.walked(nodes).shapes] == [shown, hidden]
        group.visible = False
        assert [node for node, _path in walk.walked(nodes).shapes] == [shown]


class _Streaming(basenodes.Group):
    """A group whose children come and go, as a streamed world's tiles do."""

    walksByChild = True


def _tile(shapes=3, depth=4):
    """A streamed tile: ``shapes`` chains of ``depth`` Transforms, each with a shape at its end."""
    return basenodes.Group(children=[_joints(depth, _box()) for _ in range(shapes)])


def _answers(walked):
    """What a walk found, as the nodes of its shapes and lights and of the paths that lead to them."""
    return ([(node, list(path)) for node, path in walked.shapes], [(node, list(path)) for node, path in walked.lights])


def _as_afresh(walk, nodes):
    found = walk.walked(nodes)
    assert _answers(found) == _answers(webgpuscene.walk(nodes))
    return found


class TestAChoiceAsksOnlyWhoAnnouncedIt:
    """A walk that finds a LOD announced a level asks that node and the nodes that announce nothing, and not every LOD of the town."""

    @pytest.fixture
    def asked(self, monkeypatch):
        """A counter of the LOD nodes asked which children they render."""
        counted = [0]
        original = LOD.renderedChildren

        def counting(self, *args, **named):
            counted[0] += 1
            return original(self, *args, **named)

        monkeypatch.setattr(LOD, 'renderedChildren', counting)
        return counted

    def _town(self, buildings=40):
        made = [_building() for _ in range(buildings)]
        nodes = [basenodes.Group(children=[each for each, _chain in made]), basenodes.PointLight(location=(0, 3, 0))]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        return walk, nodes, [chain for _group, chain in made]

    def test_one_building_changing_level_asks_a_few_nodes_and_not_the_town(self, asked):
        walk, nodes, chains = self._town()
        chains[17].show(1)
        asked[0] = 0
        walked = walk.walked(nodes)
        assert 0 < asked[0] <= 8
        assert _answers(walked) == _answers(webgpuscene.walk(nodes))

    def test_several_buildings_changing_level_ask_those_buildings(self, asked):
        walk, nodes, chains = self._town()
        for number in (3, 11, 29):
            chains[number].show(1)
        asked[0] = 0
        walked = walk.walked(nodes)
        assert 0 < asked[0] <= 24
        assert _answers(walked) == _answers(webgpuscene.walk(nodes))

    def test_more_changes_than_the_walk_remembers_who_made_ask_every_node(self, asked, monkeypatch):
        monkeypatch.setattr(webgpuscene, '_choices', webgpuscene._Choices(kept=2))
        walk, nodes, chains = self._town(buildings=12)
        for number in range(6):
            chains[number].show(1)
        asked[0] = 0
        walked = walk.walked(nodes)
        assert asked[0] >= 12
        assert _answers(walked) == _answers(webgpuscene.walk(nodes))

    def test_levels_changed_over_many_frames_are_the_walk_made_afresh(self):
        walk, nodes, chains = self._town(buildings=12)
        for step in range(40):
            chains[(step * 7) % 12].show(step % 2)
            chains[(step * 5 + 1) % 12].show((step // 2) % 2)
            _as_afresh(walk, nodes)


class TestAStreamingGroupWalksOnlyWhatChanged:
    def _world(self, tiles=5):
        held = [_tile() for _ in range(tiles)]
        group = _Streaming(children=held)
        nodes = [basenodes.Transform(children=[_box(), group, basenodes.PointLight()]), _box()]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        return walk, nodes, group, held

    def test_a_tile_that_arrives_is_the_only_one_walked(self, visits):
        walk, nodes, group, held = self._world()
        group.children = [*held, _tile()]
        visits[0] = 0
        walk.walked(nodes)
        # The transform, the group, and the new tile with its chains.
        assert visits[0] <= 2 + 1 + 3 * 4
        _as_afresh(walk, nodes)

    def test_a_tile_that_leaves_has_no_other_walked(self, visits):
        walk, nodes, group, held = self._world()
        group.children = held[1:]
        visits[0] = 0
        walk.walked(nodes)
        assert visits[0] <= 2
        assert len(_as_afresh(walk, nodes).shapes) == 2 + 4 * 3

    def test_the_shapes_are_in_the_order_a_walk_made_afresh_has_them(self):
        walk, nodes, group, held = self._world()
        group.children = [held[3], _tile(), held[0], held[1]]
        _as_afresh(walk, nodes)

    def test_a_kept_tile_keeps_its_paths(self):
        walk, nodes, group, held = self._world()
        before = {id(node): path for node, path in walk.walked(nodes).shapes}
        group.children = [*held, _tile()]
        after = walk.walked(nodes).shapes
        assert sum(before.get(id(node)) is path for node, path in after) == len(before)

    def test_a_tile_that_leaves_and_comes_back_is_walked_again(self):
        walk, nodes, group, held = self._world()
        group.children = held[1:]
        walk.walked(nodes)
        held[0].children.append(_box())
        group.children = held
        assert len(_as_afresh(walk, nodes).shapes) == 2 + 5 * 3 + 1

    def test_a_node_added_inside_a_tile_is_found(self):
        walk, nodes, group, held = self._world()
        held[2].children[0].children.append(_box())
        assert len(_as_afresh(walk, nodes).shapes) == 2 + 5 * 3 + 1

    def test_a_node_hidden_inside_a_tile_is_left_out(self):
        walk, nodes, group, held = self._world()
        held[2].children[0].visible = False
        assert len(_as_afresh(walk, nodes).shapes) == 2 + 5 * 3 - 1

    def test_a_change_inside_a_tile_is_found_when_another_tile_arrives_in_the_same_frame(self):
        walk, nodes, group, held = self._world()
        held[2].children.append(_box())
        group.children = [*held, _tile()]
        assert len(_as_afresh(walk, nodes).shapes) == 2 + 6 * 3 + 1

    def test_a_switch_inside_a_tile_is_asked_each_frame(self):
        walk, nodes, group, held = self._world()
        switch = basenodes.Switch(choice=[_box(), _joints(1, _box())], whichChoice=0)
        held[1].children.append(switch)
        walk.walked(nodes)
        switch.whichChoice = 1
        _as_afresh(walk, nodes)
        # And in the frame a tile arrives, with the choice made before it.
        switch.whichChoice = 0
        group.children = [*held, _tile()]
        _as_afresh(walk, nodes)

    def test_a_level_chosen_inside_a_tile_is_followed(self):
        walk, nodes, group, held = self._world()
        node = LOD(level=[_box(), _joints(1, _box())], range=[10.0])
        held[1].children.append(node)
        walk.walked(nodes)
        assert node.show(1)
        group.children = [*held, _tile()]
        _as_afresh(walk, nodes)

    def test_a_streaming_group_inside_another_is_followed(self):
        inner = _Streaming(children=[_tile(1)])
        outer = _Streaming(children=[_tile(), basenodes.Group(children=[inner])])
        nodes = [outer]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        inner.children = [*inner.children, _tile(2)]
        assert len(_as_afresh(walk, nodes).shapes) == 3 + 1 + 2

    def test_a_streaming_group_that_was_empty_inside_another_is_followed(self):
        inner = _Streaming(children=[])
        outer = _Streaming(children=[_tile(), basenodes.Group(children=[inner])])
        nodes = [outer]
        walk = webgpuscene.SceneWalk()
        walk.walked(nodes)
        inner.children = [_tile(2)]
        assert len(_as_afresh(walk, nodes).shapes) == 3 + 2

    def test_a_tile_that_arrives_is_the_only_one_asked_what_it_says(self, monkeypatch):
        walk, nodes, group, held = self._world()
        reads = TestAFrameReadsNoFieldThatWasNotSet.counted(monkeypatch)
        with unattached.building():     # as a tile loader makes it, so that no field of the scene counts as set
            arrived = _tile()
        group.children = [*held, arrived]
        walk.walked(nodes)
        # The new tile's shapes, and what is outside the group: the box and the light before and after it, and the box at the top.
        assert reads[0] <= 3 + 3
        _as_afresh(walk, nodes)

    def test_a_geometry_taken_from_a_shape_of_a_kept_tile_is_seen(self):
        walk, nodes, group, held = self._world()
        held[3].children[0].children[0].children[0].children[0].children[0].geometry = None
        group.children = [*held, _tile()]
        assert len(_as_afresh(walk, nodes).shapes) == 2 + 6 * 3 - 1

    def test_the_tiles_terrain_is_a_streaming_group(self):
        from OpenGLContext.scenegraph.tilesterrain import TilesTerrain

        assert TilesTerrain.walksByChild
        assert not basenodes.Group.walksByChild
