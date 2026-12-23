"""The code of soft shadows (the blocker search and the wide filter) is in the lit programs only while soft shadows are asked for."""
import numpy as np
import pytest

from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import pbrpass, shadowmixin
from OpenGLContext.testing.scenes import drawn_image, scene_context

from tests.unit.test_lazy_shadows import _scene

# desktop GL is what this module reads and counts
pytestmark = pytest.mark.usefixtures('desktop_gl')


class TestTheProgramHoldsTheCodeOnRequest:
    def test_a_program_asked_for_soft_shadows_has_the_code_and_one_asked_to_stop_does_not(self):
        program = pbrpass.PBRShaderProgram()
        program.texture_budget = 16
        assert '#define SHADOW_SOFT_CODE 0' in program._lit_parts(None).defines
        assert program.set_soft_shadows(True) is True
        assert program.set_soft_shadows(True) is False
        assert '#define SHADOW_SOFT_CODE 1' in program._lit_parts(None).defines
        assert program.set_soft_shadows(False) is True

    def test_a_change_moves_the_variants_version_so_the_draws_look_their_program_up_again(self):
        program = pbrpass.PBRShaderProgram()
        before = program.variants_version
        program.set_soft_shadows(True)
        assert program.variants_version == before + 1

    @pytest.mark.parametrize('soft', [False, True])
    def test_the_pass_gives_its_program_what_the_definition_names(self, soft):
        class Host:
            contextDefinition = ContextDefinition(shadowsSoft=soft)
            shadow_soft = soft
        program = pbrpass.PBRShaderProgram()
        shadowmixin.ShadowMapMixin.prepareShadowReads(Host(), program)
        assert program.soft_shadows is soft


def _frame(monkeypatch, edit=lambda text: text, **settings):
    real = pbrpass.load_fragment_source

    def edited(filename, *args, **kwargs):
        text = real(filename, *args, **kwargs)
        return edit(text) if filename == 'pbr.frag' else text
    monkeypatch.setattr(pbrpass, 'load_fragment_source', edited)
    with scene_context(_scene('all'), size=(160, 120), shaderFeatures='all', **settings) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        return drawn_image(context).astype(int)


class TestTheFrameIsTheSameWithoutTheCode:
    def test_a_hard_shadow_is_the_same_with_the_soft_code_compiled_in(self, monkeypatch):
        def with_code(text):
            assert text.count('#define SHADOW_SOFT_CODE 0') == 1
            return text.replace('#define SHADOW_SOFT_CODE 0', '#define SHADOW_SOFT_CODE 1')
        without = _frame(monkeypatch)
        within = _frame(monkeypatch, with_code)
        assert np.array_equal(without, within), 'the frames differ by up to %d' % np.abs(without - within).max()

    def test_a_soft_shadow_is_not_the_hard_one(self, monkeypatch):
        hard = _frame(monkeypatch)
        soft = _frame(monkeypatch, shadowsSoft=True)
        assert np.abs(hard - soft).max() > 10


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
