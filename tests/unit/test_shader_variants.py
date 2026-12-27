"""The lit program in one variant for each combination of optional parts the scene's materials need.

``shaderFeatures`` of ``auto`` draws each opaque shape with a program holding the parts that
shape's material needs and no others. What a frame shows is what the program with every part
shows: the tests hold each scene against itself drawn with ``all``.
"""
import logging

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.passes import pbrpass, renderpass, shaderfeatures
from OpenGLContext.passes.pbrpass import PBRPass, PBRShaderProgram
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.multitexture import MultiTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.reflector import PlanarReflector
from OpenGLContext.testing.scenes import drawn_image
from tests.unit.test_depth_prepass import _quad

ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0'}


def _texture():
    pixels = np.random.RandomState(1).randint(0, 255, (8, 8, 3)).astype(np.uint8)
    return ImageDataTexture(image=Image.fromarray(pixels, 'RGB'))


def _holes():
    """A texture whose left half is transparent"""
    pixels = np.full((8, 8, 4), 255, np.uint8)
    pixels[:, :4, 3] = 0
    return ImageDataTexture(image=Image.fromarray(pixels, 'RGBA'))


def _looks():
    return {
        'plain': Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.6, 0.5))),
        'clearcoat': Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.7, 0.2), clearcoat=0.9)),
        'sheen': Appearance(material=PhysicalMaterial(
            baseColor=(0.6, 0.1, 0.2), sheenColor=(0.8, 0.8, 0.8), sheenRoughness=0.4)),
        'maps': Appearance(material=PhysicalMaterial(
            baseColor=(0.2, 0.2, 0.8), clearcoat=0.5, clearcoatTexture=_texture())),
        'layers': Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.1)),
                             texture=MultiTexture(texture=[_texture(), _texture()])),
        'cutout': Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.5, 0.1)),
                             texture=_holes(), alphaMode='MASK', alphaCutoff=0.5),
        'mirror': Appearance(material=PhysicalMaterial(
            baseColor=(0.1, 0.9, 0.9), metallic=1.0, roughness=0.1, reflector=PlanarReflector())),
        'iridescent': Appearance(material=PhysicalMaterial(
            baseColor=(0.8, 0.8, 0.9), metallic=0.8, roughness=0.2, iridescence=1.0)),
        'anisotropic': Appearance(material=PhysicalMaterial(
            baseColor=(0.9, 0.7, 0.3), metallic=1.0, roughness=0.3, anisotropyStrength=0.7)),
        'retroreflective': Appearance(material=PhysicalMaterial(
            baseColor=(0.9, 0.9, 0.2), roughness=0.4, retroreflection=0.8)),
        'translucent': Appearance(material=PhysicalMaterial(
            baseColor=(0.2, 0.8, 0.3), diffuseTransmission=0.6)),
        'absorbing': Appearance(material=PhysicalMaterial(
            baseColor=(0.9, 0.9, 0.9), attenuationDistance=0.5, attenuationColor=(0.8, 0.2, 0.1))),
        'phong': Appearance(material=basenodes.Material(diffuseColor=(0.2, 0.5, 0.8), shininess=0.4)),
    }


