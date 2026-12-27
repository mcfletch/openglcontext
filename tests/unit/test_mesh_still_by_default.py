"""A mesh no caller has marked is static until something writes its vertices (``PBRMesh.is_static``), and the Vulkan pass draws it so."""
import numpy as np
import pytest
from pydispatch import dispatcher

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import VERTICES_CHANGE_SIGNAL, PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

SIZE = (64, 64)


def quad(x=0.0, **named):
    """A square of half-side 0.6 facing +z, centred at ``(x, 0)``."""
    corners = np.array([(-0.6, -0.6, 0), (0.6, -0.6, 0), (0.6, 0.6, 0), (-0.6, 0.6, 0)], np.float32) + np.array((x, 0, 0), np.float32)
    return PBRMesh(positions=corners, normals=np.tile((0.0, 0.0, 1.0), (4, 1)).astype(np.float32),
                   indices=np.array((0, 1, 2, 0, 2, 3), np.uint32), **named)


class TestWhatIsStatic:
    def test_a_mesh_nobody_has_marked_or_written(self):
        assert quad().static is None
        assert quad().is_static

    @pytest.mark.parametrize('declared', [True, False])
    def test_what_the_application_says_is_taken_over_what_is_seen(self, declared):
        mesh = quad()
        mesh.static = declared
        assert mesh.is_static is declared
        mesh.set_vertices(mesh.positions + 1.0)
        assert mesh.is_static is declared

    def test_a_mesh_whose_vertices_were_written_is_not(self):
        mesh = quad()
        mesh.set_vertices(mesh.positions + 1.0)
        assert not mesh.is_static

    def test_a_mesh_with_morph_targets_is_not_before_its_first_weight(self):
        assert not quad(morph_targets=[{'positions': np.zeros((4, 3), np.float32)}]).is_static

    def test_a_mesh_a_deformer_has_moved_is_not_once_the_deformer_is_gone(self):
        mesh = quad()
        mesh.set_surface_deformer(lambda positions, normals, texcoords: (positions + 1.0, normals, texcoords))
        mesh.set_surface_deformer(None)
        assert not mesh.is_static


class TestTheFirstWrite:
    @pytest.fixture
    def heard(self):
        senders = []

        def receive(sender=None):
            senders.append(sender)

        dispatcher.connect(receive, signal=VERTICES_CHANGE_SIGNAL)
        yield senders
        dispatcher.disconnect(receive, signal=VERTICES_CHANGE_SIGNAL)

    def test_is_signalled_once(self, heard):
        mesh = quad()
        for step in range(3):
            mesh.set_vertices(mesh.positions + step)
        assert heard == [mesh]

    def test_by_a_deformer_is_signalled(self, heard):
        mesh = quad()
        mesh.set_surface_deformer(lambda positions, normals, texcoords: (positions + 1.0, normals, texcoords))
        assert heard == [mesh]

    @pytest.mark.parametrize('declared', [True, False])
    def test_of_a_mesh_the_application_has_marked_is_not_signalled(self, heard, declared):
        mesh = quad()
        mesh.static = declared
        mesh.set_vertices(mesh.positions + 1.0)
        assert heard == []

    def test_of_a_mesh_with_morph_targets_is_not_signalled(self, heard):
        mesh = quad(morph_targets=[{'positions': np.ones((4, 3), np.float32)}])
        mesh.set_morph_weights([0.5])
        assert heard == []

    def test_leaves_the_arrays_a_renderer_holds_as_they_were(self):
        mesh = quad(tangents=np.tile((1.0, 0.0, 0.0, 1.0), (4, 1)))
        held = mesh.positions, mesh.normals, mesh.tangents
        before = [each.copy() for each in held]
        mesh.set_vertices(mesh.positions + 1.0, normals=-mesh.normals, tangents=-mesh.tangents)
        for kept, was in zip(held, before, strict=True):
            np.testing.assert_array_equal(kept, was)

    def test_is_the_only_one_that_makes_new_arrays(self):
        mesh = quad()
        mesh.set_vertices(mesh.positions + 1.0)
        written = mesh.positions
        mesh.set_vertices(mesh.positions + 1.0)
        assert mesh.positions is written


