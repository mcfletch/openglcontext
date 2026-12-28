"""What more than one test module takes from ``tests/unit/passes/test_fog_render_gl.py``."""


def middle(image, span=8):
    """The mean colour of the middle of the image, where the box is."""
    height, width = image.shape[:2]
    patch = image[height // 2 - span:height // 2 + span,
                  width // 2 - span:width // 2 + span]
    return patch.reshape(-1, 3).mean(axis=0)
