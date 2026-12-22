"""The near plane a walking camera remembers is the scene's, and a new scene replaces it.

Walking pulls the near plane inside the avatar's capsule and keeps the free-fly one
to put back when walking ends. A catalogue browser that leaves a walkable world for
a small model frames the model, which sets the near plane for the model, and then
ends walking: putting back the world's near plane would clip the model away.
"""
from OpenGLContext.move.viewplatform import ViewPlatform
from OpenGLContext.viewer import framing
from OpenGLContext.viewer.sceneviewer import ViewerContext

CITY_NEAR = 4.0


def _viewer_that_walked_a_city():
    viewer = ViewerContext.__new__(ViewerContext)
    viewer.platform = ViewPlatform()
    viewer.platform.setFrustum(1.0, None, 0.1, 5000.0)     # the near plane walking pulled in
    viewer._flyNear = CITY_NEAR                           # the one it will put back
    return viewer


def test_ending_a_walk_in_a_new_scene_keeps_that_scenes_near_plane():
    viewer = _viewer_that_walked_a_city()
    pose = framing.fit_sphere(0.15)
    viewer.applyCameraPose(pose)
    viewer.restoreFlyClipping()
    near = viewer.platform.frustum[2]
    assert near == pose.near
    assert near < CITY_NEAR


def test_ending_a_walk_in_the_same_scene_puts_the_free_fly_near_plane_back():
    viewer = _viewer_that_walked_a_city()
    viewer.restoreFlyClipping()
    assert viewer.platform.frustum[2] == CITY_NEAR
