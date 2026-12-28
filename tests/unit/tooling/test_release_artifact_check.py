"""The check that a wheel or sdist carries nothing the source tree lost, and every built shader.

A stale ``build/lib`` staging directory keeps files that have since been deleted
from the source, and setuptools copies that directory into the wheel without
pruning it -- so a module removed for a reason can be published anyway, and an
import-level regression test cannot see it because the source tree is correct.

:mod:`scripts.check_release_artifact` compares the artifact against the tree it
was built from: every module in the artifact must still exist. That catches the
whole class rather than one named file.
"""
import io
import json
import tarfile
import zipfile

import pytest

from scripts.check_release_artifact import main, missing_shaders, stale_members


def _wheel(tmp_path, names):
    path = tmp_path / "pkg-1.0-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as z:
        for name in names:
            z.writestr(name, b"")
    return str(path)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "src"
    (root / "OpenGLContext" / "loaders").mkdir(parents=True)
    (root / "OpenGLContext" / "__init__.py").write_text("")
    (root / "OpenGLContext" / "loaders" / "__init__.py").write_text("")
    (root / "OpenGLContext" / "loaders" / "resolver.py").write_text("")
    return root


class TestStaleMembers:
    def test_an_artifact_matching_the_tree_is_clean(self, tmp_path, source):
        w = _wheel(tmp_path, ["OpenGLContext/__init__.py",
                              "OpenGLContext/loaders/resolver.py"])
        assert stale_members(w, str(source)) == []

    def test_a_module_the_tree_no_longer_has_is_reported(self, tmp_path, source):
        w = _wheel(tmp_path, ["OpenGLContext/__init__.py",
                              "OpenGLContext/loaders/gzpickle.py"])
        assert stale_members(w, str(source)) == ["OpenGLContext/loaders/gzpickle.py"]

    def test_a_whole_removed_package_is_reported(self, tmp_path, source):
        w = _wheel(tmp_path, ["OpenGLContext/browser/__init__.py",
                              "OpenGLContext/browser/visual.py"])
        assert stale_members(w, str(source)) == [
            "OpenGLContext/browser/__init__.py",
            "OpenGLContext/browser/visual.py"]

    def test_metadata_is_not_mistaken_for_a_stale_module(self, tmp_path, source):
        w = _wheel(tmp_path, ["OpenGLContext/__init__.py",
                              "pkg-1.0.dist-info/METADATA",
                              "pkg-1.0.dist-info/RECORD"])
        assert stale_members(w, str(source)) == []

    def test_data_files_are_checked_too(self, tmp_path, source):
        # A shader or a cube-map face left behind is the same bug as a module.
        w = _wheel(tmp_path, ["OpenGLContext/shaders/gone.frag"])
        assert stale_members(w, str(source)) == ["OpenGLContext/shaders/gone.frag"]

    def test_an_sdist_is_checked_through_its_top_level_prefix(self, tmp_path, source):
        path = tmp_path / "openglcontext-3.0.0a1.tar.gz"
        with tarfile.open(path, "w:gz") as t:
            for name in ("openglcontext-3.0.0a1/OpenGLContext/__init__.py",
                         "openglcontext-3.0.0a1/OpenGLContext/loaders/gzpickle.py"):
                info = tarfile.TarInfo(name)
                t.addfile(info, __import__("io").BytesIO(b""))
        assert stale_members(str(path), str(source)) == [
            "OpenGLContext/loaders/gzpickle.py"]

    def test_files_outside_the_package_are_ignored(self, tmp_path, source):
        # readme/licence live at the sdist root, not in the tree's package dir.
        path = tmp_path / "openglcontext-3.0.0a1.tar.gz"
        with tarfile.open(path, "w:gz") as t:
            for name in ("openglcontext-3.0.0a1/readme.txt",
                         "openglcontext-3.0.0a1/PKG-INFO"):
                t.addfile(tarfile.TarInfo(name), __import__("io").BytesIO(b""))
        assert stale_members(str(path), str(source)) == []


class TestTheBuiltShaders:
    SOURCE = "OpenGLContext/shaders/slang/bloom.slang"
    MANIFEST = "OpenGLContext/shaders/compiled/manifest.json"
    BUILT = ["OpenGLContext/shaders/compiled/bloom.spv", "OpenGLContext/shaders/compiled/bloom.wgsl"]

    def _artifact(self, tmp_path, names, sdist):
        """A wheel, or an sdist, of ``names``; the manifest lists both files of one module."""
        manifest = json.dumps({"modules": {"bloom": {"files": ["bloom.spv", "bloom.wgsl"]}}}).encode()
        contents = {name: manifest if name == self.MANIFEST else b"x" for name in names}
        if sdist:
            path = tmp_path / "pkg-1.0.tar.gz"
            with tarfile.open(path, "w:gz") as t:
                for name, data in contents.items():
                    info = tarfile.TarInfo("pkg-1.0/" + name)
                    info.size = len(data)
                    t.addfile(info, io.BytesIO(data))
        else:
            path = tmp_path / "pkg-1.0-py3-none-any.whl"
            with zipfile.ZipFile(path, "w") as z:
                for name, data in contents.items():
                    z.writestr(name, data)
        return str(path)

    @pytest.mark.parametrize("sdist", [False, True])
    def test_an_artifact_with_each_built_file_lacks_nothing(self, tmp_path, sdist):
        artifact = self._artifact(tmp_path, [self.SOURCE, self.MANIFEST, *self.BUILT], sdist)
        assert missing_shaders(artifact) == []

    @pytest.mark.parametrize("sdist", [False, True])
    def test_a_built_file_the_manifest_lists_is_missed(self, tmp_path, sdist):
        artifact = self._artifact(tmp_path, [self.SOURCE, self.MANIFEST, self.BUILT[0]], sdist)
        assert missing_shaders(artifact) == [self.BUILT[1]]

    def test_an_artifact_made_where_nothing_was_built_is_refused(self, tmp_path, capsys):
        artifact = self._artifact(tmp_path, [self.SOURCE], False)
        assert missing_shaders(artifact) == [self.MANIFEST]
        assert main([artifact, "--source-root", str(tmp_path)]) == 1
        assert "python -m OpenGLContext.render.slang" in capsys.readouterr().out

    def test_an_artifact_with_no_slang_sources_needs_no_built_ones(self, tmp_path):
        assert missing_shaders(self._artifact(tmp_path, ["OpenGLContext/__init__.py"], False)) == []
