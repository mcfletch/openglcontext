"""A replaced render pass gives its GL objects back (GL, PBR core).

A new scenegraph builds a new pass for the context, and the pass it replaces
holds textures, framebuffers, buffers, queries and programs in a context that
is still alive. Each is named here and asked of the driver after the swap.
"""
import gc

import pytest

glfw = pytest.importorskip("glfw")

from OpenGL import GL

from OpenGLContext.scenegraph import basenodes
from tests.unit.glrender import base_env
from tests.unit.test_planar_mirror_gl import _room
from OpenGLContext.passes import renderpass
from OpenGLContext.render import targets

SIZE = (160, 120)


@pytest.fixture
def env(monkeypatch):
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='1', OPENGLCONTEXT_INSTANCE_MIN='999',
             OPENGLCONTEXT_IBL='full', OPENGLCONTEXT_BLOOM='1', OPENGLCONTEXT_AO='screen',
             OPENGLCONTEXT_REFLECTIONS='screen', OPENGLCONTEXT_GI='screen', OPENGLCONTEXT_TAA='taa')
    return monkeypatch


def _names(pass_):
    """Every GL name ``pass_`` holds that the driver can be asked about."""
    held = []

    def add(kind, name):
        name = getattr(name, 'id', name)    # a resource object holds its GL name as .id
        if name:
            held.append((kind, int(name)))

    def add_screen_pass(screen):
        if screen is not None:
            add('program', screen._program)    # noqa: SLF001 as above

    atlas = pass_.mirrors.atlas
    if atlas is not None:
        add('texture', atlas.texture)
        add('texture', atlas.depth)
        add('texture', atlas.kept)
        for target in (atlas.target, atlas._kept_target):    # noqa: SLF001 the atlas's own GL names are what a release must give back
            add('framebuffer', getattr(target, 'framebuffer', None))
    timer = pass_.mirrors.timer
    if timer is not None:
        for query in timer._queries:
            add('query', query)
    probe = pass_._ibl_probe
    if probe is not None:
        for attribute in ('env', 'irradiance', 'prefilter', 'brdf'):
            add('texture', getattr(probe, attribute, None))
    bloom = pass_._bloom_pass
    if bloom is not None and bloom._targets is not None:
        held_targets = bloom._targets
        add('texture', held_targets.scene_tex)
        add('renderbuffer', held_targets.depth_rb)
        if held_targets.depth_tex is not None:
            add('texture', held_targets.depth_tex)
        if held_targets.gbuffer is not None:
            for texture in held_targets.gbuffer.attachments:
                add('texture', texture)
        for texture in held_targets.ping_tex:
            add('texture', texture)
        for target in (held_targets.scene, *held_targets.ping):
            add('framebuffer', target.framebuffer)
    occlusion = pass_._ambient_occlusion    # noqa: SLF001 the occlusion pass's own GL names are what a release must give back
    if occlusion is not None:
        for attribute in ('_search', '_denoise', '_correct'):
            add_screen_pass(getattr(occlusion, attribute))
        for attribute in ('_occlusion', '_corrected'):
            add('texture', getattr(occlusion, attribute))
    bounce = pass_._bounce    # noqa: SLF001 as above
    if bounce is not None:
        for screen in bounce._passes.values():    # noqa: SLF001 as above
            add_screen_pass(screen)
        for texture in bounce._textures.values():    # noqa: SLF001 as above
            add('texture', texture)
    history = pass_._frame_history    # noqa: SLF001 as above
    if history is not None and history._texture is not None:    # noqa: SLF001 as above
        add('texture', history._texture)    # noqa: SLF001 as above
        add('program', history._program)    # noqa: SLF001 as above
    reflections = pass_._reflections    # noqa: SLF001 as above
    if reflections is not None:
        for screen in reflections._passes.values():    # noqa: SLF001 as above
            add_screen_pass(screen)
        for texture in reflections._textures.values():    # noqa: SLF001 as above
            add('texture', texture)
        for pyramid in reflections._hizs:    # noqa: SLF001 as above
            if pyramid._texture is not None:    # noqa: SLF001 as above
                add('texture', pyramid._texture)    # noqa: SLF001 as above
    temporal = pass_._temporal
    resolver = temporal._resolver if temporal is not None else None    # noqa: SLF001 the resolve's own GL names are what a release must give back
    if resolver is not None:
        add_screen_pass(resolver._pass)    # noqa: SLF001 as above
        for texture, target in resolver._history:    # noqa: SLF001 as above
            add('texture', texture)
            add('framebuffer', getattr(target, 'framebuffer', None))
    if bloom is not None and bloom._chain is not None:
        add('program', bloom._chain.composite)
    add('buffer', pass_._viewTable)
    shader = pass_._shader_program_instance
    if shader is not None:
        for attribute in shader._PROGRAM_ATTRS:
            add('program', getattr(shader, attribute, None))
    array = pass_.shadows.maps.array
    if array is not None:
        add('texture', array.depth_texture)
    motion = pass_._instance_motion    # noqa: SLF001 the instance motion buffer's own GL names are what a release must give back
    if motion is not None:
        add('buffer', motion.buffer)
        add('texture', motion.texture)
    return held


