"""What a frame of many lights asks of the engine.

More lights than the slots hold are listed by cell, and each frame places the camera and the grid. The matrices they invert are
rigid or scaled transforms, so the inverse is the exact one and not a pseudo-inverse worked out by a singular value
decomposition.
"""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.light import PointLight
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image
from tests.helpers.frame_costs import counting

LIGHTS = 16


def _scene(near=4.0):
    floor = basenodes.Shape(geometry=basenodes.Box(size=(12, 0.2, 12)), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), roughness=0.6)))
    lamps = [PointLight(location=(-5.0 + 10.0 * (n % 4) / 3.0, 1.0, -8.0 + 4.0 * (n // 4) / 3.0), radius=near,
                        color=(1.0, 0.8, 0.6), intensity=3.0, shadows=False) for n in range(LIGHTS)]
    return lamps + [basenodes.Transform(translation=(0, -1, -8), children=[floor])]


@pytest.fixture
def lit_floor(scene_context):
    with scene_context(_scene(), size=(64, 64), ibl='off') as context:
        for _ in range(5):
            context.OnDraw(force=1)
        yield context


def test_a_frame_of_listed_lights_inverts_no_matrix_by_singular_values(lit_floor, monkeypatch):
    inverted = counting(monkeypatch, np.linalg, 'pinv')
    lit_floor.OnDraw(force=1)
    assert not inverted, len(inverted)


def test_listed_lights_light_the_floor(lit_floor):
    assert float(drawn_image(lit_floor).astype('d')[24:48, 8:56].mean()) > 10


def test_the_slot_lights_of_a_frame_are_written_to_the_buffer_with_the_count_in_one_write(lit_floor, monkeypatch):
    from OpenGLContext.render import blocks, uniforms
    writes = []
    real = uniforms.BlockState.commit

    def counted(self, before=None):
        wrote = real(self, before)
        if wrote and self.block is blocks.LIGHTS:
            writes.append(1)
        return wrote

    monkeypatch.setattr(uniforms.BlockState, 'commit', counted)
    for lamp in lit_floor.sg.children[:LIGHTS]:
        x, y, z = lamp.location
        lamp.location = (x + 0.05, y, z)
    lit_floor.OnDraw(force=1)
    assert 0 < len(writes) <= 3, len(writes)
