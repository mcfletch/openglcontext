"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_temporal_frame.py``."""

from OpenGLContext.testing.scenes import drawn_image, scene_context


def drawn(children, size, count, move=None, **definition):
    """The last of ``count`` frames of ``children``, grey levels; ``move(platform, frame)`` places the camera each."""
    with scene_context(children, size=(size, size), api='webgpu', ibl='off', **definition) as context:
        platform = context.getViewPlatform()
        for number in range(count):
            if move is not None:
                move(platform, number)
            image = drawn_image(context)
    return image.astype(float).mean(axis=2)
