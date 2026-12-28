"""A population's crowds posed on a Vulkan device from blend tables the population keeps as columns: the same palettes as the figures' mixers
give, and a frame that reads no mixer."""
import numpy as np
import pytest

from OpenGLContext import entropy
from OpenGLContext.character import deviceskeleton
from OpenGLContext.character.animationlod import PoseSchedule
from OpenGLContext.character.crowd import Crowd
from OpenGLContext.character.population import Population
from OpenGLContext.character.routes import Route
from OpenGLContext.loaders.gltf import parse_gltf
from OpenGLContext.passes.renderpass import device_pass
from OpenGLContext.scenegraph.basenodes import DirectionalLight, Transform
from OpenGLContext.testing.glcontext import vulkan_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers._character_assets import character_glb
from tests.helpers.character_population import figure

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
    """Two figures standing, one with an overlay on its leg, and two walkers on a route; with ``rider``, a rider beside them, riding a
    route of its own."""
    population = Population(routes=[Route([(0.0, -10.0), (0.0, -100.0)]), Route([(2.0, -6.0), (2.0, -100.0)])],
                            schedule=PoseSchedule(seed=7))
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
        population.add_rider(model, node, base='raise', pedal='kick', legs=('rightUpperLeg',), route=1, wheels=[Transform()])
        models.append(model)
        nodes.append(node)
    return population, models, nodes


def palettes(context, models):
    """Each mesh's joint matrices as the device's palette holds them, in the order of the models."""
    context.windowsystem.device.wait_idle()
    palette = device_pass(context).skin_palette()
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
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}) as context:
        for _ in range(steps):
            population.update(0.13, mode=context)
            drawn_image(context)
        found = palettes(context, models)
        assert not context.windowsystem.device.messages
    monkeypatch.undo()
    return found, population


def test_figures_posed_from_the_tables_have_the_palettes_their_mixers_give(document, monkeypatch):
    tabled, population = posed(document, monkeypatch, True)
    assert (population._position >= 0).all(), 'every figure is posed from tables'
    mixed, _population = posed(document, monkeypatch, False)
    assert len(tabled) == len(mixed)
    for one, other in zip(tabled, mixed, strict=True):
        assert np.abs(one - other).max() < 1e-5
    assert np.abs(tabled[2] - mixed[3]).max() > 1e-3, 'the walkers are at points of their own'


def test_a_frame_posed_from_the_tables_reads_no_mixer(document, monkeypatch):
    population, models, nodes = cast(document)
    children = [*nodes, DirectionalLight(direction=(0.0, -1.0, -1.0))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}) as context:
        for _ in range(3):
            population.update(0.1, mode=context)
            drawn_image(context)
        visited = []
        monkeypatch.setattr(Population, '_write_mixers', lambda self, rows: visited.append(rows))
        monkeypatch.setattr(Crowd, 'update', lambda self, *given, **named: visited.append(named))
        assert population.update(0.1, mode=context) == len(models)
        assert not visited


def test_a_rider_pedalling_is_posed_from_the_tables_with_the_palettes_its_mixer_gives(document):
    population, models, nodes = cast(document, rider=True)
    rider = len(population) - 1
    wheel = population._riders[rider].wheels[0]
    children = [*nodes, DirectionalLight(direction=(0.0, -1.0, -1.0))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}) as context:
        for _ in range(4):
            population.update(0.13, mode=context)
            drawn_image(context)
        assert (population._position >= 0).all(), 'the rider is posed from tables too'
        assert wheel.rotation[3] == pytest.approx((-population.travel[rider] / 0.34) % (2 * np.pi), abs=1e-6)
        pedalling = palettes(context, models)[-1]
        mixer = models[rider].mixer
        population._write_mixers(np.array([rider]))        # the mixer is given what the tables were
        assert mixer.layer('pedal').weight == 1.0
        mixer.apply()
        (skin, _slots, _bind, _slot), = mixer._skin_plans  # noqa: SLF001 the mixer offers no public list of its skin plans
        assert np.abs(pedalling - np.asarray(skin.meshes[0].skin_matrices, 'f4')).max() < 1e-5
        mixer.layer('pedal').weight = 0.0
        mixer.apply()
        assert np.abs(pedalling - np.asarray(skin.meshes[0].skin_matrices, 'f4')).max() > 1e-3, 'the pedals have moved the leg'
        # A vehicle that has not moved since the last pose has its pedals stilled.
        population.walkers.pace[:] = 0.0
        for _ in range(40):
            population.update(0.13, mode=context)
            drawn_image(context)
        mixer.layer('pedal').weight = 0.0
        population._write_mixers(np.array([rider]))
        assert mixer.layer('pedal').weight == 0.0
        mixer.apply()
        assert np.abs(palettes(context, models)[-1] - np.asarray(skin.meshes[0].skin_matrices, 'f4')).max() < 1e-5
        assert not context.windowsystem.device.messages


