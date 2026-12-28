"""The layer nodes' renderers on WebGPU: how they are found, what they are given, and what a failing one does to the frame."""
import logging

import numpy as np
import pytest

from OpenGLContext.passes import webgpunodes
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context


class Marked(basenodes.PointSet):
    """A geometry that is a layer node."""


class Specialised(Marked):
    pass


class Drawer(webgpunodes.NodeDrawer):
    def draws(self, frame, path):
        return [webgpunodes.NodeDraw(lambda encoder, target: None)]


def registered(node_class, drawer):
    webgpunodes.register('%s.%s' % (node_class.__module__, node_class.__qualname__), drawer)


@pytest.fixture(autouse=True)
def the_registry_is_put_back():
    before = dict(webgpunodes._DRAWERS)
    yield
    webgpunodes._DRAWERS.clear()
    webgpunodes._DRAWERS.update(before)
    webgpunodes._RESOLVED.clear()


class TestFindingARenderer:
    def test_a_node_with_none_registered_has_none(self):
        assert webgpunodes.drawer_class(Marked()) is None

    def test_a_node_class_names_its_renderer(self):
        registered(Marked, '%s:Drawer' % __name__)
        assert webgpunodes.drawer_class(Marked()) is Drawer

    def test_a_subclass_has_its_parents_renderer(self):
        registered(Marked, '%s:Drawer' % __name__)
        assert webgpunodes.drawer_class(Specialised()) is Drawer

    def test_the_nearest_class_that_has_one_decides(self):
        class Nearer(webgpunodes.NodeDrawer):
            pass

        registered(Marked, '%s:Drawer' % __name__)
        registered(Specialised, '%s:Nearer' % __name__)
        globals()['Nearer'] = Nearer
        assert webgpunodes.drawer_class(Specialised()) is Nearer
        assert webgpunodes.drawer_class(Marked()) is Drawer

    def test_registering_forgets_an_answer_already_given(self):
        assert webgpunodes.drawer_class(Marked()) is None
        registered(Marked, '%s:Drawer' % __name__)
        assert webgpunodes.drawer_class(Marked()) is Drawer

    def test_the_terrain_nodes_have_the_terrain_renderer(self):
        from OpenGLContext.passes import webgputerrain
        from OpenGLContext.scenegraph.terrain.ground import GroundPatch
        from OpenGLContext.scenegraph.terrain.splat import SplatTerrain

        assert webgpunodes.drawer_class(SplatTerrain.__new__(SplatTerrain)) is webgputerrain.TerrainDrawer
        assert webgpunodes.drawer_class(GroundPatch.__new__(GroundPatch)) is webgputerrain.TerrainDrawer


class TestWhatIsShared:
    def test_a_resource_is_made_once_for_its_key(self):
        shared = webgpunodes.SharedResources()
        key, made = Marked(), []
        first = shared.found(key, lambda: made.append(1) or made)
        assert shared.found(key, lambda: made.append(2) or made) is first
        assert made == [1]

    def test_a_resource_goes_with_its_key(self):
        import gc

        shared = webgpunodes.SharedResources()
        key = Marked()
        shared.found(key, lambda: 1)
        del key
        gc.collect()
        assert len(shared._held) == 0


class TestTheDisplayBlock:
    def frame(self, **named):
        fields = dict(device=None, model_view=np.eye(4), projection=np.eye(4), clip=np.eye(4), exposure=1.5, tone=2, linear=True,
                      document=False, fog=(1, 0.25, (0.1, 0.2, 0.3)), size=(8, 8))
        fields.update(named)
        return webgpunodes.NodeFrame(**fields)

    def test_it_is_three_rows_of_four_floats(self):
        block = webgpunodes.display_block(self.frame())
        assert len(block) == webgpunodes.DISPLAY_BYTES
        rows = np.frombuffer(block, np.float32).reshape(3, 4)
        assert rows[0].tolist() == [1.5, 2.0, 1.0, 0.0]
        assert rows[1].tolist() == pytest.approx([0.1, 0.2, 0.3, 0.25])
        assert rows[2][0] == 1.0

    def test_a_document_is_the_last_of_the_first_row(self):
        assert np.frombuffer(webgpunodes.display_block(self.frame(document=True)), np.float32)[3] == 1.0

    def test_a_frame_with_no_fog_has_mode_zero(self):
        assert np.frombuffer(webgpunodes.display_block(self.frame(fog=(0, 0.0, (0, 0, 0)))), np.float32)[8] == 0.0


