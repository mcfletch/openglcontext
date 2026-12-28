"""The process environment, read and written through renderoptions.

Every read of an environment variable in the engine goes through
:mod:`OpenGLContext.renderoptions`, and a program that pins one before it opens
a context writes it there too, so that a write after the engine has settled a
variable's answer is not silently ignored.
"""
import pytest

from OpenGLContext import renderoptions

NAME = 'OPENGLCONTEXT_TEST_ENVIRONMENT_READER'


@pytest.fixture(autouse=True)
def _forget(monkeypatch):
    monkeypatch.delenv(NAME, raising=False)
    renderoptions.reset_env_cache()
    yield
    renderoptions.reset_env_cache()


class TestText:
    def test_an_unset_variable_is_the_default(self):
        assert renderoptions.env_text(NAME) == ''
        assert renderoptions.env_text(NAME, 'fallback') == 'fallback'

    def test_an_empty_one_is_the_default_too(self, monkeypatch):
        monkeypatch.setenv(NAME, '   ')
        assert renderoptions.env_text(NAME, 'fallback') == 'fallback'

    def test_a_value_is_read_stripped(self, monkeypatch):
        monkeypatch.setenv(NAME, '  /tmp/session.jsonl \n')
        assert renderoptions.env_text(NAME) == '/tmp/session.jsonl'

    def test_read_once_it_stays_what_it_was(self, monkeypatch):
        monkeypatch.setenv(NAME, 'first')
        assert renderoptions.env_text_once(NAME) == 'first'
        monkeypatch.setenv(NAME, 'second')
        assert renderoptions.env_text_once(NAME) == 'first'
        assert renderoptions.env_text(NAME) == 'second'


class TestWriting:
    def test_setting_one_reaches_the_process_and_its_children(self, monkeypatch):
        monkeypatch.setenv(NAME, 'unset below')
        renderoptions.set_env(NAME, 'pinned')
        assert renderoptions.environment()[NAME] == 'pinned'

    def test_setting_one_already_read_once_is_read_again(self, monkeypatch):
        monkeypatch.setenv(NAME, 'first')
        assert renderoptions.env_text_once(NAME) == 'first'
        renderoptions.set_env(NAME, 'second')
        assert renderoptions.env_text_once(NAME) == 'second'

    def test_a_default_leaves_a_value_already_there(self, monkeypatch):
        monkeypatch.setenv(NAME, 'the shell said')
        renderoptions.default_env(NAME, 'the program says')
        assert renderoptions.env_text(NAME) == 'the shell said'

    def test_a_default_fills_an_unset_one(self, monkeypatch):
        monkeypatch.setenv(NAME, 'placeholder')
        monkeypatch.delenv(NAME)
        renderoptions.default_env(NAME, 'the program says')
        assert renderoptions.env_text_once(NAME) == 'the program says'


class TestTheWholeEnvironment:
    def test_it_cannot_be_written_through(self):
        with pytest.raises(TypeError):
            renderoptions.environment()[NAME] = 'x'

    def test_the_rendering_settings_are_those_that_are_set(self, monkeypatch):
        for name in renderoptions.ENVIRONMENT:
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv('OPENGLCONTEXT_SHADOWS', '0')
        monkeypatch.setenv('HOME', '/home/somebody')
        assert renderoptions.rendering_settings() == {'OPENGLCONTEXT_SHADOWS': '0'}


def test_scoped_env_sets_and_removes_variables_for_the_body_and_restores_them(monkeypatch):
    from OpenGLContext import renderoptions

    monkeypatch.setenv('OGLC_SCOPED_KEPT', 'before')
    monkeypatch.delenv('OGLC_SCOPED_ABSENT', raising=False)
    monkeypatch.setenv('OGLC_SCOPED_REMOVED', 'present')
    with renderoptions.scoped_env({'OGLC_SCOPED_KEPT': 'during', 'OGLC_SCOPED_ABSENT': 'set', 'OGLC_SCOPED_REMOVED': None}):
        assert renderoptions.environment()['OGLC_SCOPED_KEPT'] == 'during'
        assert renderoptions.environment()['OGLC_SCOPED_ABSENT'] == 'set'
        assert 'OGLC_SCOPED_REMOVED' not in renderoptions.environment()
    assert renderoptions.environment()['OGLC_SCOPED_KEPT'] == 'before'
    assert 'OGLC_SCOPED_ABSENT' not in renderoptions.environment()
    assert renderoptions.environment()['OGLC_SCOPED_REMOVED'] == 'present'


def test_scoped_env_restores_the_variables_when_the_body_raises(monkeypatch):
    import pytest

    from OpenGLContext import renderoptions

    monkeypatch.setenv('OGLC_SCOPED_KEPT', 'before')
    with pytest.raises(RuntimeError), renderoptions.scoped_env({'OGLC_SCOPED_KEPT': 'during'}):
        raise RuntimeError('stop')
    assert renderoptions.environment()['OGLC_SCOPED_KEPT'] == 'before'


ONCE = [
    (renderoptions.env_flag_once, (), True, False),
    (renderoptions.env_number_once, (), 0.25, 0.5),
    (renderoptions.env_choice_once, (('one', 'two'), {}), 'one', 'two'),
    (renderoptions.env_text_once, (), 'one', 'two'),
]


class TestTheDefaultIsTheCallers:
    """What is kept is the variable's value, so each caller's default is applied to it."""

    @pytest.mark.parametrize('read, extra, first, second', ONCE)
    def test_an_unset_variable_answers_each_callers_default(self, read, extra, first, second):
        assert read(NAME, *extra, default=first) == first
        assert read(NAME, *extra, default=second) == second

    @pytest.mark.parametrize('read, extra, first, second', ONCE)
    def test_an_unset_variable_stays_unset_once_read(self, monkeypatch, read, extra, first, second):
        assert read(NAME, *extra, default=first) == first
        monkeypatch.setenv(NAME, '1' if isinstance(first, bool) else str(second))
        assert read(NAME, *extra, default=first) == first
