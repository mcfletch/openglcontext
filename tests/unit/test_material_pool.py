"""The material blocks of a context live in the pages of a pool, and a draw names its record by an index.

Each page is one uniform buffer of ``capacity`` records. A shape binds its material's page, and
tells the program which record to read, instead of binding a buffer of its own; a run of shapes
with different materials binds one page. These tests hold the pool to the bytes it uploads, to a
live edit, to a material's deletion, to the picture it draws and to the GL calls a frame makes.
"""
import gc

import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext import contextresources
from OpenGLContext.passes import materialpool, pbrpass
from OpenGLContext.passes.pbrpass import PBRShaderProgram, pack_material_block
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.testing.stillframe import check_still_frame, counting_gl

# desktop GL is what this module reads and counts
pytestmark = pytest.mark.usefixtures('desktop_gl')


@pytest.fixture(autouse=True)
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _recorded(slot):
    """The record the page's buffer holds for ``slot``, read back from the GL"""
    slot.page.upload()
    stride = slot.page.stride
    return np.frombuffer(slot.page.buffer.read(slot.index * stride, stride), dtype=np.float32)


def _paint(colour):
    return PhysicalMaterial(baseColor=colour)


# -- the pool's own arithmetic -------------------------------------------------------------

class TestSlots:
    def test_a_material_has_one_slot_and_keeps_it(self, gl_context):
        program = PBRShaderProgram()
        material = _paint((1, 0, 0))
        assert program.material_slot(material) is program.material_slot(material)

    def test_materials_have_slots_of_their_own(self, gl_context):
        program = PBRShaderProgram()
        materials = [_paint((index / 10.0, 0, 0)) for index in range(10)]
        slots = [program.material_slot(material) for material in materials]
        assert len({(id(slot.page), slot.index) for slot in slots}) == 10

    def test_programs_share_a_materials_slot(self, gl_context):
        material = _paint((0, 1, 0))
        assert PBRShaderProgram().material_slot(material) is PBRShaderProgram().material_slot(material)

    def test_a_page_is_filled_before_another_is_made(self, gl_context):
        program = PBRShaderProgram()
        pool = materialpool.pool_for_context()
        capacity = pool.capacity
        kept = [_paint((index / 200.0, 0, 0)) for index in range(capacity + 5)]
        slots = [program.material_slot(material) for material in kept]
        assert len(pool.pages) == 2
        assert [slot.page for slot in slots[:capacity]] == [pool.pages[0]] * capacity
        assert {slot.page for slot in slots[capacity:]} == {pool.pages[1]}

    def test_a_page_holds_the_block_each_material_packs(self, gl_context):
        program = PBRShaderProgram()
        kept = [_paint((index / 99.0, 0.5, 1 - index / 99.0)) for index in range(100)]
        slots = [program.material_slot(material) for material in kept]
        for material, slot in zip(kept, slots, strict=True):
            assert np.array_equal(_recorded(slot), pack_material_block(material))

    def test_growing_by_a_page_leaves_the_records_of_the_first_as_they_were(self, gl_context):
        program = PBRShaderProgram()
        capacity = materialpool.pool_for_context().capacity
        first = [_paint((index / 200.0, 1, 0)) for index in range(capacity)]
        slots = [program.material_slot(material) for material in first]
        more = [_paint((0, index / 200.0, 1)) for index in range(capacity)]
        for material in more:
            program.material_slot(material)
        for material, slot in zip(first, slots, strict=True):
            assert np.array_equal(_recorded(slot), pack_material_block(material))

    def test_a_material_with_none_has_a_slot_of_the_default_block(self, gl_context):
        program = PBRShaderProgram()
        slot = program.material_slot(None)
        assert np.array_equal(_recorded(slot), pack_material_block(None))


# -- a live edit --------------------------------------------------------------------------

