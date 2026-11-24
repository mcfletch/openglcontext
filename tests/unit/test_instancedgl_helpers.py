"""Portability/teardown helpers shared by the instanced veg/terrain nodes.

Covers the graceful-degradation guard (a GL/shader init failure marks the node
failed instead of crashing the frame loop), the application's switch that
leaves a layer undrawn, and the in-memory texture-upload path (an embedded
image uploads without writing a file beside a read-only asset). None needs a
real GL context where they touch GL objects.
"""
import numpy as np
from PIL import Image

import OpenGLContext.scenegraph.instancedgl as ig
from OpenGLContext.render import resources


class _Node(ig.GLLayer):
    """A layer whose GL objects are made, or fail to be, by a counted stand-in."""
    def __init__(self, fail=False):
        self.fail = fail
        self.inits = 0

    def _init_gl(self):
        self.inits += 1
        if self.fail:
            raise RuntimeError("shader compile failed")
        self._gl = object()


def test_ensure_gl_ready_on_success():
    n = _Node(fail=False)
    assert n.ensure_gl() is True
    assert n.inits == 1
    assert n.ensure_gl() is True            # already built -> no re-init
    assert n.inits == 1


def test_ensure_gl_marks_the_node_failed_on_failure():
    n = _Node(fail=True)
    assert n.ensure_gl() is False           # failure -> caller draws nothing
    assert n.failed is True
    assert n.ensure_gl() is False           # stays failed, does not retry
    assert n.inits == 1                     # _init_gl not called again


def test_a_layer_switched_off_makes_nothing_and_draws_nothing():
    n = _Node(fail=False)
    n.drawn = False
    assert n.ensure_gl() is False
    assert n.inits == 0 and not n.failed


def test_a_layer_switched_back_on_draws_again():
    n = _Node(fail=False)
    n.drawn = False
    n.ensure_gl()
    n.drawn = True
    assert n.ensure_gl() is True
    assert n.inits == 1


def test_texture_rgba_accepts_in_memory_image(gl_context, monkeypatch):
    """A PIL image uploads directly -- no filesystem path, no file written."""
    # Image.open must not be touched when an image is passed in.
    monkeypatch.setattr(ig.Image, 'open',
                        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("opened a file")))

    img = Image.new("RGB", (4, 2), (10, 20, 30))
    texture = ig.texture_rgba(img, clamp=False, mipmap=False)
    assert (texture.width, texture.height) == (4, 2)
    assert (texture.read(floats=False)[0, 0] == (10, 20, 30, 255)).all()   # the RGBA bytes reached the texture


def test_texture_rgba_is_mipmapped_unless_asked_not_to(gl_context):
    img = Image.new("RGB", (8, 8), (200, 100, 50))
    assert ig.texture_rgba(img).read(level=3, floats=False)[0, 0].tolist() == [200, 100, 50, 255]


def test_setup_instance_attribs_advances_per_instance(gl_context):
    """The shared divisor block: vec4 xform @0, float scale @16, float shade @20."""
    from OpenGL import GL
    from OpenGLContext.render.device import BufferUsage

    vao = resources.create_vertex_array()
    buffer = resources.create_buffer(BufferUsage.VERTEX, size=240)
    ig.setup_instance_attribs(vao, buffer, 3, 4, 5)
    def state(location, name):
        return int(np.ravel(GL.glGetVertexAttribiv(location, name))[0])

    for location, size in ((3, 4), (4, 1), (5, 1)):
        assert state(location, GL.GL_VERTEX_ATTRIB_ARRAY_SIZE) == size
        assert state(location, GL.GL_VERTEX_ATTRIB_ARRAY_STRIDE) == 24         # the row is 6 floats
        assert state(location, GL.GL_VERTEX_ATTRIB_ARRAY_DIVISOR) == 1         # once per instance
        assert state(location, GL.GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING) == buffer.id
    vao.unbind()


class _RecordingBuffer:
    """A buffer that records the calls the instance buffer makes of it."""

    id = 5

    def __init__(self, events):
        self.events = events

    def replace(self, data=None, size=None, hint=None):
        self.events.append(('replace', size if data is None else data.nbytes, data is None))

    def write(self, data, offset=0):
        self.events.append(('write', data.nbytes))


