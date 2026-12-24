"""Static meshes drawn from shared pages in runs (``passes/webgpumeshpool.py``), on a device that makes multi-draws."""
import gc

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpumeshpool, webgpuscene  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.render.device import BufferUsage  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.pbrmesh import PBRMesh  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_mirror_scenes as mirrors  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def triangle(x, y, size=0.8, unique=True):
    """A static triangle at ``(x, y)``, as a tile loader leaves a mesh; ``unique`` false as a glTF document's is, which a shape of
    equal triangles shares."""
    positions = np.array([(x, y, 0), (x + size, y, 0), (x, y + size, 0)], np.float32)
    mesh = PBRMesh(positions=positions, normals=np.tile((0.0, 0.0, 1.0), (3, 1)).astype(np.float32),
                   texcoords=positions[:, :2], indices=np.array((0, 1, 2), np.uint32), unique=unique)
    mesh.static = True
    return mesh


def field(material_of=None, unique=True):
    """Nine static triangles, each a mesh of its own, drawn with one material unless ``material_of`` names one each."""
    shared = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.3, 0.2), roughness=0.9, metallic=0.0))
    shapes = [basenodes.Shape(geometry=triangle(-3.0 + 2.0 * (n % 3), -3.0 + 2.0 * (n // 3), unique=unique),
                              appearance=shared if material_of is None else material_of(n))
              for n in range(9)]
    return [scenes.sun(), *shapes]


def drawn(children, monkeypatch, pooled=True, **definition):
    """The picture of ``children``, drawn from pooled runs unless not ``pooled``, and the pass's last plan of colour draws."""
    if not pooled:
        from OpenGLContext.backends.vulkan.device import VulkanDevice
        monkeypatch.setattr(VulkanDevice, 'multi_draw', False, raising=False)
        original = VulkanDevice._create_device

        def without(self, ray_tracing):
            made = original(self, ray_tracing)
            self.multi_draw = False
            return made

        monkeypatch.setattr(VulkanDevice, '_create_device', without)
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        for _ in range(2):
            picture = drawn_image(context)
        passed = webgpu_pass(context)
        planned = passed.prepare(context)
        assert not context.windowsystem.device.messages
        return picture.astype(int), planned.draws, passed


def test_meshes_that_bind_the_same_maps_are_one_multi_draw(monkeypatch):
    picture, draws, passed = drawn(field(), monkeypatch)
    runs = [each for each in draws if each.parts is not None]
    assert len(runs) == 1 and len(runs[0].parts) == 9
    assert len(passed._pool.pages) == 1
    assert picture[:, :, 0].max() > 40


def test_static_meshes_that_a_document_may_share_are_one_multi_draw_where_their_triangles_differ(monkeypatch):
    picture, draws, passed = drawn(field(unique=False), monkeypatch)
    runs = [each for each in draws if each.parts is not None]
    assert len(runs) == 1 and len(runs[0].parts) == 9
    assert len(passed._pool.pages) == 1
    assert picture[:, :, 0].max() > 40


def test_static_meshes_of_equal_triangles_are_one_pooled_mesh(monkeypatch):
    children = field(unique=False)
    children[1:] = [basenodes.Shape(geometry=triangle(-3.0, -3.0, unique=False), appearance=children[1].appearance) for _ in range(4)]
    _picture, _draws, passed = drawn(children, monkeypatch)
    shared = list(passed._contents.values())
    assert len(shared) == 1 and shared[0].pooled is not None


def test_a_run_draws_what_the_meshes_draw_one_at_a_time(monkeypatch):
    def tinted(n):
        return basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.1 * n, 0.5, 0.9 - 0.1 * n), roughness=0.9, metallic=0.0))

    pooled, draws, _passed = drawn(field(tinted), monkeypatch)
    alone, single, _passed = drawn(field(tinted), monkeypatch, pooled=False)
    assert any(each.parts is not None for each in draws) and not any(each.parts is not None for each in single)
    assert np.abs(pooled - alone).max() <= 1


def test_a_mesh_in_wireframe_is_drawn_from_buffers_of_its_own(monkeypatch):
    pooled, _draws, _passed = drawn(field(), monkeypatch, shading='wireframe')
    alone, _single, _passed = drawn(field(), monkeypatch, pooled=False, shading='wireframe')
    assert np.abs(pooled - alone).max() <= 1


def test_a_range_is_given_back_when_its_mesh_goes():
    from OpenGLContext.backends.vulkan.device import VulkanDevice

    device = VulkanDevice.create('software')
    try:
        pool = webgpumeshpool.DeviceMeshPool(device)
        vertices = bytes(3 * 4 * webgpuscene.VERTEX_FLOATS)
        extras = bytes(3 * webgpuscene.EXTRAS_LAYOUT.stride)
        first = pool.add(vertices, extras, np.arange(3))
        second = pool.add(vertices, extras, np.arange(3))
        assert (first.base_vertex, second.base_vertex, second.first_index) == (0, 3, 3)
        del first
        gc.collect()
        assert pool.add(vertices, extras, np.arange(3)).base_vertex == 0
        assert pool.add(bytes(0), bytes(0), np.arange(0)) is None
        assert pool.pages[0].indices.usage & BufferUsage.INDEX
    finally:
        device.close()


def test_a_mesh_larger_than_a_page_keeps_its_own_buffers(monkeypatch):
    monkeypatch.setattr(webgpumeshpool, 'VERTEX_PAGE', 2)
    picture, draws, _passed = drawn(field(), monkeypatch)
    assert not any(each.parts is not None for each in draws)
    assert picture[:, :, 0].max() > 40


def test_a_posed_mesh_is_on_a_page_of_posed_meshes_with_its_joints_and_weights_at_its_vertices():
    from OpenGLContext.backends.vulkan.device import VulkanDevice
    from OpenGLContext.passes import webgpuskin

    device = VulkanDevice.create('software')
    try:
        pool = webgpumeshpool.DeviceMeshPool(device)
        vertices = bytes(3 * 4 * webgpuscene.VERTEX_FLOATS)
        extras = bytes(3 * webgpuscene.EXTRAS_LAYOUT.stride)
        joints = np.arange(3 * 8, dtype=np.float32).tobytes()
        plain = pool.add(vertices, extras, np.arange(3))
        posed = pool.add(vertices, extras, np.arange(3), skin=joints)
        again = pool.add(vertices, extras, np.arange(3), skin=joints)
        assert plain.page is not posed.page and posed.page is again.page
        assert plain.page.skin is None
        assert posed.page.skin.size == webgpumeshpool.VERTEX_PAGE * webgpuskin.SKIN_LAYOUT.stride
        assert (posed.base_vertex, again.base_vertex) == (0, 3)
        assert pool.add(vertices, extras, np.arange(3), skin=bytes(8)) is None     # joints and weights for every vertex or none
    finally:
        device.close()


def test_a_mirror_shows_the_meshes_of_a_run_as_it_shows_them_one_at_a_time(monkeypatch):
    def before_a_mirror():
        return [*mirrors.a_mirror_on_the_wall(), *field()[1:]]

    pooled, draws, _passed = drawn(before_a_mirror(), monkeypatch)
    alone, _single, _passed = drawn(before_a_mirror(), monkeypatch, pooled=False)
    assert any(each.parts is not None for each in draws)
    assert np.abs(pooled - alone).max() <= 1