class TestEdits:
    def test_an_edit_rewrites_the_record_in_the_slot_it_has(self, gl_context):
        program = PBRShaderProgram()
        material = _paint((1, 0, 0))
        slot = program.material_slot(material)
        material.baseColor = (0, 0, 1)
        assert program.material_slot(material) is slot
        assert list(_recorded(slot)[:3]) == [0.0, 0.0, 1.0]

    def test_an_edit_uploads_that_record_alone(self, gl_context):
        program = PBRShaderProgram()
        kept = [_paint((index / 50.0, 0, 0)) for index in range(40)]
        slots = [program.material_slot(material) for material in kept]
        slots[0].page.upload()
        kept[17].baseColor = (0, 1, 0)
        program.material_slot(kept[17])
        with counting_gl(('glBufferData', 'glBufferSubData')) as work:
            slots[17].page.upload()
        assert work.calls['glBufferSubData'] == 1
        assert not work.calls['glBufferData']
        assert slots[17].page.last_upload == (17, 18)

    def test_a_page_nothing_changed_in_uploads_nothing(self, gl_context):
        program = PBRShaderProgram()
        material = _paint((1, 0, 0))
        slot = program.material_slot(material)
        slot.page.upload()
        with counting_gl() as work:
            slot.page.upload()
            program.material_slot(material)
            slot.page.upload()
        assert work.uploads == 0

    def test_several_edits_to_a_page_are_one_upload(self, gl_context):
        program = PBRShaderProgram()
        kept = [_paint((index / 50.0, 0, 0)) for index in range(30)]
        slots = [program.material_slot(material) for material in kept]
        slots[0].page.upload()
        for material in kept[3:12]:
            material.baseColor = (0, 0, 1)
            program.material_slot(material)
        with counting_gl(('glBufferSubData',)) as work:
            slots[0].page.upload()
        assert work.calls['glBufferSubData'] == 1
        assert slots[0].page.last_upload == (3, 12)

    def test_invalidating_one_material_repacks_that_record(self, gl_context):
        program = PBRShaderProgram()
        material = _paint((1, 0, 0))
        slot = program.material_slot(material)
        material.__dict__['baseColor'] = (0, 1, 0)   # an edit that moves no factorVersion
        program.invalidate_material_ubo(material)
        assert program.material_slot(material) is slot
        assert list(_recorded(slot)[:3]) == [0.0, 1.0, 0.0]

    def test_invalidating_every_material_repacks_every_record(self, gl_context):
        program = PBRShaderProgram()
        kept = [_paint((1, 0, 0)), _paint((0, 1, 0))]
        slots = [program.material_slot(material) for material in kept]
        for material in kept:
            material.__dict__['baseColor'] = (0, 0, 1)
        program.invalidate_material_ubo()
        for material, slot in zip(kept, slots, strict=True):
            assert program.material_slot(material) is slot
            assert list(_recorded(slot)[:3]) == [0.0, 0.0, 1.0]

    def test_the_record_follows_every_field_of_the_material(self, gl_context):
        program = PBRShaderProgram()
        material = _paint((0.5, 0.5, 0.5))

        def record():
            return tuple(_recorded(program.material_slot(material)))

        check_memo_inputs(record, {
            'baseColor': lambda: setattr(material, 'baseColor', (0.1, 0.2, 0.3)),
            'metallic': lambda: setattr(material, 'metallic', 0.9),
            'roughness': lambda: setattr(material, 'roughness', 0.2),
            'emissiveColor': lambda: setattr(material, 'emissiveColor', (0.4, 0.0, 0.0)),
            'clearcoat': lambda: setattr(material, 'clearcoat', 0.8),
            'ior': lambda: setattr(material, 'ior', 1.9),
        }, fresh=lambda: tuple(pack_material_block(material)))


# -- deletion -------------------------------------------------------------------------------

