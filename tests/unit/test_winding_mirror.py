"""Mirror-aware front-face winding.

A negative-determinant (mirrored) modelview flips triangle winding; the shared
`winding.front_face` follows it so solid VRML97 geometry doesn't cull the wrong
side under mirrored transforms (only pbrmesh handled this before).
"""
import types

import numpy as np
import pytest

from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import CullMode, FrontFace
from OpenGLContext.scenegraph import winding
from OpenGLContext.passes.instancing import set_cull_state
from OpenGL.GL import GL_CCW, GL_CW

IDENT = np.identity(4, 'f')
MIRROR_X = np.diag([-1.0, 1.0, 1.0, 1.0]).astype('f')       # one axis flipped
MIRROR_XYZ = np.diag([-1.0, -1.0, -1.0, 1.0]).astype('f')   # three -> det<0


class TestFrontFace:
    def test_no_matrix_uses_base(self):
        assert winding.front_face(True) is FrontFace.CCW
        assert winding.front_face(False) is FrontFace.CW

    def test_identity_keeps_base(self):
        assert winding.front_face(True, IDENT) is FrontFace.CCW
        assert winding.front_face(False, IDENT) is FrontFace.CW

    def test_single_axis_mirror_flips(self):
        assert winding.front_face(True, MIRROR_X) is FrontFace.CW
        assert winding.front_face(False, MIRROR_X) is FrontFace.CCW

    def test_triple_mirror_flips(self):
        # det = -1 -> flipped
        assert winding.front_face(True, MIRROR_XYZ) is FrontFace.CW

    def test_positive_scale_does_not_flip(self):
        s = np.diag([2.0, 3.0, 0.5, 1.0]).astype('f')   # det>0
        assert winding.front_face(True, s) is FrontFace.CCW

    def test_malformed_matrix_falls_back_to_base(self):
        # A matrix the determinant helper can't index must not crash the draw;
        # it degrades to the geometry's own winding.
        class Bad:
            def __getitem__(self, i):
                raise ValueError("no rows here")
        assert winding.front_face(True, Bad()) is FrontFace.CCW
        assert winding.front_face(False, Bad()) is FrontFace.CW


from OpenGL.GL import (
    GL_BACK, GL_CULL_FACE, GL_CULL_FACE_MODE, GL_FRONT, GL_FRONT_FACE, glCullFace,
    glGetIntegerv, glIsEnabled,
)


@pytest.fixture
def gl(gl_window):
    return gl_window('winding', size=(32, 32), profile='any')


class TestApplyWindingCull:
    @pytest.mark.usefixtures('gl')
    def test_solid_enables_cull_and_sets_mirror_aware_front_face(self):
        mode = types.SimpleNamespace(matrix=MIRROR_X)
        winding.apply_winding_cull(mode, ccw=True, solid=True)
        assert glIsEnabled(GL_CULL_FACE)
        # CCW geometry under a single-axis mirror draws CW-front.
        assert int(glGetIntegerv(GL_FRONT_FACE)) == GL_CW

    @pytest.mark.usefixtures('gl')
    def test_non_solid_disables_cull(self):
        mode = types.SimpleNamespace(matrix=IDENT)
        winding.apply_winding_cull(mode, ccw=True, solid=False)
        assert not glIsEnabled(GL_CULL_FACE)
        assert int(glGetIntegerv(GL_FRONT_FACE)) == GL_CCW

    @pytest.mark.usefixtures('gl')
    def test_the_pass_record_is_kept_with_what_gl_has(self):
        """The cache remembers culling so a mesh sets it only on a change; VRML97
        geometry setting it through the cache leaves the next mesh culled."""
        mode = types.SimpleNamespace(matrix=IDENT)
        set_cull_state(mode, False, FrontFace.CCW)          # a double-sided mesh
        winding.apply_winding_cull(mode, ccw=True, solid=True)
        assert render_state.cache().snapshot().cull is not CullMode.NONE
        set_cull_state(mode, False, FrontFace.CCW)          # the next double-sided mesh
        assert not glIsEnabled(GL_CULL_FACE)

    @pytest.mark.usefixtures('gl')
    def test_a_pass_with_no_record_sets_the_culled_face(self):
        """A record that has not been written says nothing about what GL has."""
        glCullFace(GL_FRONT)
        set_cull_state(types.SimpleNamespace(), True, FrontFace.CCW)
        assert int(glGetIntegerv(GL_CULL_FACE_MODE)) == GL_BACK

    @pytest.mark.usefixtures('gl')
    def test_missing_matrix_uses_base_winding(self):
        mode = types.SimpleNamespace()          # no .matrix attribute
        winding.apply_winding_cull(mode, ccw=False, solid=True)
        assert int(glGetIntegerv(GL_FRONT_FACE)) == GL_CW
