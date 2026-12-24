"""The core profile has one renderer, PBR; ``renderer='vrml97'`` is accepted and reported."""
import logging

import pytest

from OpenGLContext import context as context_module
from OpenGLContext.renderapi import contexts as renderapi_contexts


class Plain(context_module.Context):
    pass


class AsksForVRML97(context_module.Context):
    renderer = 'vrml97'
    supportedAPIs = ('gl', 'gles')


@pytest.fixture(autouse=True)
def report_again():
    renderapi_contexts.forget_reports()
    yield
    renderapi_contexts.forget_reports()


def reported(caplog):
    return [record.getMessage() for record in caplog.records
            if record.levelno == logging.WARNING and 'vrml97' in record.getMessage()]


@pytest.mark.parametrize('build', [
    lambda: AsksForVRML97.resolveDefinition(),
    lambda: Plain.resolveDefinition(renderer='vrml97'),
], ids=['class', 'definition'])
def test_asking_for_the_vrml97_renderer_is_reported_once(caplog, build):
    with caplog.at_level(logging.WARNING):
        build()
        build()
    (message,) = reported(caplog)
    assert 'PBR' in message and "lighting='x3d'" in message


def test_the_environment_asking_for_it_is_reported(caplog, monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_RENDERER', 'vrml97')
    with caplog.at_level(logging.WARNING):
        Plain.resolveDefinition()
    assert reported(caplog)


def test_pbr_is_not_reported(caplog, monkeypatch):
    monkeypatch.delenv('OPENGLCONTEXT_RENDERER', raising=False)
    with caplog.at_level(logging.WARNING):
        Plain.resolveDefinition()
    assert not reported(caplog)


@pytest.mark.parametrize('asked', [{'renderer': 'vrml97'}, {'renderer': 'pbr'}, {}])
def test_every_core_context_draws_with_the_pbr_pass(gl_context, asked):
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 kept with its use
    from OpenGLContext.passes.pbrpass import PBRPass  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL

    with scene_context([], size=(16, 16), **asked) as context:
        drawn_image(context)
        context.setCurrent()
        try:
            assert type(renderpass.current_pass()) is PBRPass
        finally:
            context.unsetCurrent()