class TestDeletion:
    def _collected(self):
        gc.collect()
        _ = PBRShaderProgram().material_slot(_paint((0, 0, 0)))      # a use of the pool collects the orphans

    def test_a_deleted_materials_slot_is_given_to_the_next(self, gl_context):
        program = PBRShaderProgram()
        pool = materialpool.pool_for_context()
        gone = _paint((1, 0, 0))
        slot = program.material_slot(gone)
        where = (slot.page, slot.index)
        del gone, slot
        gc.collect()
        replacement = program.material_slot(_paint((0, 1, 0)))
        assert (replacement.page, replacement.index) == where
        assert len(pool.pages) == 1

    def test_materials_made_and_dropped_never_grow_the_pool(self, gl_context):
        program = PBRShaderProgram()
        pool = materialpool.pool_for_context()
        keep = [_paint((0.3, 0, 0)) for _ in range(20)]
        for slot in map(program.material_slot, keep):
            assert slot
        for round_ in range(40):
            batch = [_paint((round_ / 40.0, 0, index / 50.0)) for index in range(60)]
            for material in batch:
                program.material_slot(material)
            del batch
            gc.collect()
        assert len(pool.pages) <= 2
        assert pool.used <= 20 + 60

    def test_a_released_slot_is_released_once(self, gl_context):
        pool = materialpool.pool_for_context()
        slot = pool.acquire()
        used = pool.used
        slot.release()
        slot.release()
        assert pool.used == used - 1

    def test_a_deleted_material_leaves_the_others_records(self, gl_context):
        program = PBRShaderProgram()
        kept = [_paint((index / 20.0, 0, 1)) for index in range(10)]
        slots = [program.material_slot(material) for material in kept]
        gone = _paint((1, 1, 1))
        program.material_slot(gone)
        del gone
        self._collected()
        for material, slot in zip(kept, slots, strict=True):
            assert np.array_equal(_recorded(slot), pack_material_block(material))


class TestTheContext:
    def test_a_lost_context_deletes_the_pages(self, gl_context):
        program = PBRShaderProgram()
        material = _paint((1, 0, 0))
        names = [program.material_slot(material).page.buffer.id]
        contextresources.context_lost()
        assert not any(GL.glIsBuffer(name) for name in names)
        again = program.material_slot(material)
        assert GL.glIsBuffer(again.page.buffer.id)
        assert np.array_equal(_recorded(again), pack_material_block(material))


# -- what a frame does ----------------------------------------------------------------------

def _look(colour, **fields):
    return basenodes.Appearance(material=basenodes.Material(diffuseColor=colour, **fields))


def _placed(x, y, shape):
    return basenodes.Transform(translation=(x, y, -14), children=[shape])


def _field(count, text=0, columns=10, step=1.1):
    """``count`` balls in rows of ``columns``, each with a material of its own, and ``text`` labels, each with one"""
    kids = [basenodes.DirectionalLight(direction=(-0.4, -1, -0.5))]
    for index in range(count):
        kids.append(_placed((index % columns - columns / 2.0) * step, 3 - (index // columns) * step, basenodes.Shape(
            geometry=basenodes.Sphere(radius=step * 0.36),
            appearance=_look((index % 7 / 7.0, index % 5 / 5.0, index % 3 / 3.0)))))
    for index in range(text):
        kids.append(_placed(index * 1.6 - 4, 4.5, basenodes.Shape(
            geometry=basenodes.Text(string=['label %d' % index], fontStyle=basenodes.FontStyle(size=0.5)),
            appearance=_look((1.0, 1.0 - index / 10.0, 0.5)))))
    return kids


def _pooled(context, pooled):
    context.contextDefinition.drawing.materialPool = pooled
    for _ in range(2):
        context.OnDraw(force=1)
    return drawn_image(context)


def test_the_picture_is_the_one_each_material_binding_its_own_block_draws():
    with scene_context(_field(100, 5), size=(160, 120), instancing=False) as context:
        unpooled = _pooled(context, False)
        pooled = _pooled(context, True)
    assert unpooled.std() > 5
    assert np.array_equal(unpooled, pooled)


def test_switching_the_pool_back_and_forth_draws_the_same_picture():
    with scene_context(_field(30, 3), size=(96, 96), instancing=False) as context:
        pictures = [_pooled(context, setting) for setting in (True, False, True, False, True)]
    assert all(np.array_equal(pictures[0], picture) for picture in pictures[1:])


def test_a_material_edited_between_frames_is_drawn_as_it_is_unpooled():
    scene = _field(12)
    material = scene[3].children[0].appearance.material

    def frame(pooled):
        def ask():
            return _pooled(context, pooled)
        return ask

    with scene_context(scene, size=(96, 96), instancing=False) as context:
        check_memo_inputs(frame(True), {
            'diffuseColor': lambda: setattr(material, 'diffuseColor', (0.1, 0.9, 0.9)),
            'emissiveColor': lambda: setattr(material, 'emissiveColor', (0.5, 0.0, 0.0)),
            'transparency': lambda: setattr(material, 'transparency', 0.4),
        }, fresh=frame(False), same=np.array_equal)