def test_instance_buffer_grows_only_when_capacity_exceeded(monkeypatch):
    """Grow enlarges the store; a same-or-smaller restream keeps capacity but orphans
    it (new storage with no data) before the write, so a frame's write never waits on
    the previous frame's still-drawing store."""
    events = []
    monkeypatch.setattr(ig.resources, 'create_buffer', lambda *_a, **_k: _RecordingBuffer(events))

    buf = ig.InstanceBuffer()
    assert buf.id == 5 and buf.capacity == 0
    buf.upload(np.zeros((3, 5), 'f4'))       # first fill -> allocate with data
    grew = buf.capacity
    buf.upload(np.zeros((2, 5), 'f4'))       # shrink -> orphan (no data) + write, same capacity
    assert buf.count == 2 and buf.capacity == grew
    buf.upload(np.zeros((10, 5), 'f4'))      # exceed capacity -> reallocate with data
    assert buf.count == 10 and buf.capacity > grew
    buf.upload(np.zeros((0, 5), 'f4'))       # empty -> no GL call, nothing to draw
    assert buf.count == 0

    assert [e[0] for e in events] == ['replace', 'replace', 'write', 'replace']
    assert events[0][2] is False              # first fill uploads data
    assert events[1] == ('replace', grew, True)  # rewrite orphans full capacity, no data
    assert events[3][2] is False              # grow uploads data


def test_instance_buffer_delete_frees_its_store(monkeypatch):
    monkeypatch.setattr(ig.resources, 'create_buffer', lambda *_a, **_k: type('B', (), {'id': 42})())
    freed = {}
    monkeypatch.setattr(ig, 'delete_gl', lambda **k: freed.update(k))
    buf = ig.InstanceBuffer()
    buf.delete()
    assert freed == {'buffers': [42]}


def test_delete_gl_swallows_bad_handles(monkeypatch):
    """A double-free or absent GL context must not crash teardown -- every
    per-object delete is guarded, so one failing delete does not stop the
    ones after it."""
    attempted = []

    def boom(name):
        def delete(*args):
            attempted.append((name, args))
            raise RuntimeError("no current GL context")
        return delete
    for name in ('delete_vertex_arrays', 'delete_buffers', 'delete_textures'):
        monkeypatch.setattr(ig.resources, name, boom(name))
    monkeypatch.setattr(ig.render_programs, 'delete_program', boom('delete_program'))
    assert ig.delete_gl(vaos=[1, 5], buffers=[2], textures=[3],
                        programs=[4]) is None
    assert attempted == [
        ('delete_vertex_arrays', ([1],)),
        ('delete_vertex_arrays', ([5],)),
        ('delete_buffers', ([2],)),
        ('delete_textures', ([3],)),
        ('delete_program', (4,)),
    ]


def test_delete_gl_deletes_resource_objects(gl_context):
    from OpenGLContext.render.device import BufferUsage

    buffer = resources.create_buffer(BufferUsage.VERTEX, size=8)
    texture = resources.new_texture()
    ig.delete_gl(buffers=[buffer], textures=[texture])
    assert buffer.id == 0 and texture.id == 0


class _Elsewhere:
    """Which GL context is current, as ``contextresources.context_key`` answers it."""

    def __init__(self, monkeypatch):
        from OpenGLContext import contextresources
        self.key = 'first'
        monkeypatch.setattr(contextresources, 'context_key', lambda: self.key)


def test_a_layer_drawn_in_the_context_it_was_made_in_is_not_made_again(monkeypatch):
    _Elsewhere(monkeypatch)
    n = _Node()
    n.ensure_gl()
    n.ensure_gl()
    assert n.inits == 1


def test_a_layer_drawn_in_another_context_makes_its_objects_again(monkeypatch):
    where = _Elsewhere(monkeypatch)
    n = _Node()
    n.ensure_gl()
    where.key = 'second'
    assert n.ensure_gl() is True
    assert n.inits == 2
    n.ensure_gl()
    assert n.inits == 2


def test_a_layer_made_in_one_context_is_not_deleted_from_another(monkeypatch):
    """Names mean nothing outside the context that issued them, and in another context
    the same numbers may be somebody else's objects."""
    where = _Elsewhere(monkeypatch)
    n = _Node()
    disposed = []
    n.dispose = lambda: disposed.append(1)
    n.ensure_gl()
    where.key = 'second'
    n.ensure_gl()
    assert disposed == []