def _scene(names, per_row=6, shared=False):
    """A shape for each of ``names`` in rows; where ``shared``, of one mesh, so that they batch"""
    looks = _looks()
    children = []
    mesh = _quad(half=0.5)
    for index in range(len(names)):
        place = (-3.3 + 1.2 * (index % per_row), -1.4 + 1.3 * (index // per_row), -0.2 * (index % 2))
        if shared:
            children.append(basenodes.Transform(translation=place, children=[
                basenodes.Shape(geometry=mesh, appearance=looks[names[index]])]))
        else:
            children.append(basenodes.Shape(
                geometry=_quad(x=place[0], y=place[1], z=place[2], half=0.5),
                appearance=looks[names[index]]))
    return children


MIXED = ['plain', 'clearcoat', 'sheen', 'maps', 'layers', 'mirror'] * 3
LOBES = ['plain', 'iridescent', 'anisotropic', 'retroreflective', 'translucent', 'absorbing', 'phong', 'clearcoat'] * 2


class Compiled:
    """The variants a scene's frames compiled, kept past the release of the context that made them"""

    def __init__(self, variants, base):
        self.variants = variants
        self.base = base


def _frame(scene_context, names, features, environment=None, frames=3, **definition):
    """The image of a scene drawn with ``features``, and the lit program that drew it"""
    settings = dict(ENVIRONMENT, OPENGLCONTEXT_INSTANCING='0', **(environment or {}))
    with scene_context(_scene(names), size=(160, 120), shaderFeatures=features,
                       environment=settings, **definition) as context:
        for _ in range(frames):
            context.OnDraw(force=1)
        image = drawn_image(context)
        program = renderpass.FLAT.shader_program
        return image, Compiled(dict(program._variants), program.base_variant)  # noqa: SLF001 what the pass compiled for this scene


def _same(first, second):
    return np.array_equal(first, second), int(np.abs(first.astype(int) - second.astype(int)).max())


class TestTheDefinitionAsksForAutomatic:
    @staticmethod
    def pass_for(definition):
        window = type('Window', (), {'contextDefinition': definition})()
        found = PBRPass.__new__(PBRPass)
        found.context = window
        found._shader_program_instance = None
        return found

    def test_auto_makes_an_automatic_program_with_every_part(self):
        program = self.pass_for(ContextDefinition(shaderFeatures='auto')).getShaderProgram()
        assert program.automatic
        assert program.features is None

    @pytest.mark.parametrize('text', ['all', 'none', 'sheen'])
    def test_anything_else_is_the_one_program(self, text):
        assert not self.pass_for(ContextDefinition(shaderFeatures=text)).getShaderProgram().automatic


class TestTheVariantKey:
    @staticmethod
    def program(features):
        found = PBRShaderProgram()
        found._base = pbrpass.LitVariant(features, 1, {}, True, True, True, True)  # noqa: SLF001 a program given its base without a context
        return found

    def test_the_parts_a_draw_needs_and_the_parts_every_program_keeps(self):
        program = self.program(frozenset(shaderfeatures.SHADER_FEATURES))
        assert program.variant_key(frozenset()) == pbrpass.ALWAYS_COMPILED
        assert program.variant_key(frozenset({'sheen'})) == {'sheen', 'zone-probes'}

    def test_a_part_the_driver_lacks_is_left_out(self):
        program = self.program(frozenset({'clearcoat', 'zone-probes'}))
        assert program.variant_key(frozenset({'clearcoat', 'sheen', 'planar-reflection'})) == {
            'clearcoat', 'zone-probes'}

    def test_the_layers_come_with_the_maps_their_slots_are_read_through(self):
        program = self.program(frozenset(shaderfeatures.SHADER_FEATURES))
        assert program.variant_key(frozenset({'texture-layers'})) == {
            'texture-layers', 'extension-textures', 'zone-probes'}


class TestTheAlphaTestIsAPartOfTheVariant:
    def test_an_opaque_scene_is_drawn_by_a_program_with_no_discard(self, scene_context):
        _image, program = _frame(scene_context, ['plain', 'clearcoat', 'sheen'], 'auto')
        assert program.variants
        assert all('alpha-test' not in key for key in program.variants)

    def test_a_cutout_is_drawn_by_a_program_with_the_alpha_test(self, scene_context):
        _image, program = _frame(scene_context, ['plain', 'cutout'], 'auto')
        assert any('alpha-test' in key for key in program.variants)
        assert any('alpha-test' not in key for key in program.variants)

    def test_a_cutout_has_its_holes_as_the_full_program_draws_it(self, scene_context):
        names = ['plain', 'cutout', 'cutout', 'plain', 'cutout', 'clearcoat']
        full, _ = _frame(scene_context, names, 'all')
        automatic, _program = _frame(scene_context, names, 'auto')
        identical, worst = _same(full, automatic)
        assert identical, 'the frames differ by up to %d' % worst

    def test_a_fixed_program_keeps_the_alpha_test(self, scene_context):
        _image, program = _frame(scene_context, ['plain'], 'none')
        assert 'alpha-test' in program.base.features


class TestAMixedSceneIsTheSceneDrawnWithEveryPart:
    def test_each_material_is_drawn_as_the_full_program_draws_it(self, scene_context):
        full, _ = _frame(scene_context, MIXED, 'all')
        automatic, program = _frame(scene_context, MIXED, 'auto')
        identical, worst = _same(full, automatic)
        assert identical, 'the frames differ by up to %d' % worst
        assert len(program.variants) >= 4

    def test_instanced_groups_are_drawn_as_the_full_program_draws_them(self, scene_context):
        names = ['plain', 'clearcoat'] * 4 + ['sheen'] * 5 + ['maps', 'layers', 'mirror'] * 2
        settings = {'OPENGLCONTEXT_INSTANCING': '1'}
        outcome = {}
        for features in ('all', 'auto'):
            with scene_context(_scene(names, per_row=7, shared=True), size=(160, 120),
                               shaderFeatures=features,
                               environment=dict(ENVIRONMENT, **settings)) as context:
                for _ in range(3):
                    context.OnDraw(force=1)
                outcome[features] = (drawn_image(context), renderpass.FLAT.stats.instanceGroups)
        assert outcome['auto'][1] >= 1, 'the scene made no instanced group'
        identical, worst = _same(outcome['all'][0], outcome['auto'][0])
        assert identical, 'the frames differ by up to %d' % worst


class TestTheLobesAndTheEquationsAreParts:
    def test_each_material_is_drawn_as_the_full_program_draws_it(self, scene_context):
        full, _ = _frame(scene_context, LOBES, 'all')
        automatic, program = _frame(scene_context, LOBES, 'auto')
        identical, worst = _same(full, automatic)
        assert identical, 'the frames differ by up to %d' % worst
        assert not np.array_equal(full, _frame(scene_context, ['plain'] * len(LOBES), 'all')[0])

    def test_a_plain_scene_is_drawn_by_a_program_with_none_of_them(self, scene_context):
        _image, program = _frame(scene_context, ['plain'] * 4, 'auto')
        held = set().union(*program.variants)
        assert not held & {'extension-lobes', 'phong', 'water'}
        assert {'extension-lobes', 'phong', 'water'} <= program.base.features

    def test_the_materials_that_use_them_are_drawn_by_programs_that_hold_them(self, scene_context):
        _image, program = _frame(scene_context, LOBES, 'auto')
        held = set().union(*program.variants)
        assert {'extension-lobes', 'phong'} <= held and 'water' not in held


def _zoned_scene(zoned):
    """The scene of two spheres on a floor, the left one inside a zone with an environment where ``zoned``: one that scales the scene's, or, for ``'probe'``, an image-based light of its own"""
    from OpenGLContext.scenegraph.basenodes import Zone, ZoneEnvironment
    from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight
    setting = ZoneEnvironment(intensity=0.2) if zoned != 'probe' else ZoneEnvironment(light=ImageBasedLight(
        specular=[[np.full((8, 8, 3), (0.3, 1.2, 0.3), 'f4')] * 6],
        irradianceCoefficients=[(0.9, 3.6, 0.9)] + [(0.0, 0.0, 0.0)] * 8))
    spheres = [basenodes.Transform(translation=(-1.2 + 2.4 * index, 0.0, 0.0), children=[basenodes.Shape(
        geometry=basenodes.Sphere(radius=0.8),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.4, 0.2), metallic=0.6, roughness=0.3)))])
        for index in range(2)]
    zone = [basenodes.Transform(translation=(-1.2, 0.0, 0.0), children=[
        Zone(size=(2.4, 4.0, 4.0), settings=[setting])])] if zoned else []
    return [*zone, *spheres]