def test_a_material_deleted_and_made_again_draws_in_its_own_colour():
    scene = _field(12)
    with scene_context(scene, size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        shape = scene[3].children[0]
        shape.appearance = _look((0.1, 0.1, 0.9))
        gc.collect()
        pooled = _pooled(context, True)
        unpooled = _pooled(context, False)
    assert np.array_equal(pooled, unpooled)


def _binds(context, count_of=('glBindBufferBase', 'glUniform1i')):
    for _ in range(3):
        context.OnDraw(force=1)
    with counting_gl(count_of) as work:
        context.OnDraw(force=1)
    return work.calls


def test_shapes_with_materials_of_their_own_bind_a_page_each_not_a_block_each():
    count = 90
    with scene_context(_field(count), size=(96, 96), instancing=False) as context:
        context.contextDefinition.drawing.materialPool = False
        unpooled = _binds(context)
        context.contextDefinition.drawing.materialPool = True
        pooled = _binds(context)
    assert unpooled['glBindBufferBase'] - pooled['glBindBufferBase'] >= count - 4


def test_500_materials_of_their_own_bind_a_page_for_each_73():
    count = 500
    with scene_context(_field(count, columns=25, step=0.4), size=(96, 96), instancing=False) as context:
        context.contextDefinition.drawing.materialPool = False
        unpooled = _binds(context)
        context.contextDefinition.drawing.materialPool = True
        pooled = _binds(context)
        pages = len(materialpool.pool_for_context().pages)
    assert pages == 7
    assert unpooled['glBindBufferBase'] - pooled['glBindBufferBase'] >= count - pages - 4


def test_a_still_frame_of_pooled_materials_uploads_nothing():
    with scene_context(_field(60, 4), size=(96, 96), instancing=False) as context:
        context.contextDefinition.drawing.materialPool = True
        check_still_frame(lambda: context.OnDraw(force=1), uploads=0, allocations=0, compiles=0)


def test_binds_do_not_grow_with_the_shapes_beyond_the_pages():
    def prepare(n):
        manager = scene_context(_field(n, columns=20, step=0.5), size=(96, 96), instancing=False)
        context = manager.__enter__()
        prepare.managers.append(manager)
        context.contextDefinition.drawing.materialPool = True
        for _ in range(3):
            context.OnDraw(force=1)

        def work():
            with counting_gl(('glBindBufferBase',)) as counted:
                context.OnDraw(force=1)
            return counted.calls['glBindBufferBase'] * 100 // len(materialpool.pool_for_context().pages)
        return work

    prepare.managers = []
    try:
        check_scaling(prepare, n=100, most=1.5, measure='count')
    finally:
        for manager in reversed(prepare.managers):
            manager.__exit__(None, None, None)


def test_a_text_with_a_material_of_its_own_is_drawn_from_the_pool_as_it_is_without():
    with scene_context(_field(0, 8), size=(160, 120), instancing=False) as context:
        unpooled = _pooled(context, False)
        pooled = _pooled(context, True)
    assert unpooled.std() > 2
    assert np.array_equal(unpooled, pooled)


def test_the_pool_is_switched_by_the_environment(monkeypatch):
    from OpenGLContext import renderoptions
    monkeypatch.setenv('OPENGLCONTEXT_MATERIAL_POOL', '0')
    assert renderoptions.env_flag('OPENGLCONTEXT_MATERIAL_POOL', True) is False
    assert pbrpass.MATERIAL_UBO_BINDING == 1


def test_an_edit_that_stales_a_material_stales_its_record_and_block_in_every_context(monkeypatch):
    """The context an edit is made in is not the only one that holds the material's record and block"""
    current = {'context': 'first'}
    monkeypatch.setattr(contextresources, 'context_key', lambda: current['context'])
    material = PhysicalMaterial()
    for context in ('first', 'second'):
        current['context'] = context
        materialpool.MATERIAL_SLOTS.entries(material)['slot'] = (context, (0, 0))
        pbrpass._MATERIAL_BLOCKS.entries(material)['block'] = (context, (0, 0))
    current['context'] = 'first'
    PBRShaderProgram.invalidate_material_ubo(None, material)
    for context in ('first', 'second'):
        current['context'] = context
        assert materialpool.MATERIAL_SLOTS.entries(material)['slot'] == (context, None)
        assert pbrpass._MATERIAL_BLOCKS.entries(material)['block'] == (context, None)
