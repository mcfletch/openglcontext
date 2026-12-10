"""A population's crowds posed on a Vulkan device from blend tables the population keeps as columns: the same palettes as the figures' mixers
give, and a frame that reads no mixer."""
import numpy as np
import pytest

from OpenGLContext import entropy
from OpenGLContext.character.animationlod import PoseSchedule
from OpenGLContext.character.crowd import Crowd
from OpenGLContext.character.population import Population
from OpenGLContext.character.routes import Route
from OpenGLContext.loaders.gltf import parse_gltf
from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.scenegraph.basenodes import DirectionalLight
from OpenGLContext.testing.glcontext import vulkan_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit._character_assets import character_glb
from tests.unit.test_character_population import figure

SIZE = (64, 48)
MATRIX_BYTES = 64


@pytest.fixture(autouse=True)
def available():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    entropy.reseed(11)
    yield
    entropy.forget()


@pytest.fixture(scope='module')
def document():
    return parse_gltf(character_glb())


def cast(document, rider=False):
    """Two figures standing, one with an overlay on its leg, and two walkers on a route; with ``rider``, a rider beside them."""
    population = Population(routes=[Route([(0.0, -10.0), (0.0, -100.0)])], schedule=PoseSchedule(seed=7))
    models, nodes = [], []
    for index in range(2):
        model, node = figure(document, x=index - 1.0, z=-4.0)
        overlays = {'leg': ('kick', ('rightUpperLeg',))} if index else None
        population.add_idle(model, node, 'raise', offset=0.3 * index, rate=1.0 + 0.1 * index, overlays=overlays)
        models.append(model)
        nodes.append(node)
    for index in range(2):
        model, node = figure(document, x=0.0, z=-10.0 - 10.0 * index)
        population.add_walker(model, node, 0, walk='kick', idle='raise', stride=1.0, pace=1.4, station=10.0 * index + 5.0, offset=0.2 * index)
        models.append(model)
        nodes.append(node)
    if rider:
        model, node = figure(document, x=2.0, z=-6.0)
        population.add_rider(model, node, base='raise', pedal='kick', legs=('rightUpperLeg',))
        models.append(model)
        nodes.append(node)
    return population, models, nodes


def palettes(context, models):
    """Each mesh's joint matrices as the device's palette holds them, in the order of the models."""
    context.windowsystem.device.wait_idle()
    palette = webgpu_pass(context).skin_palette()
    stored = np.frombuffer(bytes(palette.buffer.read(palette.used * MATRIX_BYTES)), dtype='<f4').reshape(-1, 4, 4)
    found = []
    for model in models:
        for skin, slots, _bind, _slot in model.mixer._skin_plans:  # noqa: SLF001 the mixer offers no public list of its skin plans
            for mesh in skin.meshes:
                base = palette.reserved_base(mesh)
                assert base is not None, 'the mesh holds no range of the palette'
                found.append(stored[base:base + len(slots)].copy())
    return found


def posed(document, monkeypatch, tabled, rider=False, steps=6):
    """The palettes of the cast after ``steps`` frames, posed from the population's tables or from the mixers."""
    if not tabled:
        monkeypatch.setattr(Crowd, 'play_tables', lambda self, members, mode: None)
    population, models, nodes = cast(document, rider=rider)
    children = [*nodes, DirectionalLight(direction=(0.0, -1.0, -1.0))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', temporalAA='off') as context:
        for _ in range(steps):
            population.update(0.13, mode=context)
            drawn_image(context)
        found = palettes(context, models)
        assert not context.windowsystem.device.messages
    monkeypatch.undo()
    return found, population


def test_figures_posed_from_the_tables_have_the_palettes_their_mixers_give(document, monkeypatch):
    tabled, population = posed(document, monkeypatch, True)
    assert population._played and all(held is not None for held in population._played.values())
    mixed, _population = posed(document, monkeypatch, False)
    assert len(tabled) == len(mixed)
    for one, other in zip(tabled, mixed, strict=True):
        assert np.abs(one - other).max() < 1e-5
    assert np.abs(tabled[2] - mixed[3]).max() > 1e-3, 'the walkers are at points of their own'


def test_a_frame_posed_from_the_tables_reads_no_mixer(document, monkeypatch):
    population, models, nodes = cast(document)
    children = [*nodes, DirectionalLight(direction=(0.0, -1.0, -1.0))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', temporalAA='off') as context:
        for _ in range(3):
            population.update(0.1, mode=context)
            drawn_image(context)
        visited = []
        monkeypatch.setattr(Population, '_write_mixers', lambda self, rows: visited.append(rows))
        monkeypatch.setattr(Crowd, 'update', lambda self, *given, **named: visited.append(named))
        assert population.update(0.1, mode=context) == len(models)
        assert not visited


def test_a_rider_is_posed_from_its_mixer_beside_the_figures_of_the_tables(document, monkeypatch):
    tabled, population = posed(document, monkeypatch, True, rider=True)
    rider = len(population) - 1
    assert population._position[rider] == -1 and (population._position[:rider] >= 0).all()
    mixed, _population = posed(document, monkeypatch, False, rider=True)
    for one, other in zip(tabled, mixed, strict=True):
        assert np.abs(one - other).max() < 1e-5


def test_a_figure_that_joins_is_posed_from_tables_made_again(document, monkeypatch):
    population, models, nodes = cast(document)
    later, node = figure(document, x=3.0, z=-5.0)
    children = [*nodes, node, DirectionalLight(direction=(0.0, -1.0, -1.0))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', temporalAA='off') as context:
        for _ in range(2):
            population.update(0.1, mode=context)
            drawn_image(context)
        before = dict(population._played)
        row = population.add_idle(later, node, 'raise', offset=0.5)
        for _ in range(2):
            population.update(0.1, mode=context)
            drawn_image(context)
        assert population._played is not before and population._position[row] >= 0
        assert np.abs(palettes(context, [later])[0] - palettes(context, [models[0]])[0]).max() > 1e-3, 'the newcomer is at its own point of the clip'
