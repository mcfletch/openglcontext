"""``OPENGLCONTEXT_RAY_ALPHA``: how rays meet alpha-masked meshes."""
import pytest

from OpenGLContext import renderoptions


@pytest.mark.parametrize('spelling, mode', [
    ('', renderoptions.DEFAULT_RAY_ALPHA), ('1', renderoptions.DEFAULT_RAY_ALPHA), ('yes', renderoptions.DEFAULT_RAY_ALPHA),
    ('0', 'off'), ('false', 'off'), ('OFF', 'off'), ('exact', 'exact'), ('thinned', 'thinned'), (' Thinned ', 'thinned'), ('coarse', 'coarse'),
])
def test_the_spellings_of_the_ray_alpha_mode(monkeypatch, spelling, mode):
    monkeypatch.setenv('OPENGLCONTEXT_RAY_ALPHA', spelling)
    assert renderoptions.ray_alpha_mode() == mode


def test_a_mode_that_is_not_one_is_reported_and_the_default_is_used(monkeypatch, caplog):
    monkeypatch.setenv('OPENGLCONTEXT_RAY_ALPHA', 'sampled')
    assert renderoptions.ray_alpha_mode() == renderoptions.DEFAULT_RAY_ALPHA
    assert 'OPENGLCONTEXT_RAY_ALPHA' in caplog.text