class TestTheVulkanPass:
    @pytest.fixture(autouse=True)
    def available(self, monkeypatch):
        pytest.importorskip('OpenGL.vk')
        from OpenGLContext.testing.glcontext import vulkan_unavailable

        reason = vulkan_unavailable(prefer='software')
        if reason:
            pytest.skip(reason)
        monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')

    @staticmethod
    def context(meshes):
        from OpenGLContext.testing.scenes import scene_context

        look = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1), roughness=1.0, metallic=0.0))
        shapes = [basenodes.Shape(geometry=mesh, appearance=look) for mesh in meshes]
        return scene_context([basenodes.Viewpoint(position=(0, 0, 5)), *shapes], size=SIZE, api='vulkan', software=True, ibl='off')

    @staticmethod
    def columns(image):
        return np.flatnonzero(image.max(axis=2).max(axis=0) > 80)

    @staticmethod
    def stored(context):
        """How many shapes the pass draws from its static store."""
        from OpenGLContext.passes.renderpass import webgpu_pass

        return len(webgpu_pass(context).prepare(context).stored_by_shape)

    def test_draws_unmarked_meshes_from_the_static_store(self):
        from OpenGLContext.testing.scenes import settled_image

        with self.context([quad(-1.0), quad(1.0)]) as context:
            settled_image(context)
            assert self.stored(context) == 2
            assert not context.windowsystem.device.messages

    def test_draws_a_mesh_that_arrives_in_the_next_frame_whichever_frame_that_is(self):
        """The store takes in new shapes on some frames only; a mesh nobody marked is on screen in the frames before that."""
        from OpenGLContext.passes import devicedraw
        from OpenGLContext.testing.scenes import drawn_image, settled_image

        with self.context([quad(-1.0)]) as context:
            look = context.getSceneGraph().children[-1].appearance
            settled_image(context)
            assert self.stored(context) == 1
            for arrival in range(devicedraw.HOLD_EVERY + 1):
                added = basenodes.Shape(geometry=quad(1.0), appearance=look)
                context.getSceneGraph().children.append(added)
                assert self.columns(drawn_image(context)).max() > 32, arrival
                context.getSceneGraph().children.remove(added)
                assert self.columns(drawn_image(context)).max() < 32, arrival
            assert not context.windowsystem.device.messages

    def test_draws_a_mesh_where_it_was_moved_to_after_it_was_drawn(self):
        from OpenGLContext.testing.scenes import settled_image

        mesh = quad(-1.0)
        with self.context([mesh]) as context:
            before = self.columns(settled_image(context))
            assert self.stored(context) == 1
            for shift in (0.8, 1.2):        # the write that ends its being static, and the one after
                mesh.set_vertices(mesh.positions + (shift, 0, 0))
                after = self.columns(settled_image(context))
            assert self.stored(context) == 0
            assert not context.windowsystem.device.messages
        assert before.max() < 32 < after.min()

    def test_moving_one_of_two_equal_meshes_leaves_the_other(self):
        from OpenGLContext.testing.scenes import settled_image

        moved, still = quad(-1.0), quad(-1.0)
        with self.context([moved, still]) as context:
            alone = self.columns(settled_image(context))
            moved.set_vertices(moved.positions + (2.0, 0, 0))
            both = self.columns(settled_image(context))
            assert self.stored(context) == 1
        assert both.min() == alone.min()
        assert both.max() > 32 > alone.max()

    def test_a_mesh_written_between_its_preparation_and_its_first_draw_is_drawn_as_written(self):
        from OpenGLContext.passes import webgpuprepare
        from OpenGLContext.testing.scenes import settled_image

        mesh = quad(-1.0)
        triangles = webgpuprepare._triangles_of(mesh)
        webgpuprepare.cache.CACHE.holder(mesh, triangles, webgpuprepare._TRIANGLES)
        mesh.set_vertices(mesh.positions + (2.0, 0, 0))
        with self.context([mesh]) as context:
            assert self.columns(settled_image(context)).min() > 32
