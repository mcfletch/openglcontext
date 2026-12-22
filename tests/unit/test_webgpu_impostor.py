"""Octahedral impostors on WebGPU: the card a draw carries, and what editing the material does to the next frame."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpustate
from OpenGLContext.render import slang
from OpenGLContext.scenegraph import basenodes, octahedral
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_lod_scenes as scenes

SIZE = (48, 48)


class TestTheCardOfADraw:
    def test_a_material_that_is_not_an_impostor_has_none(self):
        assert webgpustate.card_row(basenodes.PhysicalMaterial(), 256) is None

    def test_the_card_is_the_views_the_layout_and_half_a_texel(self):
        material = basenodes.PhysicalMaterial(octahedralViews=8, octahedralHemi=False)
        assert webgpustate.card_row(material, 256).tolist() == [8.0, 0.0, 0.5 / 256, 0.0]
        assert webgpustate.card_row(basenodes.PhysicalMaterial(octahedralViews=4), 64).tolist() == [4.0, 1.0, 0.5 / 64, 0.0]

    def test_the_card_is_the_last_vector_of_a_state(self):
        row = webgpustate.card_row(basenodes.PhysicalMaterial(octahedralViews=4), 64)
        block = np.frombuffer(webgpustate.pack_state(card=row), dtype=np.float32).reshape(-1, 4)
        assert block[-1].tolist() == row.tolist() and not block[:-1].any()

    def test_the_card_is_a_bit_of_the_features(self):
        assert webgpustate.shader_features(1, False, False, False, carded=True) == webgpustate.READS_STATE | webgpustate.CARDS

    def test_the_fold_of_the_shader_is_the_one_of_the_python(self):
        source = (slang.SLANG_DIR / '_lit_vertex.slang').read_text(encoding='utf-8')
        assert 'float2 octahedral_uv(float3 direction, bool hemi)' in source
        assert octahedral.direction_to_uv((0.3, 0.8, 0.5)) == pytest.approx(octahedral.direction_to_uv((0.6, 1.6, 1.0)))


@pytest.fixture
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def frames(children, edit, count=3):
    with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
        for _ in range(count):
            before = drawn_image(context).astype(int)
        edit()
        for _ in range(count):
            after = drawn_image(context).astype(int)
    return before, after


@pytest.mark.usefixtures('webgpu_is_available')
class TestEditingAnInput:
    def test_the_object_turned_reads_another_tile(self):
        turn = basenodes.Transform(children=[scenes.impostor()])
        before, after = frames([scenes.seen_from_in_front(), turn], lambda: setattr(turn, 'rotation', (0, 1, 0, 1.9)))
        assert np.abs(before - after).max() > 40

    def test_the_views_of_the_material(self):
        card = scenes.impostor()
        before, after = frames([scenes.seen_from_in_front(), card], lambda: setattr(card.appearance.material, 'octahedralViews', 2))
        assert np.abs(before - after).max() > 40

    def test_the_layout_of_the_material(self):
        card = scenes.impostor()
        turn = basenodes.Transform(children=[card])
        scene = [scenes.seen_from_in_front(height=-5.0), turn]
        before, after = frames(scene, lambda: setattr(card.appearance.material, 'octahedralHemi', False))
        assert np.abs(before - after).max() > 40

    def test_an_ordinary_material_is_not_turned_to_the_viewer(self):
        card = scenes.impostor()
        turn = basenodes.Transform(rotation=(0, 1, 0, 1.3), children=[card])
        before, after = frames([scenes.seen_from_in_front(), turn], lambda: setattr(card.appearance.material, 'octahedralViews', 0))
        assert (before.sum(axis=2) > 0).sum() != (after.sum(axis=2) > 0).sum()
