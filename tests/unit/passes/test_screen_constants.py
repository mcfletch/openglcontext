"""The GLSL and Slang includes of the screen-space passes' shared numbers hold what screenconstants defines."""
from OpenGLContext.passes import screenconstants


def test_each_include_holds_the_numbers_python_defines():
    glsl, slang = screenconstants.paths()
    assert glsl.read_text(encoding='utf-8') == screenconstants.glsl_text()
    assert slang.read_text(encoding='utf-8') == screenconstants.slang_text()


def test_writing_makes_the_two_includes(tmp_path, monkeypatch):
    made = (tmp_path / 'a.glsl', tmp_path / 'a.slang')
    monkeypatch.setattr(screenconstants, 'paths', lambda: made)
    screenconstants.write()
    assert made[0].read_text(encoding='utf-8') == screenconstants.glsl_text()
    assert made[1].read_text(encoding='utf-8') == screenconstants.slang_text()
    for name in screenconstants.CONSTANTS:
        assert name in made[0].read_text(encoding='utf-8')
