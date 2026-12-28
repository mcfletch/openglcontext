"""A splat node that cannot hold GL names says so with an error that survives ``python -O``."""
import pytest

from OpenGLContext.scenegraph import gaussiansplats


@pytest.mark.parametrize('table', ['_BUFFERS', '_TEXTURES', '_ARRAYS'])
def test_a_node_with_nowhere_to_keep_names_raises_a_runtime_error(monkeypatch, table):
    node = gaussiansplats.GaussianSplats()
    monkeypatch.setattr(getattr(gaussiansplats, table), 'entries', lambda owner: None)
    with pytest.raises(RuntimeError, match='cannot hold GL names'):
        gaussiansplats._entries(getattr(gaussiansplats, table), node)
