"""What more than one test module takes from ``tests/unit/gltf/test_gltf_environment_sky_render.py``."""

from tests.helpers.viewcapture import view_frame


def capture(tmp_path, body, name):
    """The frame the viewer draws for the document, as floats from 0 to 1."""
    source = tmp_path / (name + '.gltf')
    source.write_bytes(body)  # noqa: OGC121 a file a test writes in its own temporary directory
    return view_frame([source, '--no-physics', '--no-shadows', '--no-rotate',
                       '--frames', '6', '--capture-delay', '0.2',
                       '--size', '160x160'],
                      str(tmp_path / (name + '.png'))) / 255.0
