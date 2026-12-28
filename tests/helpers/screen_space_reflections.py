"""What more than one test module takes from ``tests/unit/passes/test_screen_space_reflections.py``."""

import numpy as np

from OpenGLContext.passes import gbuffer, normalcoding
from OpenGLContext.render import resources
from OpenGLContext.render.device import FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureUsage, WrapMode
from tests.helpers.ambient_occlusion import CAMERA_HEIGHT, PROJECTION, ROTATION, SIZE, WALL_DISTANCE, scene_buffers


def stripes(x_world):
    return np.where((np.floor(x_world * 2.0) % 2 == 0)[..., None], np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]))


def picture(world, hit):
    """The previous frame: stripes on the wall, grey floor, black sky."""
    on_wall = np.abs(world[..., 2] + WALL_DISTANCE) < 1e-6
    image = np.where(on_wall[..., None], stripes(world[..., 0]), 0.3)
    return np.where(hit[..., None], image, 0.0)


def make_texture(image, usage=TextureUsage.SAMPLED | TextureUsage.RENDER):
    height, width = image.shape[:2]
    texture = resources.create_texture(TextureDescription(width, height, TextureFormat.RGBA16_FLOAT, usage))
    texture.set_sampling(SamplerDescription(FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE,
                                            WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.write(np.concatenate([image, np.ones(image.shape[:2] + (1,))], axis=-1).astype('f2'))
    return texture


def upload(roughness=0.04):
    depth, normal, hit, world = scene_buffers(True)
    buffers = gbuffer.GBufferTextures.make(SIZE, SIZE)
    depth_tex = resources.create_texture(TextureDescription(
        SIZE, SIZE, TextureFormat.DEPTH32_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    depth_tex.set_sampling(SamplerDescription(FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
                                              WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    depth_tex.write(depth.astype('f4')[..., None])
    codes = normalcoding.encode(normal.reshape(-1, 3)).reshape(SIZE, SIZE, 2)
    buffers.normal.write(np.where(hit[..., None], codes, 0.0).astype('f2'))
    surface = np.zeros((SIZE, SIZE, 4), 'f')
    surface[..., 0] = roughness
    surface[..., 2] = np.where(hit, gbuffer.SURFACE_OPAQUE / 255.0, 0.0)
    surface[..., 3] = 0.8
    buffers.surface.write(np.rint(surface * 255.0).astype('u1'))
    zeros = np.zeros((SIZE, SIZE, 4), 'f2')
    buffers.ambient_diffuse.write(zeros)
    buffers.ambient_specular.write(zeros)
    buffers.specular_weight.write(np.full((SIZE, SIZE, 4), 255, 'u1'))
    return depth_tex, buffers, hit, world, normal


def expected(world, hit):
    """The colour a mirror floor shows at each floor pixel, and whether the reflected ray hits the wall on screen."""
    on_floor = hit & (np.abs(world[..., 1]) < 1e-6)
    eye = (world - np.array([0.0, CAMERA_HEIGHT, 0.0])) @ ROTATION.T
    normal = ROTATION @ np.array([0.0, 1.0, 0.0])
    incident = eye / np.maximum(np.linalg.norm(eye, axis=-1, keepdims=True), 1e-9)
    reflected = incident - 2.0 * (incident @ normal)[..., None] * normal
    wall_normal = ROTATION @ np.array([0.0, 0.0, 1.0])
    wall_point = ROTATION @ (np.array([0.0, 0.0, -WALL_DISTANCE]) - np.array([0.0, CAMERA_HEIGHT, 0.0]))
    with np.errstate(divide='ignore', invalid='ignore'):
        t = ((wall_point - eye) @ wall_normal) / (reflected @ wall_normal)
    hit_eye = eye + reflected * t[..., None]
    clip = np.concatenate([hit_eye, np.ones_like(hit_eye[..., :1])], axis=-1) @ PROJECTION
    with np.errstate(divide='ignore', invalid='ignore'):
        ndc = clip[..., :2] / clip[..., 3:4]
    on_screen = on_floor & (t > 0) & np.all(np.abs(ndc) < 0.85, axis=-1)
    world_hit = hit_eye @ ROTATION + np.array([0.0, CAMERA_HEIGHT, 0.0])
    return on_floor, on_screen, stripes(world_hit[..., 0])