def _zoned_frame(scene_context, zoned, features):
    settings = dict(ENVIRONMENT, OPENGLCONTEXT_INSTANCING='0')
    with scene_context(_zoned_scene(zoned), size=(160, 120), shaderFeatures=features, environment=settings) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        image = drawn_image(context)
        program = renderpass.FLAT.shader_program
        return image, Compiled(dict(program._variants), program.base_variant)  # noqa: SLF001 what the pass compiled for this scene


class TestTheLoopsOverAZonesAreAPartOfTheFrame:
    def test_a_frame_with_an_environment_zone_draws_as_the_full_program_draws_it(self, scene_context):
        full, _ = _zoned_frame(scene_context, True, 'all')
        automatic, program = _zoned_frame(scene_context, True, 'auto')
        identical, worst = _same(full, automatic)
        assert identical, 'the frames differ by up to %d' % worst
        assert 'zone-loops' in set().union(*program.variants)

    def test_a_frame_with_none_is_drawn_by_a_program_without_the_loops(self, scene_context):
        full, _ = _zoned_frame(scene_context, False, 'all')
        automatic, program = _zoned_frame(scene_context, False, 'auto')
        identical, worst = _same(full, automatic)
        assert identical, 'the frames differ by up to %d' % worst
        assert 'zone-loops' not in set().union(*program.variants)
        assert 'zone-loops' in program.base.features

    def test_the_zone_changes_the_picture(self, scene_context):
        assert not np.array_equal(_zoned_frame(scene_context, True, 'all')[0], _zoned_frame(scene_context, False, 'all')[0])

    def test_a_zone_that_scales_the_scenes_environment_draws_with_no_read_of_a_probe_of_its_own(self, scene_context):
        _image, program = _zoned_frame(scene_context, True, 'auto')
        assert 'zone-own-probes' not in set().union(*program.variants)
        assert 'zone-own-probes' in program.base.features

    def test_a_zone_with_a_probe_of_its_own_draws_as_the_full_program_draws_it(self, scene_context):
        full, _ = _zoned_frame(scene_context, 'probe', 'all')
        automatic, program = _zoned_frame(scene_context, 'probe', 'auto')
        identical, worst = _same(full, automatic)
        assert identical, 'the frames differ by up to %d' % worst
        assert 'zone-own-probes' in set().union(*program.variants)
        assert not np.array_equal(full, _zoned_frame(scene_context, True, 'all')[0])


