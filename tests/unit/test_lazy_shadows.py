"""The lit shader reads a light's shadow map for the fragments the light reaches, not for every fragment.

The frame drawn that way is the frame drawn by resolving every slot's shadow before the light loop.
"""
import types
import numpy as np
import pytest

from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import pbrpass, renderpass, shadowmixin
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

LAZY = """        float shade = 1.0;
#if SHADOW_READS_EAGER
        if (slot >= 0) shade = lightShadow[slot];
#else
        if (slot >= 0 && (NdotL > 0.0 || diffuseTransFactorEff > 0.0)) shade = shadowOfLight(slot);
#endif
"""


def _scene(lights=None):
    floor = basenodes.Transform(translation=(0, -1, 0), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(12, 0.1, 12)),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8))))])
    caster = basenodes.Transform(translation=(0, 0.5, 0), children=[basenodes.Shape(
        geometry=basenodes.Sphere(radius=0.8),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.3, 0.2), metallic=0.3, roughness=0.4)))])
    leaf = basenodes.Transform(translation=(2.2, 0.0, 0.5), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(1.0, 1.0, 0.1)),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.7, 0.2), diffuseTransmission=0.6)))])
    sun = basenodes.DirectionalLight(direction=(1, -1, -0.3), intensity=1.5, shadows=True)
    lamp = basenodes.SpotLight(location=(-3, 3, 2), direction=(0.6, -0.8, -0.5), intensity=40.0, shadows=True,
                               beamWidth=0.6, cutOffAngle=0.9)
    bulb = basenodes.PointLight(location=(1.5, 2.5, 2.0), intensity=60.0, shadows=True)
    eye = basenodes.Viewpoint(position=(0, 6, 7), orientation=(1, 0, 0, -0.7))
    chosen = {'sun and spot': [sun, lamp], 'point': [bulb], 'all': [sun, lamp, bulb]}[lights or 'sun and spot']
    return [eye, basenodes.NavigationInfo(headlight=False), *chosen, floor, caster, leaf]


def _frame(monkeypatch, edit, lights=None, **settings):
    real = pbrpass.load_fragment_source

    def edited(filename, *args, **kwargs):
        text = real(filename, *args, **kwargs)
        return edit(text) if filename == 'pbr.frag' else text
    monkeypatch.setattr(pbrpass, 'load_fragment_source', edited)
    with scene_context(_scene(lights), size=(160, 120), shaderFeatures='all', **settings) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        return drawn_image(context).astype(int)


def _unshadowed(text):
    assert text.count(LAZY) == 1
    return text.replace(LAZY, '        float shade = 1.0;\n')


@pytest.mark.parametrize('lights', ['sun and spot', 'point', 'all'])
class TestTheShadowIsReadWhereTheLightReaches:
    def test_the_frame_is_the_one_every_slot_resolved_first_draws(self, monkeypatch, lights):
        lazy = _frame(monkeypatch, lambda text: text, lights, shadowing={'mapReads': 'lazy'})
        eager = _frame(monkeypatch, lambda text: text, lights, shadowing={'mapReads': 'eager'})
        assert np.array_equal(lazy, eager), 'the frames differ by up to %d' % np.abs(lazy - eager).max()

    def test_the_frame_has_shadows_in_it(self, monkeypatch, lights):
        lazy = _frame(monkeypatch, lambda text: text, lights, shadowing={'mapReads': 'lazy'})
        unshadowed = _frame(monkeypatch, _unshadowed, lights, shadowing={'mapReads': 'lazy'})
        assert np.abs(lazy - unshadowed).max() > 20


class TestTheReadOrderChoice:
    @pytest.mark.parametrize(('choice', 'vendor', 'order'), [
        ('lazy', 'NVIDIA Corporation', 'lazy'), ('eager', 'AMD', 'eager'), ('eager', '', 'eager'),
        ('auto', 'NVIDIA Corporation', 'eager'), ('auto', 'nvidia', 'eager'), ('auto', 'AMD', 'lazy'),
        ('auto', 'Mesa', 'lazy'), ('auto', '', 'lazy'), ('auto', 'Intel', 'eager'), ('auto', 'Intel Open Source Technology Center', 'eager'),
        ('auto', 'Intel Corporation', 'eager')])
    def test_auto_is_eager_on_nvidia_and_intel_and_lazy_elsewhere(self, choice, vendor, order):
        assert shadowmixin.shadow_read_order(choice, vendor) == order

    def test_the_order_is_changed_by_asking_for_another_and_only_by_that(self):
        program = pbrpass.PBRShaderProgram()
        assert program.shadow_reads == 'lazy'
        assert program.set_shadow_reads('eager') is True
        assert program.set_shadow_reads('eager') is False
        assert program.set_shadow_reads('lazy') is True
        with pytest.raises(ValueError, match='lazy or eager'):
            program.set_shadow_reads('auto')

    def test_the_lit_defines_say_the_order(self):
        program = pbrpass.PBRShaderProgram()
        program.texture_budget = 16
        assert '#define SHADOW_READS_EAGER 0' in program._lit_parts(None).defines
        program.set_shadow_reads('eager')
        assert '#define SHADOW_READS_EAGER 1' in program._lit_parts(None).defines

    @pytest.mark.parametrize(('choice', 'order'), [('lazy', 'lazy'), ('eager', 'eager')])
    def test_the_pass_gives_its_program_the_order_the_definition_names(self, choice, order):
        class Host:
            contextDefinition = ContextDefinition(shadowing={'mapReads': choice})
            shadow_soft = False
        program = pbrpass.PBRShaderProgram()
        shadowmixin.ShadowMapMixin.prepareShadowReads(Host(), program)
        assert program.shadow_reads == order

    @pytest.mark.parametrize(('choice', 'order'), [('lazy', 'lazy'), ('eager', 'eager')])
    def test_a_drawn_context_compiles_the_order_its_definition_names(self, monkeypatch, choice, order):
        with scene_context(_scene('point'), size=(64, 48), shaderFeatures='all', shadowing={'mapReads': choice}) as context:
            context.OnDraw(force=1)
            assert renderpass.current_pass().getShaderProgram().shadow_reads == order

    def test_a_program_without_the_choice_is_left_alone(self):
        class Host:
            contextDefinition = ContextDefinition(shadowing={'mapReads': 'eager'})
        program = types.SimpleNamespace()
        shadowmixin.ShadowMapMixin.prepareShadowReads(Host(), program)
        assert vars(program) == {}


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
