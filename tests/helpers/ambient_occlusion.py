"""What more than one test module takes from ``tests/unit/passes/test_ambient_occlusion.py``."""

import numpy as np
from OpenGL import GL

from OpenGLContext.passes import gbuffer, normalcoding, shadowmath
from OpenGLContext.render import resources
from OpenGLContext.render.device import FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureUsage, WrapMode


SIZE = 96
PROJECTION = shadowmath.perspective_matrix(1.0, 1.0, 0.1, 100.0).astype('d')


#: The camera is 1.5 m above the floor, pitched 35 degrees down, 3 m from a wall it faces.
CAMERA_HEIGHT = 1.5
PITCH = np.radians(35.0)
WALL_DISTANCE = 3.0


#: World to eye rotation: rows are the camera's right, up and back.
ROTATION = np.array([[1.0, 0.0, 0.0],
                     [0.0, np.cos(PITCH), -np.sin(PITCH)],
                     [0.0, np.sin(PITCH), np.cos(PITCH)]])


def scene_buffers(wall=True, size=SIZE, pitch=PITCH, projection=PROJECTION):
    """Depth, view-space normal, coverage and world position of each pixel, row 0 at the bottom as a texture has it."""
    ndc = (np.arange(size) + 0.5) / size * 2.0 - 1.0
    x, y = np.meshgrid(ndc, ndc)
    direction = np.stack([x * np.tan(0.5), y * np.tan(0.5), -np.ones_like(x)], axis=-1)
    camera = np.array([0.0, CAMERA_HEIGHT, 0.0])
    rotation = np.array([[1.0, 0.0, 0.0],
                         [0.0, np.cos(pitch), -np.sin(pitch)],
                         [0.0, np.sin(pitch), np.cos(pitch)]])
    planes = [(np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 0.0]))]
    if wall:
        planes.append((np.array([0.0, 0.0, 1.0]), np.array([0.0, 0.0, -WALL_DISTANCE])))
    best = np.full(direction.shape[:2], np.inf)
    normal = np.zeros(direction.shape)
    for world_normal, through in planes:
        n_eye = rotation @ world_normal
        c_eye = n_eye @ (rotation @ (through - camera))
        along = direction @ n_eye
        with np.errstate(divide='ignore', invalid='ignore'):
            t = np.where(np.abs(along) > 1e-9, c_eye / along, np.inf)
        t = np.where(t > 0, t, np.inf)
        nearer = t < best
        best = np.where(nearer, t, best)
        normal = np.where(nearer[..., None], n_eye, normal)
    hit = np.isfinite(best)
    # a normal the G-buffer's encoding takes, where no surface was hit
    normal = np.where(hit[..., None], normal, (0.0, 0.0, 1.0))
    point = np.where(hit[..., None], direction * np.where(hit, best, 0.0)[..., None], 0.0)
    clip = np.concatenate([point, np.ones_like(point[..., :1])], axis=-1) @ projection
    depth = np.where(hit, (clip[..., 2] / np.where(hit, clip[..., 3], 1.0)) * 0.5 + 0.5, 1.0)
    world = point @ rotation + camera
    return depth, normal, hit, world


def upload(depth, normal, hit, roughness=0.5, specular=0.0, size=SIZE):
    """The textures of a frame: scene colour, depth and a G-buffer, with 1.0 of diffuse light everywhere hit."""
    buffers = gbuffer.GBufferTextures.make(size, size)
    depth_tex = resources.create_texture(TextureDescription(
        size, size, TextureFormat.DEPTH32_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    depth_tex.set_sampling(SamplerDescription(FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
                                              WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    depth_tex.write(depth.astype('f4')[..., None])
    codes = normalcoding.encode(normal.reshape(-1, 3)).reshape(size, size, 2)
    buffers.normal.write(np.where(hit[..., None], codes, 0.0).astype('f2'))
    surface = np.zeros((size, size, 4), 'f')
    surface[..., 0] = roughness
    surface[..., 2] = np.where(hit, gbuffer.SURFACE_OPAQUE / 255.0, 0.0)
    surface[..., 3] = 0.8
    buffers.surface.write(np.rint(surface * 255.0).astype('u1'))
    light = np.where(hit[..., None], 1.0, 0.0) * np.ones((size, size, 4))
    buffers.ambient_diffuse.write(light.astype('f2'))
    buffers.ambient_specular.write((light * specular).astype('f2'))
    scene = resources.create_texture(TextureDescription(
        size, size, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    scene.set_sampling(SamplerDescription(FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
                                          WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    scene.write((light * (1.0 + specular)).astype('f2'))
    return scene, depth_tex, buffers


def read(texture, channels, size):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    form = {1: GL.GL_RED, 4: GL.GL_RGBA}[channels]
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, form, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(size, size, channels).astype('d')


def floor_rows(world, distance, column=SIZE // 2):
    """The row of the centre column whose floor point is ``distance`` from the wall."""
    on_floor = np.abs(world[:, column, 1]) < 1e-6
    rows = np.where(on_floor)[0]
    return rows[np.argmin(np.abs((world[rows, column, 2] + WALL_DISTANCE) - distance))]


#: A pitch at which the floor is seen nearly edge on towards the far rows.
GRAZING = np.radians(8.0)


#: A projection whose near plane is so close that one step of a 32-bit depth buffer is 8 cm on the floor.
COARSE = shadowmath.perspective_matrix(1.0, 1.0, 0.000005, 100.0).astype('d')


def assert_floor_is_open(visibility, hit):
    assert np.percentile(visibility[hit[::2, ::2]], 1) > 0.97
