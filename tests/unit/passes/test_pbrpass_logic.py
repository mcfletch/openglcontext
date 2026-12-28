"""Headless tests for PBR-pass logic that needs no GL context.

The instancing/collapse env toggles, the pass's instance predicate and batch-key
choice, and the material-array chunking that keeps a draw under the UBO capacity.
"""
from OpenGLContext import renderoptions
from OpenGLContext.passes import pbrpass
from OpenGLContext.passes.pbrpass import PBRPass, PBRShaderProgram
from OpenGLContext.passes import instancing


class Geom:
    def __init__(self, instanceable=True, content=('g',)):
        if instanceable:
            self.instanceGPU = lambda _mode: None
        self.instanceContentKey = lambda: content


class Shape:
    def __init__(self, geometry, material=None, texture=None):
        self.geometry = geometry
        self.appearance = type('A', (), {'material': material,
                                         'texture': texture})()


class TestInstancingEnvToggles:
    def test_instancing_default_on(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_INSTANCING', raising=False)
        assert pbrpass.instancing_is_enabled() is True

    def test_instancing_off(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', 'off')
        assert pbrpass.instancing_is_enabled() is False

    def test_collapse_default_on(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_INSTANCE_COLLAPSE', raising=False)
        assert pbrpass.instance_collapse_is_enabled() is True

    def test_collapse_off(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCE_COLLAPSE', '0')
        assert pbrpass.instance_collapse_is_enabled() is False


class TestPassInstancing:
    def test_instancing_enabled_property_reads_env(self, monkeypatch):
        p = PBRPass.__new__(PBRPass)
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', '1')
        renderoptions.reset_env_cache()
        assert p.instancing_enabled is True
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', 'false')
        renderoptions.reset_env_cache()
        assert p.instancing_enabled is False

    def test_instancing_environment_is_read_once(self, monkeypatch):
        p = PBRPass.__new__(PBRPass)
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', 'false')
        renderoptions.reset_env_cache()
        assert p.instancing_enabled is False
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', '1')
        assert p.instancing_enabled is False
        renderoptions.reset_env_cache()
        assert p.instancing_enabled is True

    def test_get_shader_program_builds_and_caches_pbr_program(self):
        p = PBRPass.__new__(PBRPass)
        p._shader_program_instance = None
        prog = p.getShaderProgram()
        assert isinstance(prog, PBRShaderProgram)
        assert p.getShaderProgram() is prog     # cached, same instance

    def test_instanceable_requires_instance_gpu(self):
        p = PBRPass.__new__(PBRPass)
        assert p._instanceable(Shape(Geom(instanceable=True))) is True
        assert p._instanceable(Shape(Geom(instanceable=False))) is False

    def test_instance_key_uses_content_when_collapse_on(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCE_COLLAPSE', '1')
        p = PBRPass.__new__(PBRPass)
        node = Shape(Geom(content=('C', 2.0)))
        assert p._instanceKey(node) == instancing.geometry_content_key(node)

    def test_instance_key_uses_texture_when_collapse_off(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCE_COLLAPSE', 'off')
        p = PBRPass.__new__(PBRPass)
        node = Shape(Geom(content=('C', 2.0)))
        assert p._instanceKey(node) == instancing.geometry_texture_key(node)


class TestMaterialChunks:
    def _chunks(self, members, materials, indices, max_mats):
        p = PBRPass.__new__(PBRPass)
        return list(p._material_chunks(members, materials, indices, max_mats))

    def test_single_chunk_when_under_capacity(self):
        mats = [object(), object()]
        members = ['a', 'b', 'c']
        indices = [0, 1, 0]
        chunks = self._chunks(members, mats, indices, max_mats=4)
        assert chunks == [(members, mats, indices)]

    def test_splits_and_rebases_indices_over_capacity(self):
        m0, m1, m2, m3 = object(), object(), object(), object()
        materials = [m0, m1, m2, m3]
        # members reference materials 0,1,2,3,0 in order
        members = ['A', 'B', 'C', 'D', 'E']
        indices = [0, 1, 2, 3, 0]
        chunks = self._chunks(members, materials, indices, max_mats=2)
        # Every member appears exactly once across chunks.
        seen = [m for cm, _, _ in chunks for m in cm]
        assert sorted(seen) == sorted(members)
        # Each chunk holds at most max_mats distinct materials, indices rebased.
        for cm, cmat, cidx in chunks:
            assert len(cmat) <= 2
            assert max(cidx) < len(cmat)
            # the rebased index resolves back to the original material
            for member, gi in zip(cm, cidx, strict=True):
                original = members.index(member)
                assert cmat[gi] is materials[indices[original]]

    def test_repeated_material_stays_in_same_chunk(self):
        m0, m1 = object(), object()
        materials = [m0, m1]
        members = ['A', 'B', 'C']
        indices = [0, 1, 0]     # only two distinct materials
        chunks = self._chunks(members, materials, indices, max_mats=2)
        assert len(chunks) == 1


def test_an_impostor_setting_is_uploaded_only_when_it_changes(monkeypatch):
    program = pbrpass.PBRShaderProgram()
    program.program = 5
    sent = []
    monkeypatch.setattr(program, '_set_uniform1i',
                        lambda name, value, target=None: sent.append((name, value, target)))
    program.set_impostor(0)
    program.set_impostor(0)
    assert sent == [('impostorGrid', 0, 5), ('impostorHemi', 1, 5)]
    program.set_impostor(8, hemi=False)
    assert sent[-2:] == [('impostorGrid', 8, 5), ('impostorHemi', 0, 5)]
    program.program = 6                       # another set of programs is bound
    program.set_impostor(8, hemi=False)
    assert sent[-2:] == [('impostorGrid', 8, 6), ('impostorHemi', 0, 6)]
    assert len(sent) == 6
