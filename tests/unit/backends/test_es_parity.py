"""The same scene drawn on desktop GL and on OpenGL ES comes out the same.

Each scene is rendered by the engine in a desktop 3.3 core context and in an ES
context on the same device, and the two pictures are compared.  A difference is
either a defect in the ES path or a documented limit, listed in :data:`LIMITS`
with the reason.
"""

import logging

import numpy as np
import pytest

from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.es_parity import DEFINITIONS, SCENES

pytestmark = pytest.mark.needs_api('gles')

SIZE = (96, 96)

#: Scenes whose pictures may differ, as (mean absolute difference, fraction of
#: pixels more than 8 apart), with the reason.  Everything else must match exactly.
LIMITS: dict = {}


class _Errors(logging.Handler):
    """The engine's ERROR records during a render: a layer switched off, a node that failed."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.messages = []

    def emit(self, record):
        self.messages.append('%s: %s' % (record.name, record.getMessage()[:400]))


def render(api, children, **definition):
    """The last of four frames as ints, and the errors the engine logged drawing them."""
    errors = _Errors()
    root = logging.getLogger('OpenGLContext')
    root.addHandler(errors)
    try:
        with scene_context(children, size=SIZE, api=api, **definition) as context:
            image = None
            for _ in range(4):
                image = drawn_image(context)
    finally:
        root.removeHandler(errors)
    return image.astype(int), errors.messages


@pytest.mark.parametrize('name', sorted(SCENES))
def test_the_picture_matches_desktop_gl(name):
    definition = DEFINITIONS.get(name, {})
    desktop, desktop_errors = render('gl', SCENES[name](), **definition)
    es, es_errors = render('gles', SCENES[name](), **definition)
    assert not desktop_errors, 'the desktop render logged errors: %s' % (desktop_errors,)
    assert not es_errors, 'the ES render logged errors: %s' % (es_errors,)
    assert desktop.any(), 'the desktop picture is empty: the scene draws nothing'
    assert es.any(), 'the ES picture is empty: the scene draws nothing on ES'
    difference = np.abs(desktop - es)
    mean = float(difference.mean())
    far = float((difference.max(axis=2) > 8).mean())
    allowed_mean, allowed_far = LIMITS.get(name, (0.0, 0.0))
    assert mean <= allowed_mean and far <= allowed_far, (
        '%s: mean difference %.4f, %.3f%% of pixels more than 8 apart'
        % (name, mean, 100.0 * far))