def test_a_figure_that_joins_is_posed_from_tables_made_again(document, monkeypatch):
    population, models, nodes = cast(document)
    later, node = figure(document, x=3.0, z=-5.0)
    children = [*nodes, node, DirectionalLight(direction=(0.0, -1.0, -1.0))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}) as context:
        for _ in range(2):
            population.update(0.1, mode=context)
            drawn_image(context)
        before = list(population._played)
        row = population.add_idle(later, node, 'raise', offset=0.5)
        for _ in range(2):
            population.update(0.1, mode=context)
            drawn_image(context)
        assert population._played != before and population._position[row] >= 0
        assert np.abs(palettes(context, [later])[0] - palettes(context, [models[0]])[0]).max() > 1e-3, 'the newcomer is at its own point of the clip'


@pytest.fixture(scope='module')
def other_build():
    """The same rig with longer bones: figures of it are posed from another rest pose."""
    return parse_gltf(character_glb(bone=0.17))


def two_builds(document, other_build):
    """Two figures of each build, one of each standing and one walking."""
    population = Population(routes=[Route([(0.0, -10.0), (0.0, -100.0)])], schedule=PoseSchedule(seed=7))
    models, nodes = [], []
    for index, build in enumerate((document, other_build, document, other_build)):
        model, node = figure(build, x=index - 2.0, z=-6.0)
        if index < 2:
            population.add_idle(model, node, 'raise', offset=0.2 * index + 0.1)
        else:
            population.add_walker(model, node, 0, walk='kick', idle='raise', stride=1.0, pace=1.4, station=7.0 * index, offset=0.3 * index)
        models.append(model)
        nodes.append(node)
    return population, models, nodes


def dispatches(monkeypatch):
    """The passes of every set of dispatches a device's skeletons make from here on."""
    made = []
    real = deviceskeleton.DeviceSkeleton._dispatch

    def counting(self, *passes, **named):
        made.append([each[0] for each in passes])
        return real(self, *passes, **named)

    monkeypatch.setattr(deviceskeleton.DeviceSkeleton, '_dispatch', counting)
    return made


def test_figures_of_two_builds_on_one_rig_are_posed_by_one_set_of_dispatches_from_one_set_of_tables(document, other_build, monkeypatch):
    population, models, nodes = two_builds(document, other_build)
    assert len(population.crowds) == 2
    children = [*nodes, DirectionalLight(direction=(0.0, -1.0, -1.0))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}) as context:
        for _ in range(3):
            population.update(0.13, mode=context)
            drawn_image(context)
        made = dispatches(monkeypatch)
        monkeypatch.setattr(Crowd, 'pose_tables', lambda *given, **named: pytest.fail('a crowd was posed on its own'))
        assert population.update(0.13, mode=context) == len(models)
        assert made == [['blend', 'world', 'palette']]
        drawn_image(context)
        found = palettes(context, models)
        assert not context.windowsystem.device.messages
        population._write_mixers(np.arange(len(models)))        # the mixers are given the times the tables were
        for model in models:
            model.mixer.apply()
        for model, one in zip(models, found, strict=True):
            (skin, _slots, _bind, _slot), = model.mixer._skin_plans  # noqa: SLF001 the mixer offers no public list of its skin plans
            assert np.abs(one - np.asarray(skin.meshes[0].skin_matrices, 'f4')).max() < 1e-5


def test_some_of_the_figures_of_two_builds_are_posed_and_the_rest_keep_their_poses(document, other_build):
    population, models, nodes = two_builds(document, other_build)
    children = [*nodes, DirectionalLight(direction=(0.0, -1.0, -1.0))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}) as context:
        for _ in range(3):
            population.update(0.13, mode=context)
            drawn_image(context)
        before = palettes(context, models)
        population.clock += 0.3
        population._pose_rows(np.array([1, 2]), context)
        after = palettes(context, models)
        changed = [bool(np.abs(one - other).max() > 1e-4) for one, other in zip(before, after, strict=True)]
        assert changed == [False, True, True, False]
        population._write_mixers(np.array([1, 2]))
        for row in (1, 2):
            models[row].mixer.apply()
            (skin, _slots, _bind, _slot), = models[row].mixer._skin_plans  # noqa: SLF001 the mixer offers no public list of its skin plans
            assert np.abs(after[row] - np.asarray(skin.meshes[0].skin_matrices, 'f4')).max() < 1e-5


def test_bounds_are_refreshed_a_few_figures_a_frame(document, monkeypatch):
    population, models, nodes = cast(document)
    population.bounds_interval, population.bounds_budget = 0.5, 1
    refreshed = []
    real = Crowd.update

    def update(self, dt, **named):
        if named.get('bounds'):
            refreshed.extend(named['members'])
        return real(self, dt, **named)

    monkeypatch.setattr(Crowd, 'update', update)
    children = [*nodes, DirectionalLight(direction=(0.0, -1.0, -1.0))]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}) as context:
        population.update(0.1, mode=context)
        assert len(refreshed) == len(models), 'a figure posed for the first time has its bounds made'
        per_frame = []
        for _ in range(12):
            refreshed.clear()
            population.update(0.1, mode=context)
            drawn_image(context)
            per_frame.append(len(refreshed))
    assert max(per_frame) == 1
    assert sum(per_frame) >= len(models), 'every figure has had its turn'