class TestAPlainSceneIsDrawnWithTheLeanProgram:
    @pytest.mark.parametrize('records', [True, False], ids=['from_records', 'through_render'])
    def test_only_the_variant_with_no_optional_part_is_compiled_and_bound(
            self, scene_context, monkeypatch, records):
        """A draw through ``Shape.Render`` binds its variant in ``configure_appearance``, a draw from a record in ``draw_planned``"""
        bound = []
        planned = []

        def watch(name):
            real = getattr(PBRShaderProgram, name)

            def watching(self, *args, **kwargs):
                bound.append(self.variant)
                if name == 'draw_planned':
                    planned.append(1)
                return real(self, *args, **kwargs)
            monkeypatch.setattr(PBRShaderProgram, name, watching)
        watch('configure_appearance')
        watch('draw_planned')
        _image, program = _frame(scene_context, ['plain'] * 6, 'auto', drawing={'shapeRecords': records})
        assert set(program.variants) == {pbrpass.ALWAYS_COMPILED & program.base.features}
        lean = program.variants[next(iter(program.variants))]
        assert bound and all(variant is lean for variant in bound)
        assert bool(planned) is records

    def test_a_still_frame_compiles_nothing(self, scene_context, check_still_frame):
        # A mirror's reflection atlas is drawn and mipmapped every frame whatever the program is
        names = [name for name in MIXED if name != 'mirror']
        with scene_context(_scene(names), size=(160, 120), shaderFeatures='auto',
                           environment=dict(ENVIRONMENT, OPENGLCONTEXT_INSTANCING='0')) as context:
            check_still_frame(lambda: context.OnDraw(force=1))


class TestAVariantThatWillNotCompileIsDrawnWithTheFullProgram:
    def test_the_frame_is_the_full_programs_and_the_failure_is_logged_once(
            self, scene_context, monkeypatch, caplog):
        real = pbrpass._compile_shadow_frag  # noqa: SLF001 the function the program compiles through
        first = []

        def refusing(*args, **kwargs):
            # The first program with defines is the one with every part
            defines = tuple(kwargs.get('extra_defines') or ())
            if defines and not first:
                first.append(defines)
            if defines and defines != first[0]:
                raise RuntimeError('no compiler here')
            return real(*args, **kwargs)
        full, _ = _frame(scene_context, MIXED, 'all')
        monkeypatch.setattr(pbrpass, '_compile_shadow_frag', refusing)
        with caplog.at_level(logging.ERROR, logger='OpenGLContext.passes.pbrpass'):
            broken, program = _frame(scene_context, MIXED, 'auto', frames=4)
        assert _same(full, broken)[0]
        failures = [record for record in caplog.records if 'Failed to compile the PBR program' in record.message]
        assert len(failures) == len(program.variants)
        assert all(found is None for found in program.variants.values())


