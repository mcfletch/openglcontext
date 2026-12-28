"""Shapes that a LightGrid lights are drawn from the static store, each with the grid's light where it is (``passes/device/storedgridlight.py``)."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.device.storedstage import DeviceStored  # noqa: E402 after the skip
from OpenGLContext.passes.device import statetable  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import device_pass  # noqa: E402 after the skip
from OpenGLContext.passes.device.devicepass import DevicePass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.lightgrid import LightGrid  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.helpers import scenes  # noqa: E402 after the skip
from tests.helpers.webgpu_mesh_pool import triangle  # noqa: E402 after the skip

SIZE = (128, 96)


def grid():
    """Light that goes from red at the left to blue at the right, and up from the floor."""
    ambient = [(1.0 - x / 4.0, 0.1 + 0.2 * y, x / 4.0) for _z in range(2) for y in range(3) for x in range(5)]
    return LightGrid(origin=(-4.0, -2.0, -2.0), spacing=(2.0, 2.0, 4.0), counts=(5, 3, 2), ambient=ambient,
                     directional=[(0.4, 0.4, 0.4)] * len(ambient), direction=[(0.0, 0.6, 0.8)] * len(ambient))


def plates():
    """Fifteen static meshes in a lattice, whose geometry is to one side of the place each hangs from."""
    look = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), roughness=0.6, metallic=0.0))
    return [basenodes.Transform(translation=(-3.4 + 1.5 * x, -1.6 + 1.2 * y, 0.0), children=[basenodes.Shape(geometry=triangle(0.0, 0.0, 0.8), appearance=look)])
            for y in range(3) for x in range(5)]


def opened(nodes):
    return scene_context([scenes.no_headlight(), *nodes], size=SIZE, api='vulkan', software=True, ibl='off')


def frames(context, count=3):
    for _ in range(count):
        image = drawn_image(context)
    return image.astype(int)


def singly(monkeypatch):
    """Draw each shape under a grid by itself, with the state of its own that a draw has."""
    original = DeviceStored.stores
    monkeypatch.setattr(DeviceStored, 'stores', lambda self, device, view: original(self, device, view) and (view.sources is None or view.sources[2] is None))


#: What is done to the scene between its frames: a shape moved, the grid's fields edited, the grid gone and come.
EDITS = {
    'nothing': lambda context, light, nodes: None,
    'a shape moved': lambda context, light, nodes: setattr(nodes[0], 'translation', (3.0, 1.2, 0.0)),
    'the intensity': lambda context, light, nodes: setattr(light, 'intensity', 0.3),
    'the light': lambda context, light, nodes: setattr(light, 'ambient', np.asarray(light.ambient)[::-1].copy()),
    'the place': lambda context, light, nodes: setattr(light, 'origin', (-8.0, -2.0, -2.0)),
}


def pictured(edit):
    light, nodes = grid(), plates()
    with opened([light, *nodes]) as context:
        frames(context)
        edit(context, light, nodes)
        image = frames(context, 2)
        stored = len(device_pass(context).last_view.stored)
        assert not context.windowsystem.device.messages
    return image, stored


@pytest.mark.needs_api('vulkan', prefer='software')
@pytest.mark.parametrize('edit', EDITS.values(), ids=EDITS)
def test_the_picture_is_that_of_shapes_drawn_singly(monkeypatch, edit):
    found, stored = pictured(edit)
    assert stored == 15
    singly(monkeypatch)
    expected, alone = pictured(edit)
    assert alone == 0
    assert expected.std() > 5, 'the grid lights something'
    assert np.abs(found - expected).max() <= 1


@pytest.mark.needs_api('vulkan', prefer='software')
def test_a_grid_that_comes_and_goes(monkeypatch):
    def run():
        light, nodes = grid(), plates()
        with opened(nodes) as context:
            made = [frames(context)]
            group = context.getSceneGraph()
            group.children = [*group.children, light]
            made.append(frames(context))
            group.children = [each for each in group.children if each is not light]
            made.append(frames(context))
        return made

    found = run()
    singly(monkeypatch)
    for each, expected in zip(found, run(), strict=True):
        assert np.abs(each - expected).max() <= 1
    assert np.abs(found[0] - found[1]).max() > 10
    assert np.abs(found[0] - found[2]).max() == 0


@pytest.mark.needs_api('vulkan', prefer='software')
def test_a_frame_in_which_nothing_moved_samples_nothing(monkeypatch):
    asked = []
    original = LightGrid.samples
    monkeypatch.setattr(LightGrid, 'samples', lambda self, points: asked.append(len(points)) or original(self, points))
    light, nodes = grid(), plates()
    with opened([light, *nodes]) as context:
        frames(context)
        assert sum(asked) == 15
        frames(context)
        assert sum(asked) == 15
        nodes[0].translation = (3.0, 1.2, 0.0)
        frames(context)
        assert sum(asked) == 16


@pytest.mark.needs_api('vulkan', prefer='software')
def test_shapes_that_leave_and_come_are_lit_where_they_are(monkeypatch):
    """A shape that comes takes the column of one that left, a lightmapped one the column of a shape the grid lit."""
    from PIL import Image

    picture = Image.fromarray(np.full((4, 4, 3), (60, 30, 150), np.uint8))
    picture.info['url'] = 'memory:stored-grid-lightmap'
    texture = basenodes.ImageTexture()
    texture.setImage(picture)

    def run():
        light, nodes = grid(), plates()
        mapped, plain = basenodes.Group(children=nodes[5:]), basenodes.Group(children=nodes[:5])
        baked = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), roughness=0.6, metallic=0.0, lightmapTexture=texture))
        with opened([light, mapped, plain]) as context:
            made = [frames(context)]
            mapped.children = []
            made.append(frames(context))
            for node in nodes[5:10]:
                node.children[0].appearance = baked
            mapped.children = nodes[5:]
            made.append(frames(context, 4))
            for node in nodes[5:10]:
                node.children[0].appearance = nodes[0].children[0].appearance
            made.append(frames(context, 4))
            return made, len(device_pass(context).last_view.stored)

    found, stored = run()
    assert stored == 15
    singly(monkeypatch)
    expected, _alone = run()
    for each, other in zip(found, expected, strict=True):
        assert np.abs(each - other).max() <= 1
    assert np.abs(found[0] - found[2]).max() > 10, 'the lightmap lights otherwise than the grid does'
    assert np.abs(found[0] - found[3]).max() == 0


@pytest.mark.needs_api('vulkan', prefer='software')
@pytest.mark.usefixtures('built_at_once')
def test_posed_figures_under_a_grid(monkeypatch):
    from tests.helpers import vulkan_stored_figures as figures

    original = figures.two_figures

    def lit():
        children, nodes, models = original()
        return [*children, grid()], nodes, models

    monkeypatch.setenv('OPENGLCONTEXT_STORED_FIGURES', '1')
    dark, _planned, _passed = figures.drawn(True)
    monkeypatch.setattr(figures, 'two_figures', lit)
    steps = (0.0, 0.0, 0.0, 0.1, 0.1, 0.1)
    held, _planned, passed = figures.drawn(True, steps=steps)
    assert passed._store.posed_entries()
    singly(monkeypatch)
    alone, _planned, passed = figures.drawn(True, steps=steps)
    assert not passed.last_view.stored
    for each, other in zip(held[3:], alone[3:], strict=True):
        assert np.abs(each - other).max() <= 2
    assert np.abs(held[0] - dark[0]).max() > 10


def patterned(name, colours):
    """A texture of a few squares of ``colours``."""
    from PIL import Image

    texels = np.array(colours, np.uint8)[np.indices((8, 8)).sum(axis=0) // 2 % len(colours)]
    picture = Image.fromarray(texels)
    picture.info['url'] = 'memory:stored-grid-' + name
    texture = basenodes.ImageTexture()
    texture.setImage(picture)
    return texture


@pytest.mark.needs_api('vulkan', prefer='software')
def test_textured_shapes_wear_their_own_pictures(monkeypatch):
    """The maps of a stored shape are found through a table, by a number in its record beside that of its light."""
    def run():
        nodes = plates()
        looks = [basenodes.Appearance(material=PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.6, metallic=0.0, baseTexture=patterned(name, colours)))
                 for name, colours in {'red': [(250, 30, 30), (90, 0, 0)], 'green': [(30, 250, 30), (0, 90, 0)], 'blue': [(30, 30, 250), (0, 0, 90)]}.items()]
        for index, node in enumerate(nodes):
            node.children[0].appearance = looks[index % 3]
        with opened([grid(), *nodes]) as context:
            image = frames(context, 4)
            return image, len(device_pass(context).last_view.stored)

    found, stored = run()
    assert stored == 15
    singly(monkeypatch)
    expected, _alone = run()
    assert np.abs(found - expected).max() <= 1
    assert all((expected[..., channel] > 1.5 * np.delete(expected, channel, axis=2).max(axis=2)).sum() > 40 for channel in range(3)), 'each picture is seen'


class TestTheTable:
    def test_a_row_held_is_there_after_a_reset_and_is_nobody_elses(self):
        table = statetable.StateTable(4)
        table.add(b'AAAA')
        row = table.hold()
        table.write([row], [b'KEEP'])
        table.reset()
        others = [table.add(each) for each in (b'BBBB', b'KEEP', b'CCCC')]
        assert 0 not in others and row not in others and len(set(others)) == 3
        data = table.data()
        assert data[4 * row:4 * row + 4] == b'KEEP'
        assert data[:4] == bytes(4)

    def test_rows_let_go_are_forgotten_as_the_next_frame_begins(self):
        table = statetable.StateTable(4)
        table.write([table.hold()], [b'KEEP'])
        table.release()
        assert b'KEEP' in table.data()
        table.reset()
        assert table.data() == bytes(4) and len(table) == 1

    def test_rows_are_the_states_pack_state_makes(self):
        light = (0.1, 0.2, 0.3), (0.4, 0.5, 0.6), (0.0, 1.0, 0.0)
        rows = statetable.pack_grid_states(*(np.array([each, each]) for each in light))
        assert rows == [statetable.pack_state(grid=light)] * 2