_ASK = {
    'texture': GL.glIsTexture,
    'framebuffer': GL.glIsFramebuffer,
    'renderbuffer': GL.glIsRenderbuffer,
    'query': GL.glIsQuery,
    'buffer': GL.glIsBuffer,
    'program': GL.glIsProgram,
}


def _alive(held):
    return [(kind, name) for kind, name in held if _ASK[kind](name)]


def _census(ceiling=4096):
    """How many objects of each kind the context holds.

    A name the driver freed is handed out again, so asking after one name
    says nothing once the next pass has allocated; a count that grows with
    every swap is what a leak looks like.
    """
    return {kind: sum(1 for name in range(1, ceiling) if ask(name))
            for kind, ask in _ASK.items()}


def _swap(context):
    """Draw a new scene; the old one's nodes are collected and their buffers go."""
    context.sg = basenodes.sceneGraph(children=_room())
    context.OnDraw(force=1)
    gc.collect()
    context.OnDraw(force=1)


@pytest.mark.usefixtures('env')
def test_a_scene_swap_releases_the_outgoing_passs_gl_objects(render_scene):
    rendered = render_scene(_room(), frames=3, size=SIZE)
    context = rendered.context
    outgoing = renderpass.current_pass()
    held = _names(outgoing)
    kinds = {kind for kind, _name in held}
    # The scene exercised what the pass allocates: a mirror, the probe, bloom,
    # shadows and the programs, and the mirrors' timer where the context has
    # timer queries.
    expected = {'texture', 'framebuffer', 'program'}
    if targets.timer_queries_available():
        expected.add('query')
    assert expected <= kinds, held
    assert len(_alive(held)) == len(held)

    _swap(context)
    settled = _census()
    _swap(context)
    _swap(context)

    assert renderpass.current_pass() is not outgoing
    assert _names(outgoing) == []
    assert _census() == settled


@pytest.mark.usefixtures('env')
def test_disposing_twice_is_harmless(render_scene):
    render_scene(_room(), frames=2, size=SIZE)
    pass_ = renderpass.current_pass()
    held = _names(pass_)
    pass_.disposeResources()
    pass_.disposeResources()
    assert _names(pass_) == []
    assert _alive(held) == []


@pytest.mark.usefixtures('env')
def test_a_pass_draws_again_after_disposing(render_scene):
    """What disposing drops is made again on the next frame that needs it."""
    rendered = render_scene(_room(), frames=2, size=SIZE)
    pass_ = renderpass.current_pass()
    before = {kind for kind, _name in _names(pass_)}
    pass_.disposeResources()
    rendered.context.OnDraw(force=1)
    rendered.context.OnDraw(force=1)
    assert renderpass.current_pass() is pass_
    again = _names(pass_)
    assert {kind for kind, _name in again} == before
    # A query exists once it has been begun, and the timer begins one a frame.
    made = [(kind, name) for kind, name in again if kind != 'query']
    assert len(_alive(made)) == len(made)


@pytest.mark.usefixtures('env')
def test_the_motion_buffer_of_instanced_groups_is_given_back_with_the_pass(render_scene, monkeypatch):
    from tests.unit.test_motion_frame import crowd, place  # noqa: PLC0415 kept with its use
    monkeypatch.setenv('OPENGLCONTEXT_INSTANCE_MIN', '4')
    children, movers = crowd()
    rendered = render_scene(children, frames=3, size=SIZE)
    for step in range(3):
        place(movers, step)
        rendered.context.OnDraw(force=1)
    pass_ = renderpass.current_pass()
    held = _names(pass_)
    assert pass_._instance_motion is not None    # noqa: SLF001 the pass's own buffer: the moving group wrote to it
    assert len(_alive(held)) == len(held)

    pass_.disposeResources()

    assert pass_._instance_motion is None    # noqa: SLF001 as above
    assert _alive(held) == []