class _SlowThread:
    """An upload thread whose compiles finish when the test says"""

    def __init__(self):
        from concurrent.futures import Future
        self.futures = []
        self.jobs = []
        self._future = Future

    def submit(self, job):
        future = self._future()
        self.futures.append(future)
        self.jobs.append(job)
        return future

    def finish(self):
        for future, job in zip(self.futures, self.jobs, strict=True):
            if not future.done():
                future.set_result(job())


class TestVariantsCompiledOnTheUploadThread:
    def test_the_full_program_draws_until_the_variant_is_made_and_the_variant_after(
            self, scene_context, monkeypatch):
        thread = _SlowThread()
        monkeypatch.setattr(PBRPass, '_compile_thread', lambda self: thread)
        names = ['plain', 'clearcoat'] * 3
        settings = dict(ENVIRONMENT, OPENGLCONTEXT_INSTANCING='0')
        with scene_context(_scene(names), size=(160, 120), shaderFeatures='auto',
                           environment=settings) as context:
            context.OnDraw(force=1)
            shader = renderpass.FLAT.shader_program
            context.OnDraw(force=1)
            waiting = drawn_image(context)
            assert shader._variants == {}  # noqa: SLF001 nothing is made until the thread finishes
            assert len(thread.futures) == 2
            thread.finish()
            context.OnDraw(force=1)
            made = drawn_image(context)
            assert len(shader._variants) == 2  # noqa: SLF001 both variants are in use now
        full, _ = _frame(scene_context, names, 'all')
        assert _same(full, waiting)[0]
        assert _same(full, made)[0]

    def test_a_compile_that_fails_there_is_drawn_with_the_full_program(
            self, scene_context, caplog, monkeypatch):
        thread = _SlowThread()
        monkeypatch.setattr(PBRPass, '_compile_thread', lambda self: thread)
        with scene_context(_scene(['plain'] * 3), size=(160, 120), shaderFeatures='auto',
                           environment=dict(ENVIRONMENT, OPENGLCONTEXT_INSTANCING='0')) as context:
            context.OnDraw(force=1)
            shader = renderpass.FLAT.shader_program
            context.OnDraw(force=1)
            thread.futures[0].set_exception(RuntimeError('no compiler there'))
            with caplog.at_level(logging.ERROR, logger='OpenGLContext.passes.pbrpass'):
                context.OnDraw(force=1)
                context.OnDraw(force=1)
            assert list(shader._variants.values()) == [None]  # noqa: SLF001 recorded as failed
        assert sum('no compiler there' in record.message for record in caplog.records) == 1


def _lit_scene(effects):
    """The mixed scene with the frame state a program holds besides its materials, for each of ``effects``

    A box stands over a floor in every scene, and casts a shadow where ``shadows`` is among the effects.
    """
    from vrml.x3d import nodes as x3d
    lamp = basenodes.PointLight(location=(0, 2, 2), intensity=1.0, color=(1, 0.5, 0.2))
    shapes = _scene(MIXED)
    if 'clip' in effects:
        shapes = [basenodes.Group(children=[x3d.ClipPlane(plane=(1, 0, 0, 0))] + shapes)]
    grey = Appearance(material=PhysicalMaterial(baseColor=(0.6, 0.6, 0.6)))
    children = shapes + [
        lamp, basenodes.DirectionalLight(direction=(0.3, -1, -0.5), intensity=1.2, shadows='shadows' in effects),
        basenodes.Transform(translation=(0, -2.2, 0), children=[basenodes.Shape(
            geometry=basenodes.Box(size=(9, 0.2, 6)), appearance=grey)]),
        basenodes.Transform(translation=(1.5, -1.5, 0), children=[basenodes.Shape(
            geometry=basenodes.Box(size=(0.7, 0.7, 0.7)), appearance=grey)])]
    if 'zone' in effects:
        children.append(basenodes.Transform(translation=(-2.0, -0.8, 0), children=[
            basenodes.Zone(size=(3.2, 2.0, 4), settings=[
                basenodes.ZoneEnvironment(intensity=0.1), basenodes.ZoneLights(lights=[lamp])])]))
    if 'fog' in effects:
        children.append(basenodes.Fog(color=(0.5, 0.6, 0.8), visibilityRange=14.0))
    return children


