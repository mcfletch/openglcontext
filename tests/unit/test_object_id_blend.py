"""Transmissive / BLEND fragments write the packed object id into
MRT attachment 1. With alpha blending enabled for the colour attachment, the same
blend would average the id against whatever opaque id sits behind the glass, so a
pick there returns garbage. The transparent passes must disable blending on the
object-id attachment (indexed blend enable) whenever MRT picking is active.
"""
import logging

import pytest

from OpenGLContext.render import backend as render_backend
from OpenGLContext.passes import _flat
from OpenGLContext.render import immediate
from OpenGLContext.scenegraph import basenodes
from tests.unit import webgpu_scenes as scenes
from tests.unit.test_webgpu_pick import picked

CENTRE = (48, 48)


class TestDisableObjectIdBlendHelper:
    def test_targets_attachment_one(self, monkeypatch):
        calls = []
        monkeypatch.setattr(immediate, 'disable_attachment_blend', calls.append)
        _flat.disable_object_id_blend()
        assert calls == [_flat.OBJECT_ID_ATTACHMENT]
        assert _flat.OBJECT_ID_ATTACHMENT == 1

    def test_swallows_driver_error(self, monkeypatch, caplog):
        """A driver without indexed enables keeps its blend state; the
        failure is logged rather than raised into the pass."""
        def boom(_attachment):
            raise render_backend.current_gl().api_error(description="no indexed blend")
        monkeypatch.setattr(immediate, 'disable_attachment_blend', boom)
        caplog.set_level(logging.DEBUG, logger=_flat.log.name)
        assert _flat.disable_object_id_blend() is None
        [record] = caplog.records
        assert record.getMessage().startswith('indexed blend disable unavailable: ')


@pytest.mark.parametrize('surface', [{'transparency': 0.5}, {'transmission': 0.9}], ids=['blended', 'transmissive'])
def test_a_pick_on_a_see_through_surface_names_it(surface):
    """Six shapes: the pane is the last, and the average of its id and that of the box behind it is another shape's."""
    def slab(z, **material):
        shape = basenodes.Shape(geometry=basenodes.Box(size=(2, 2, 0.1)), appearance=basenodes.Appearance(
            material=basenodes.PhysicalMaterial(baseColor=(0.5, 0.5, 0.5), **material)))
        return basenodes.Transform(translation=(0, 0, z), children=[shape])

    behind = [slab(-1.0 - step) for step in range(5)]
    index, _depth, _event = picked('gl', [scenes.sun(), *behind, slab(1.0, **surface)], [CENTRE])[CENTRE]
    assert index == len(behind)


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
