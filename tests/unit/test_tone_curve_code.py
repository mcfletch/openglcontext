"""The lit programs hold the one tone curve of the frame's display, and the frame is the one every curve in the program draws."""
import types
import numpy as np
import pytest

from OpenGLContext.passes import flateffects, pbrpass, tonemapping
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_lazy_shadows import _scene


class TestTheProgramIsCompiledForACurve:
    def test_a_program_asked_for_a_curve_has_it_and_one_asked_for_none_reads_the_block(self):
        program = pbrpass.PBRShaderProgram()
        program.texture_budget = 16
        assert '#define TONE_CURVE -1' in program._lit_parts(None).defines
        assert program.set_tone_curve(2) is True
        assert program.set_tone_curve(2) is False
        assert '#define TONE_CURVE 2' in program._lit_parts(None).defines
        assert program.set_tone_curve(-1) is True

    def test_a_change_moves_the_variants_version_so_the_draws_look_their_program_up_again(self):
        program = pbrpass.PBRShaderProgram()
        before = program.variants_version
        program.set_tone_curve(1)
        assert program.variants_version == before + 1

    @pytest.mark.parametrize('operator', tonemapping.OPERATORS)
    def test_the_pass_gives_its_program_the_code_of_the_operator_of_its_display(self, operator):
        class Host:
            def frameDisplay(self):
                return tonemapping.Display(operator=operator)
        program = pbrpass.PBRShaderProgram()
        flateffects._FlatEffectsMixin.prepareToneCurve(Host(), program)
        assert program.tone_curve == tonemapping.operator_code(operator)

    def test_a_program_without_the_choice_is_left_alone(self):
        program = types.SimpleNamespace()
        flateffects._FlatEffectsMixin.prepareToneCurve(object(), program)
        assert vars(program) == {}


def _frame(monkeypatch, edit=lambda text: text, **settings):
    real = pbrpass.load_fragment_source

    def edited(filename, *args, **kwargs):
        text = real(filename, *args, **kwargs)
        return edit(text) if filename == 'pbr.frag' else text
    monkeypatch.setattr(pbrpass, 'load_fragment_source', edited)
    with scene_context(_scene('sun and spot'), size=(128, 96), shaderFeatures='all', **settings) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        return drawn_image(context).astype(int)


@pytest.mark.parametrize('operator', [name for name in tonemapping.OPERATORS if name != 'none'])
@pytest.mark.parametrize('bloom', [False, True])
def test_a_frame_drawn_by_the_one_curve_is_the_frame_drawn_by_every_curve(monkeypatch, operator, bloom):
    def every_curve(text):
        assert '#define TONE_CURVE %d' % tonemapping.operator_code(operator) in text
        return text.replace('#define TONE_CURVE %d' % tonemapping.operator_code(operator), '#define TONE_CURVE -1')
    one = _frame(monkeypatch, toneMapping=operator, bloom=bloom)
    every = _frame(monkeypatch, every_curve, toneMapping=operator, bloom=bloom)
    assert np.array_equal(one, every), 'the frames differ by up to %d' % np.abs(one - every).max()
    assert one.max() > 40


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