def _lit_frame(scene_context, effects, features):
    settings = dict(ENVIRONMENT, OPENGLCONTEXT_INSTANCING='0', OPENGLCONTEXT_IBL='full')
    with scene_context(_lit_scene(effects), size=(120, 90), shaderFeatures=features,
                       environment=settings) as context:
        for _ in range(4):
            context.OnDraw(force=1)
        return drawn_image(context)


class TestTheFramesStateReachesEveryProgram:
    @pytest.mark.parametrize('effect', ['zone', 'clip', 'fog', 'shadows'])
    def test_the_frame_is_the_full_programs_with_the_effect_on(self, scene_context, effect):
        without = _lit_frame(scene_context, set(), 'all')
        full = _lit_frame(scene_context, {effect}, 'all')
        assert not _same(without, full)[0], 'the %s changes nothing in the frame, so it checks nothing' % effect
        automatic = _lit_frame(scene_context, {effect}, 'auto')
        identical, worst = _same(full, automatic)
        assert identical, 'the frames differ by up to %d' % worst


def _blended_looks():
    """Blended materials as the opaque set has them: a program of parts for each kind"""
    def look(**material):
        return Appearance(material=PhysicalMaterial(transparency=0.4, **material))
    return {
        'plain': look(baseColor=(0.7, 0.6, 0.5)),
        'clearcoat': look(baseColor=(0.2, 0.7, 0.2), clearcoat=0.9),
        'sheen': look(baseColor=(0.6, 0.1, 0.2), sheenColor=(0.8, 0.8, 0.8), sheenRoughness=0.4),
        'maps': look(baseColor=(0.2, 0.2, 0.8), clearcoat=0.5, clearcoatTexture=_texture()),
        'iridescent': look(baseColor=(0.8, 0.8, 0.9), metallic=0.8, roughness=0.2, iridescence=1.0),
    }


def _blended_scene(names):
    looks = _blended_looks()
    shapes = []
    for index, name in enumerate(names):
        place = (-2.0 + 0.9 * (index % 5), -1.0 + 0.6 * (index // 5), -0.15 * index)
        shapes.append(basenodes.Shape(geometry=_quad(x=place[0], y=place[1], z=place[2], half=0.7), appearance=looks[name]))
    return shapes


class TestBlendedShapesAreDrawnByTheProgramOfTheirParts:
    NAMES = ['plain', 'clearcoat', 'sheen', 'maps', 'iridescent'] * 2

    def _drawn(self, scene_context, features, records):
        settings = dict(ENVIRONMENT, OPENGLCONTEXT_INSTANCING='0', OPENGLCONTEXT_OIT='0')
        with scene_context(_blended_scene(self.NAMES), size=(160, 120), shaderFeatures=features, drawing={'shapeRecords': records},
                           environment=settings) as context:
            for _ in range(4):
                context.OnDraw(force=1)
            program = renderpass.FLAT.shader_program
            return drawn_image(context), Compiled(dict(program._variants), program.base_variant)  # noqa: SLF001 what the pass compiled for this scene

    @pytest.mark.parametrize('records', [True, False], ids=['from_records', 'through_render'])
    def test_each_blended_material_is_drawn_as_the_full_program_draws_it(self, scene_context, records):
        full, _ = self._drawn(scene_context, 'all', records)
        automatic, program = self._drawn(scene_context, 'auto', records)
        identical, worst = _same(full, automatic)
        assert identical, 'the frames differ by up to %d' % worst
        assert len(program.variants) >= 3

    def test_the_picture_is_not_empty(self, scene_context):
        image, _ = self._drawn(scene_context, 'auto', True)
        assert image[..., :3].max() > 40
