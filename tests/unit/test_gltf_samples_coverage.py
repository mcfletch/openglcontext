"""Coverage tests for the Khronos sample-catalogue helpers.

No real network: ``fetch_url`` and ``load_gltf_url`` are monkeypatched so the
Models.md parser and the load_sample variant-fallback loop run offline.
"""
import pytest

from OpenGLContext.loaders.gltf import samples


class TestCatalogParsingSkipsNonMatchingRows:
    def test_row_starting_with_bracket_but_no_link_is_skipped(self, monkeypatch):
        # A line that begins with '| [' (so it passes the cheap prefix filter) but
        # does not match the model-link regex must be skipped, not parsed.
        md = (
            "| [NotAModelLink no closing paren | junk |\n"
            "| [Box](Box/README.md)<br>"
            "[![Box](Box/screenshot/screenshot.jpg)](Box/README.md) | a box |\n"
        )
        monkeypatch.setattr(samples, 'fetch_url',
                            lambda _url, _cache=None: md.encode('utf-8'))
        rows = samples.fetch_sample_catalog()
        assert [r['name'] for r in rows] == ['Box']
        assert rows[0]['screenshot_url'].endswith('Box/screenshot/screenshot.jpg')


class TestLoadSampleVariantFallback:
    def test_first_successful_variant_returned(self, monkeypatch):
        seen = []

        def fake_load(url, _cache_dir=None):
            seen.append(url)
            return 'SCENE'

        monkeypatch.setattr('OpenGLContext.loaders.gltf.load_gltf_url', fake_load)
        assert samples.load_sample('Box') == 'SCENE'
        # It tries the self-contained .glb variant first and stops there.
        assert seen == [samples.SAMPLE_MODELS_BASE + '/Box/glTF-Binary/Box.glb']

    def test_all_variants_fail_reraises_last_error(self, monkeypatch):
        attempts = []

        def fake_load(url, _cache_dir=None):
            attempts.append(url)
            raise IOError("no such variant: %s" % url)

        monkeypatch.setattr('OpenGLContext.loaders.gltf.load_gltf_url', fake_load)
        with pytest.raises(IOError, match='no such variant'):
            samples.load_sample('Box')
        assert len(attempts) == 3      # glb, gltf, embedded all tried


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))


class TestOpeningASampleByURL:
    """Not every sample ships a ``.glb``, and the shelf hands out URLs.

    ``sample_model_url`` names the self-contained binary variant, which is the
    one to prefer -- but Sponza and others only publish ``glTF/``, so opening
    one from the library 404'd. The fallback ``load_sample`` already had has to
    apply to a *URL* too, since that is what a library entry carries.
    """

    SPONZA = samples.sample_model_url('Sponza')

    def test_a_sample_url_that_is_there_is_loaded_as_it_is(self, monkeypatch):
        asked = []

        def fake(url, _cache_dir=None):
            asked.append(url)
            return 'SCENE'
        monkeypatch.setattr('OpenGLContext.loaders.gltf.load_gltf_url', fake)
        assert samples.load_sample_url(self.SPONZA) == 'SCENE'
        assert asked == [self.SPONZA]

    def test_a_missing_binary_variant_falls_back_to_the_gltf_one(self, monkeypatch):
        asked = []

        def fake(url, _cache_dir=None):
            asked.append(url)
            if url.endswith('.glb'):
                raise IOError('404')
            return 'SCENE'
        monkeypatch.setattr('OpenGLContext.loaders.gltf.load_gltf_url', fake)
        assert samples.load_sample_url(self.SPONZA) == 'SCENE'
        assert asked[-1].endswith('/glTF/Sponza.gltf')

    def test_a_url_that_is_not_a_sample_is_left_alone(self, monkeypatch):
        """No guessing at variants for somebody else's server."""
        asked = []

        def fake(url, _cache_dir=None):
            asked.append(url)
            raise IOError('404')
        monkeypatch.setattr('OpenGLContext.loaders.gltf.load_gltf_url', fake)
        with pytest.raises(IOError):
            samples.load_sample_url('https://example.com/mine.glb')
        assert asked == ['https://example.com/mine.glb']

    def test_the_error_it_raises_is_the_last_thing_that_went_wrong(self,
                                                                  monkeypatch):
        def fake(_url, _cache_dir=None):
            raise IOError('no route to host')
        monkeypatch.setattr('OpenGLContext.loaders.gltf.load_gltf_url', fake)
        with pytest.raises(IOError, match='no route to host'):
            samples.load_sample_url(self.SPONZA)

    def test_load_sample_still_works_by_name(self, monkeypatch):
        asked = []

        def fake(url, _cache_dir=None):
            asked.append(url)
            return 'SCENE'
        monkeypatch.setattr('OpenGLContext.loaders.gltf.load_gltf_url', fake)
        assert samples.load_sample('Sponza') == 'SCENE'
        assert asked[0].endswith('.glb')


def test_every_sample_address_names_one_commit_of_the_repository():
    """A branch would give two machines different models: upstream changes a model's material in place."""
    revision = samples.SAMPLE_MODELS_REVISION
    assert len(revision) == 40 and int(revision, 16)
    for address in (samples.SAMPLE_MODELS_BASE, samples.SAMPLE_README_URL, samples.sample_model_url('Duck')):
        assert '/glTF-Sample-Assets/%s/' % revision in address