class TestTheWindingOfAPlacement:
    def frame(self, mirrored=False):
        return TestTheDisplayBlock().frame(mirrored=mirrored)

    def test_a_plain_placement_keeps_the_winding(self):
        assert webgpunodes.front_face_of(np.eye(4), self.frame()) == 'ccw'

    def test_a_mirroring_placement_turns_it(self):
        assert webgpunodes.front_face_of(np.diag([-1.0, 1.0, 1.0, 1.0]), self.frame()) == 'cw'

    def test_a_part_that_turns_its_clip_turns_it(self):
        assert webgpunodes.front_face_of(np.eye(4), self.frame(mirrored=True)) == 'cw'

    def test_both_turn_it_back(self):
        assert webgpunodes.front_face_of(np.diag([-1.0, 1.0, 1.0, 1.0]), self.frame(mirrored=True)) == 'ccw'


@pytest.fixture
def device():
    from OpenGLContext.testing.glcontext import webgpu_unavailable

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

    made = WebGPUDevice.create()
    yield made
    made.close()


class TestTheUniformRing:
    def test_each_block_has_an_aligned_offset_of_its_own(self, device):
        ring = webgpunodes.UniformRing(device, 100)
        ring.begin(1)
        offsets = [ring.add(bytes(100))[1] for _ in range(3)]
        assert offsets == [0, ring.stride, 2 * ring.stride]
        assert ring.stride % device.uniform_alignment == 0 and ring.stride >= 100

    def test_a_new_frame_starts_over(self, device):
        ring = webgpunodes.UniformRing(device, 64)
        ring.begin(1)
        ring.add(bytes(64))
        ring.begin(1)
        assert ring.add(bytes(64))[1] == ring.stride
        ring.begin(2)
        assert ring.add(bytes(64))[1] == 0

    def test_a_full_ring_makes_a_larger_buffer_and_leaves_the_draws_planned(self, device):
        ring = webgpunodes.UniformRing(device, 64, blocks=2)
        ring.begin(1)
        first, _ = ring.add(bytes(64))
        ring.add(bytes(64))
        later, offset = ring.add(bytes(64))
        assert later is not first and offset == 0
        assert later.size >= 4 * ring.stride

    def test_a_block_that_does_not_fit_is_refused(self, device):
        ring = webgpunodes.UniformRing(device, 64)
        with pytest.raises(ValueError, match='does not fit'):
            ring.add(bytes(65))


class TestAFailingRenderer:
    @pytest.fixture(autouse=True)
    def webgpu_is_available(self):
        reason = api_unavailable('webgpu')
        if reason:
            pytest.skip(reason)

    def scene(self):
        return [basenodes.Shape(geometry=Marked()), basenodes.Shape(geometry=basenodes.Box(size=(1, 1, 1)))]

    @pytest.mark.tolerates_failures
    def test_a_renderer_that_raises_is_logged_once_and_the_frame_is_drawn(self, caplog):
        class Raising(webgpunodes.NodeDrawer):
            def draws(self, frame, path):
                raise RuntimeError('the layer cannot be drawn')

        registered(Marked, '%s:Raising' % __name__)
        globals()['Raising'] = Raising
        with caplog.at_level(logging.ERROR, logger='OpenGLContext'):
            with scene_context(self.scene(), size=(32, 32), api='webgpu') as context:
                images = [drawn_image(context) for _ in range(3)]
        assert images[-1].any()
        assert len([record for record in caplog.records if 'could not be drawn' in record.getMessage()]) == 1

    @pytest.mark.tolerates_failures
    def test_a_renderer_that_cannot_be_made_is_logged_once(self, caplog):
        class Refusing(webgpunodes.NodeDrawer):
            def __init__(self, device, node, shared):
                raise RuntimeError('no device resources')

        registered(Marked, '%s:Refusing' % __name__)
        globals()['Refusing'] = Refusing
        with caplog.at_level(logging.ERROR, logger='OpenGLContext'):
            with scene_context(self.scene(), size=(32, 32), api='webgpu') as context:
                for _ in range(3):
                    drawn_image(context)
        assert len([record for record in caplog.records if 'could not be drawn' in record.getMessage()]) == 1

    def test_a_renderer_that_draws_is_asked_each_frame(self):
        asked = []

        class Counting(webgpunodes.NodeDrawer):
            def draws(self, frame, path):
                asked.append(frame.serial)
                return []

        registered(Marked, '%s:Counting' % __name__)
        globals()['Counting'] = Counting
        with scene_context(self.scene(), size=(32, 32), api='webgpu') as context:
            for _ in range(3):
                drawn_image(context)
        assert len(asked) >= 3 and asked == sorted(asked)
