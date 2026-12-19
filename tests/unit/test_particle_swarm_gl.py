"""Emitters of one look drawn as a swarm by the lit pass (GL): how many it takes to make one"""
from __future__ import annotations

import pytest

from OpenGLContext.passes import renderpass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.particles import ParticleEmitter
from OpenGLContext.scenegraph.particleswarm import swarms_of
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import scene_context

ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_IBL': 'off', 'OPENGLCONTEXT_SHADOWS': '0'}


@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _lamps(count, **look):
    """``count`` emitters of one look side by side in front of the camera"""
    return [basenodes.Transform(translation=(0.5 * (index - count / 2), 0.0, -4.0), children=[
        ParticleEmitter(rate=30.0, lifetime=1.0, speed=1.0, worldSpace=True, maxParticles=40, seed=index, **look)])
        for index in range(count)]


def _swarms_after_frames(children):
    with scene_context(children, size=(64, 64), environment=ENVIRONMENT) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        return len(swarms_of(renderpass.current_pass()))


def test_two_emitters_of_an_additive_look_are_drawn_as_one_swarm(core):
    assert _swarms_after_frames(_lamps(2, blending='additive')) == 1


def test_two_emitters_of_a_blended_look_are_drawn_each_by_itself(core):
    assert _swarms_after_frames(_lamps(2, blending='alpha')) == 0


def test_four_emitters_of_a_blended_look_are_drawn_as_one_swarm(core):
    assert _swarms_after_frames(_lamps(4, blending='alpha')) == 1


def test_two_emitters_of_an_additive_look_under_different_clip_planes_are_not_one_swarm(core):
    clipped = basenodes.Transform(translation=(-0.5, 0.0, -4.0), children=[
        basenodes.ClipPlane(plane=(-1.0, 0.0, 0.0, 0.0)),
        ParticleEmitter(rate=30.0, lifetime=1.0, speed=1.0, worldSpace=True, maxParticles=40, seed=1, blending='additive')])
    free = basenodes.Transform(translation=(0.5, 0.0, -4.0), children=[
        ParticleEmitter(rate=30.0, lifetime=1.0, speed=1.0, worldSpace=True, maxParticles=40, seed=2, blending='additive')])
    assert _swarms_after_frames([clipped, free]) == 0
