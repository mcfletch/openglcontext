"""A context drawing a floor and a wall with occlusion.method='screen' (GL): the crease between them darkens."""
import numpy as np

from OpenGLContext.testing.scenes import draw_scene, drawn_image, scene_context
from tests.helpers.ambient_occlusion_frame import SIZE, room


def frame(**definition):
    return draw_scene(room(), size=(SIZE, SIZE), **definition).astype(int)


def test_the_crease_between_floor_and_wall_is_darker_with_occlusion_and_the_rest_is_not():
    plain = frame()
    occluded = frame(occlusion={'method': 'screen', 'radius': 1.0})
    difference = plain.mean(axis=2) - occluded.mean(axis=2)
    assert difference.max() > 6
    assert difference.min() > -3
    assert (np.abs(difference) <= 2).mean() > 0.7


def test_the_darkening_is_a_band_along_the_crease_and_not_scattered_over_the_image():
    plain = frame()
    occluded = frame(occlusion={'method': 'screen', 'radius': 1.0})
    changed = (plain.mean(axis=2) - occluded.mean(axis=2)) > 3
    rows = np.where(changed.any(axis=1))[0]
    assert len(rows) > 0
    assert rows.max() - rows.min() < SIZE // 3


def test_occlusion_with_temporal_anti_aliasing_converges_to_the_same_darkening():
    still = frame(occlusion={'method': 'screen', 'radius': 1.0})
    scene_frames = []
    with scene_context(room(), size=(SIZE, SIZE), occlusion={'method': 'screen', 'radius': 1.0}, quality={'temporalAA': 'taa'}) as context:
        for _ in range(12):
            scene_frames.append(drawn_image(context).astype(int))
    assert abs(scene_frames[-1].mean() - still.mean()) < 4.0
