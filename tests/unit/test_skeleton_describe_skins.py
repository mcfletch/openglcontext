"""A skeleton uploads the skins of the rig it is given again when their slots or inverse binds differ, whatever their counts."""
import numpy as np

from OpenGLContext.character.gpuskeleton import SkeletonCompute


class _Recording(SkeletonCompute):
    def __init__(self):
        super().__init__(4)
        self.uploads = []

    def _upload(self, name, data):
        self.uploads.append((name, np.array(data)))

    def _blend_ready(self):
        return False

    def describe_clips(self, samplers, rest):
        return False

    def blend(self, *args, **named):
        return False

    def run(self, *args, **named):
        return False

    def release(self):
        pass

    def mask_words(self):
        return 1


def _plan(slots, scale=1.0):
    return np.array(slots, dtype=np.int32), np.tile(np.eye(4) * scale, (len(slots), 1, 1))


def _names(skeleton):
    return [name for name, _ in skeleton.uploads]


def test_the_same_plans_are_uploaded_once():
    skeleton = _Recording()
    plans = [_plan([0, 1, 2])]
    skeleton.describe_skins(plans)
    skeleton.describe_skins(plans)
    skeleton.describe_skins([(plans[0][0].copy(), plans[0][1].copy())])
    assert _names(skeleton) == ['joints', 'inverse_bind']


def test_another_rig_with_the_same_counts_is_uploaded_again():
    skeleton = _Recording()
    skeleton.describe_skins([_plan([0, 1, 2])])
    skeleton.describe_skins([_plan([2, 1, 0])])
    assert _names(skeleton) == ['joints', 'inverse_bind'] * 2
    assert skeleton.uploads[2][1].tolist() == [2, 1, 0]


def test_inverse_binds_that_differ_are_uploaded_again():
    skeleton = _Recording()
    skeleton.describe_skins([_plan([0, 1, 2])])
    skeleton.describe_skins([_plan([0, 1, 2], scale=2.0)])
    assert _names(skeleton) == ['joints', 'inverse_bind'] * 2
    assert skeleton.uploads[3][1][0][0][0] == 2.0
