"""``python -m OpenGLContext.bin.choosefonts``: its keys browse the fonts and set a family's default."""
import pytest

from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.events import synthetic
from OpenGLContext.testing.glcontext import gl_available

pytestmark = pytest.mark.skipif(not gl_available(), reason='no GL target available')


@pytest.fixture
def browser(monkeypatch):
    from OpenGLContext.bin import choosefonts

    chosen = {}
    monkeypatch.setattr(choosefonts.TestContext, 'getDefaultTTFFont',
                        classmethod(lambda cls, type='sans': chosen.get(type)))
    monkeypatch.setattr(choosefonts.TestContext, 'setDefaultTTFFont',
                        classmethod(lambda cls, name, type='sans': chosen.update({type: name})))
    context = choosefonts.TestContext(ContextDefinition(windowsystem='offscreen', api='gl', size=(320, 240)))
    context.chosen = chosen
    if len(context.styles) < 2:
        context.windowsystem.release()
        pytest.skip('fewer than two fonts of the family %s installed' % (context.family,))
    yield context
    context.windowsystem.release()


def press(context, key):
    synthetic.dispatch(context, {'type': 'keypress', 'key': key})
    context.OnDraw(force=1)


def test_n_and_p_step_through_the_styles_of_the_family(browser):
    first = browser.currentStyle
    press(browser, 'n')
    second = browser.styles[(first + 1) % len(browser.styles)]
    assert list(browser.currentDisplay.family) == [second]
    assert second in browser.displayText.string
    press(browser, 'p')
    assert list(browser.currentDisplay.family) == [browser.styles[first]]


def test_d_makes_the_style_shown_the_default_of_its_family(browser):
    press(browser, 'n')
    press(browser, 'd')
    name = browser.currentDisplay.family[0]
    assert browser.chosen == {browser.family: name}
    assert list(browser.defaultText.string) == ['Current Default', name]


def test_f_goes_round_the_families(browser):
    seen = [browser.family]
    for _ in browser.families:
        press(browser, 'f')
        seen.append(browser.family)
    assert seen[:-1] == [*browser.families]
    assert seen[-1] == seen[0]
