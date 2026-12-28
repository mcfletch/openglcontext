"""The environment probe of a device frame: irradiance, prefiltered specular and the BRDF table.

:class:`~OpenGLContext.passes.ibl.IBLProbe` builds these for GL; this module builds the same three
textures on a :class:`~OpenGLContext.render.device.Device`, with the render passes of
``shaders/slang/ibl.slang``, so a surface reads them as ``pbr.frag``'s ``iblMode`` 2 does.

* the irradiance map: a cube of 32 texels a side, the cosine-weighted hemisphere about each
  direction, in the units ``pbr.frag`` multiplies by the albedo (irradiance over pi);
* the specular map: a cube of 128 texels a side with 5 levels, level ``j`` the environment
  filtered by the GGX lobe of roughness ``j / 4``;
* the BRDF table: 256 texels a side, the split-sum scale in red and bias in green, read at
  (cosine of the view angle, roughness).

The environment they are made from is an :class:`EnvironmentSource`, chosen as the GL probe
chooses: the scene's own image-based light, else a registered panorama (an HDRBackground, or
``OPENGLCONTEXT_ENV_HDR``), else a cube-map face set (``OPENGLCONTEXT_ENV_CUBEMAP``), else the
built-in studio.  The choice and the arithmetic of the sources are device-free and tested as such.
"""
from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.shadersource import SHADER_DIR
from OpenGLContext.backends.common import pipelines
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BufferBinding, BufferUsage, Device, Frame, Pipeline, Sampler, SamplerBinding,
    ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage,
)

log = logging.getLogger(__name__)

__all__ = [
    'BRDF_SIZE', 'ENVIRONMENT_GROUP', 'ENV_SIZE', 'EnvironmentSource', 'IRRADIANCE_SIZE', 'PREFILTER_LEVELS',
    'PREFILTER_SIZE', 'Probe', 'ProbeBuild', 'build_probe', 'choose_source', 'dummy_probe_textures', 'float_mip_chain',
    'half_faces', 'mean_radiance', 'turn_columns', 'convolve_cube', 'upload_light',
]

#: The sizes the GL probe builds, which ``IBLProbe`` states.
ENV_SIZE = 128
IRRADIANCE_SIZE = 32
PREFILTER_SIZE = 128
PREFILTER_LEVELS = 5
BRDF_SIZE = 256
#: The rows of spherical-harmonic coefficients, l <= 2, an image-based light's irradiance is made from.
IRRADIANCE_COEFFICIENTS = 9

FORMAT = TextureFormat.RGBA16_FLOAT
#: The most a half float holds.
HALF_MAX = float(np.finfo(np.float16).max)

#: What a lit draw reads of the probe: the irradiance cube, the specular cube, the BRDF table and the sampler of all
#: three.
ENVIRONMENT_GROUP = (
    BindingLayout(0, BindingKind.TEXTURE_CUBE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.TEXTURE_CUBE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(3, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
)


@dataclass(frozen=True)
class EnvironmentSource:
    """Where a probe's environment comes from.

    ``kind`` is ``light`` (``data`` is an ImageBasedLight), ``equirect`` (``data`` is an ``(h, w, 3)`` float panorama),
    ``cube`` (``data`` maps a face's GL offset to a ``(128, 128, 3)`` float array), ``generated`` (``data`` is the
    device cube a ``GeneratedCubeMapTexture`` was drawn into and the light that names it) or ``studio`` (no data).
     ``key`` names what it was made from, which changes when a probe has to be built again.
    """

    kind: str
    key: tuple
    data: Any = None

    @property
    def studio(self) -> bool:
        """Whether the environment is the built-in studio, which a document's own lighting turns off."""
        return self.kind == 'studio'

    def same_as(self, other: 'EnvironmentSource') -> bool:
        """Whether a probe made of ``other`` is this one's: the same light at the same version, or equal keys."""
        if self.kind != other.kind:
            return False
        if self.kind == 'light':
            return self.data is other.data and self.key == other.key
        if self.kind == 'generated':
            return self.data[0] is other.data[0] and self.key == other.key
        return self.key == other.key


def choose_source(light: Any, panorama: Optional[np.ndarray], generation: int, prefix: Optional[str],
                  faces: Any) -> EnvironmentSource:
    """The environment a probe is built from, in the order the GL probe takes them.

    ``light`` is the scene's image-based light or None; it counts only where it has specular images and the nine
    coefficients of its irradiance, and is not a generated cube (the pass chooses those, from the cube it has drawn).
     ``panorama`` and its ``generation`` are the registered equirectangular image; ``prefix`` names a face set and
    ``faces`` is a function that reads it, answering None where a face is missing.
    """
    if (light is not None and getattr(light, 'generated', None) is None and light.specular
            and len(light.irradianceCoefficients) >= IRRADIANCE_COEFFICIENTS):
        return EnvironmentSource('light', ('light', light.version), light)
    if panorama is not None:
        return EnvironmentSource('equirect', ('equirect', generation), panorama)
    if prefix:
        found = faces(prefix)
        if found is not None:
            return EnvironmentSource('cube', ('cube', prefix), found)
    return EnvironmentSource('studio', ('studio',))


_MEANS: dict[tuple, tuple[np.ndarray, tuple[float, float, float]]] = {}


class PreparedPanorama(NamedTuple):
    """What a probe's build reads of an equirectangular panorama on the processor: its mip chain as half floats and its
    mean radiance.
    """

    pixels: np.ndarray
    #: ``(h, w, 4)`` half floats for each level, ``pixels`` first.
    levels: list[np.ndarray]
    mean: tuple[float, float, float]


#: The panoramas made ready, newest last; a panorama is found by being the same array.
_PREPARED: list[PreparedPanorama] = []
_PREPARED_LIMIT = 4
_PREPARED_LOCK = threading.Lock()


def prepared_panorama(pixels: Any) -> Optional[PreparedPanorama]:
    """The preparation of ``pixels`` where :func:`prepare_panorama` has made it, else None."""
    with _PREPARED_LOCK:
        return next((held for held in _PREPARED if held.pixels is pixels), None)


def prepare_panorama(pixels: np.ndarray) -> PreparedPanorama:
    """The mip chain of ``pixels`` as half floats and its mean radiance, made once for the array.

    A probe's build takes them from here, so a thread other than the one that draws can make them ahead of the frame
    that installs the panorama; the build makes them itself where nothing has.  The last few panoramas are kept, found
    by being the same array.
    """
    held = prepared_panorama(pixels)
    if held is not None:
        return held
    made = PreparedPanorama(pixels, [half_faces(level) for level in float_mip_chain(pixels)], _sphere_mean(pixels))
    with _PREPARED_LOCK:
        _PREPARED.append(made)
        del _PREPARED[:-_PREPARED_LIMIT]
    return made


def _sphere_mean(pixels: Any) -> tuple[float, float, float]:
    """The radiance of the panorama ``pixels`` averaged over the sphere, its rows weighted by the solid angle they
    cover.
    """
    rows = np.asarray(pixels, dtype=np.float64)
    weight = np.cos((0.5 - (np.arange(rows.shape[0]) + 0.5) / rows.shape[0]) * np.pi)
    mean = (rows.mean(axis=1) * weight[:, None]).sum(axis=0) / weight.sum()
    return (float(mean[0]), float(mean[1]), float(mean[2]))


def mean_radiance(source: Optional[EnvironmentSource]) -> tuple[float, float, float]:
    """The radiance of ``source`` averaged over the sphere, as RGB: the light a streak of rain in the open takes from
    the sky.

    Known for a panorama, whose rows are weighted by the solid angle they cover; any other source, and None, give black.
     The mean is kept for as long as the panorama is the one the source was made from.
    """
    if source is None or source.kind != 'equirect' or source.data is None:
        return (0.0, 0.0, 0.0)
    prepared = prepared_panorama(source.data)
    if prepared is not None:
        return prepared.mean
    held = _MEANS.get(source.key)
    if held is not None and held[0] is source.data:
        return held[1]
    if len(_MEANS) > 8:
        _MEANS.clear()
    result = _sphere_mean(source.data)
    _MEANS[source.key] = (source.data, result)
    return result


def half_faces(pixels: Any) -> np.ndarray:
    """``(h, w, 3)`` float radiance as ``(h, w, 4)`` half floats, opaque, clamped to what a half holds."""
    rows = np.asarray(pixels, dtype=np.float32)
    out = np.ones(rows.shape[:2] + (4,), dtype=np.float16)
    out[..., :3] = np.clip(rows[..., :3], -HALF_MAX, HALF_MAX)
    return out


def float_mip_chain(texels: np.ndarray) -> list[np.ndarray]:
    """``texels`` and the levels under it, each the box average of the one before, down to one texel.

    A level is ``max(size // 2, 1)`` texels on each side; a side that is not even gives its last texel
    the extra source texel (:func:`~OpenGLContext.passes.device.framescene.box_weights`).
    """
    levels = [np.asarray(texels, dtype=np.float32)]
    while max(levels[-1].shape[:2]) > 1:
        level = levels[-1]
        for axis in (0, 1):
            size = level.shape[axis]
            if size == 1:
                continue
            if size % 2 == 0:
                halves = level.reshape(*level.shape[:axis], size // 2, 2, *level.shape[axis + 1:])
                level = halves.mean(axis=axis + 1, dtype=np.float32)
            else:
                level = np.moveaxis(np.tensordot(framescene.box_weights(size), level, axes=([1], [axis])), 0, axis)
        levels.append(level.astype(np.float32))
    return levels


def turn_columns(turn: Any) -> np.ndarray:
    """The ``(3, 4)`` rows of a 3 by 3 turn's columns, padded to four floats, as the passes' block holds them.

    A direction ``d`` reads the environment at ``d @ turn``, so row ``k`` is ``turn[:, k]``.
    """
    matrix = np.identity(3) if turn is None else np.asarray(turn, dtype=np.float64)
    rows = np.zeros((3, 4), dtype=np.float32)
    rows[:, :3] = matrix.T
    return rows


class _Block(NamedTuple):
    """One pass's ``Params``: the turn, the scale, the face, roughness, environment size, target size and light level.
    """

    turn: Optional[Any] = None
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    face: int = 0
    roughness: float = 0.0
    environment_size: float = 1.0
    size: float = 1.0
    lod: float = 0.0

    def pack(self) -> bytes:
        head = np.zeros((3, 4), dtype=np.float32)
        head[:] = turn_columns(self.turn)
        rows = np.array([(*self.scale, 0.0), (self.face, self.roughness, self.environment_size, self.size),
                         (self.lod, 0.0, 0.0, 0.0)], dtype=np.float32)
        return head.tobytes() + rows.tobytes()


#: Bytes of one ``Params`` block.
PARAMS_BYTES = 96
_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC


class Probe:
    """The three textures a lit draw reads, and the environment they were made from.

    The irradiance and specular maps are arrays of ``layers`` cubes: layer 0 is the scene's environment, and a zone's
    probe (a capture of what is seen from inside the zone, or an image-based light the zone names) has a layer of its
    own (:func:`convolve_cube`, :func:`upload_light`).
    """

    def __init__(self, source: EnvironmentSource, irradiance: Texture, prefilter: Texture,
                 brdf: Texture, sampler: Sampler, layers: int = 1) -> None:
        self.source = source
        self.irradiance = irradiance
        self.prefilter = prefilter
        self.brdf = brdf
        self.sampler = sampler
        #: How many cubes each of the two arrays holds.
        self.layers = layers

    @property
    def studio(self) -> bool:
        """Whether the environment is the built-in studio."""
        return self.source.studio

    @property
    def max_lod(self) -> float:
        """The highest mip level of the specular map, which a roughness of 1 reads."""
        return float(PREFILTER_LEVELS - 1)


def dummy_probe_textures(device: Device) -> tuple[Texture, Texture]:
    """A one-texel cube and a one-texel table: what a draw binds in a frame with no probe."""
    cube = device.create_texture(1, 1, FORMAT, TextureUsage.SAMPLED, layers=6, cube=True)
    table = device.create_texture(1, 1, FORMAT, TextureUsage.SAMPLED)
    return cube, table


class _Recorder:
    """The passes of one probe build: pipelines for each entry point, and a block of ``Params`` for each draw."""

    def __init__(self, device: Device, frame: Optional[Frame] = None) -> None:
        self.device = device
        #: The frame the passes are recorded into, which the caller submits where it gave one and this submits where it
        #: did not.
        self.own_frame = frame is None
        self.frame = frame
        self.blocks: list[bytes] = []
        self.draws: list[tuple] = []
        #: How many of ``draws`` are recorded, and the buffer of every draw's ``Params``, made with the first.
        self.recorded = 0
        self._params: Optional[Any] = None
        #: The bind groups the draws share, by entry point and by the entry point with what it reads.
        self._groups: dict[Any, Any] = {}
        self.pipelines: dict[str, Pipeline] = {}
        self.sampler = device.create_sampler(filter='linear', wrap='clamp')
        #: Reads one texel of a level exactly, at the direction of its centre.
        self.nearest = device.create_sampler(filter='nearest', wrap='clamp')
        self.equirect_sampler = device.create_sampler(filter='linear', wrap='repeat', wrap_t='clamp')
        stride = -(-PARAMS_BYTES // device.uniform_alignment) * device.uniform_alignment
        self.stride = stride
        self.layouts = {
            'studio_fragment': (),
            'brdf_fragment': (),
            'equirect_fragment': (BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
                                  BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT)),
            'irradiance_fragment': (BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
                                    BindingLayout(2, BindingKind.TEXTURE_CUBE_ARRAY, ShaderStages.FRAGMENT)),
        }
        self.layouts['downsample_fragment'] = self.layouts['irradiance_fragment']
        self.layouts['cube_copy_fragment'] = self.layouts['irradiance_fragment']
        self.layouts['prefilter_fragment'] = self.layouts['irradiance_fragment']
        self.layouts['resample_fragment'] = self.layouts['irradiance_fragment']

    def pipeline(self, entry: str) -> Pipeline:
        if entry not in self.pipelines:
            groups: list[Any] = [(BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT, dynamic=True),)]
            if self.layouts[entry]:
                groups.append(self.layouts[entry])
            self.pipelines[entry] = self.device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(self.device, 'ibl', vertex='screen_vertex',
                                                              fragment=entry),
                bind_groups=tuple(groups), color_format=FORMAT,
                constants={'FINEST_LEVELS': int(self.device.software)} if entry == 'irradiance_fragment' else None))
        return self.pipelines[entry]

    def draw(self, entry: str, target: Texture, layer: int, level: int, block: _Block,
             bindings: tuple = ()) -> None:
        """One full-screen draw of ``entry`` into face ``layer`` at ``level`` of ``target``, reading ``bindings``."""
        self.draws.append((entry, target, layer, level, len(self.blocks) * self.stride, bindings))
        self.blocks.append(block.pack())

    def submit(self, count: Optional[int] = None) -> bool:
        """Record the draws not yet recorded and submit them; True once every draw of the recorder is.

        Draws go into the caller's frame where it gave one.  Otherwise each call submits a frame of its own holding
        every remaining draw, or the next ``count`` of them.
        """
        if self._params is None:
            packed = bytearray(self.stride * max(len(self.blocks), 1))
            for index, block in enumerate(self.blocks):
                packed[index * self.stride:index * self.stride + len(block)] = block
            self._params = self.device.create_buffer(BufferUsage.UNIFORM, size=len(packed))
            self._params.write(bytes(packed))
        frame = self.device.begin_frame() if self.own_frame else self.frame
        assert frame is not None
        last = len(self.draws) if count is None or not self.own_frame else min(self.recorded + count, len(self.draws))
        while self.recorded < last:
            self._record(frame, *self.draws[self.recorded])
            self.recorded += 1
        if self.own_frame:
            self.device.submit(frame)
        return self.recorded == len(self.draws)

    def _record(self, frame: Frame, entry: str, target: Texture, layer: int, level: int, offset: int,
                bindings: tuple) -> None:
        pipeline = self.pipeline(entry)
        with frame.render_pass(target, None, clear=(0.0, 0.0, 0.0, 1.0), color_layer=layer,
                               color_level=level) as encoder:
            encoder.set_pipeline(pipeline)
            if entry not in self._groups:
                assert self._params is not None
                self._groups[entry] = self.device.create_bind_group(
                    pipeline, 0, [BufferBinding(0, self._params, size=PARAMS_BYTES)]
                )
            encoder.set_bind_group(0, self._groups[entry], offsets=(offset,))
            if bindings:
                if (entry, bindings) not in self._groups:
                    self._groups[entry, bindings] = self.device.create_bind_group(pipeline, 1, list(bindings))
                encoder.set_bind_group(1, self._groups[entry, bindings])
            encoder.draw(3)


def _cube(device: Device, size: int, levels: int, cubes: int = 1) -> Texture:
    return device.create_texture(size, size, FORMAT, _USAGE, layers=6 * cubes, mip_levels=levels, cube=True)


def _levels_of(size: int) -> int:
    return max(1, size.bit_length())


def _write_faces(texture: Texture, faces: list[np.ndarray], level: int = 0, first: int = 0) -> None:
    """Write six faces into the layers of ``texture`` from layer ``first``."""
    for face, pixels in enumerate(faces):
        texture.write(half_faces(pixels), level=level, layer=first + face)


class ProbeBuild:
    """The passes that make a probe, submitted a few at a time.

    The textures are made and every pass is listed when the build is constructed, which takes a few milliseconds.  Each
    :meth:`step` submits some of the passes in a frame of its own, until every pass is submitted and the probe is ready
    to read. :func:`build_probe` is a build that takes all its passes in one step.
    """

    def __init__(self, device: Device, source: EnvironmentSource, layers: int = 1) -> None:
        self.source = source
        self.layers = layers
        self._device = device
        self._recorder = recorder = _Recorder(device)
        self._irradiance = irradiance = _cube(device, IRRADIANCE_SIZE, 1, layers)
        self._prefilter = prefilter = _cube(device, PREFILTER_SIZE, PREFILTER_LEVELS, layers)
        self._brdf = brdf = device.create_texture(BRDF_SIZE, BRDF_SIZE, FORMAT, _USAGE)
        if source.kind == 'light':
            _light_passes(recorder, device, source.data, irradiance, prefilter)
        elif source.kind == 'generated':
            from OpenGLContext.scenegraph.imagebasedlight import _rotation_matrix  # noqa: PLC0415 kept with its use

            light = source.data[1]
            env = _environment_cube(recorder, device, source)
            intensity = float(light.intensity)
            scale = tuple(intensity * float(tint) for tint in getattr(light, 'tint', (1.0, 1.0, 1.0)))
            turn = _rotation_matrix(light.rotation) if light.rotated else None
            _convolutions(recorder, env, irradiance, prefilter, float(ENV_SIZE), turn, scale)  # type: ignore[arg-type]  # three floats
        else:
            env = _environment_cube(recorder, device, source)
            _convolutions(recorder, env, irradiance, prefilter, float(ENV_SIZE))
        recorder.draw('brdf_fragment', brdf, 0, 0, _Block(size=float(BRDF_SIZE)))

    @property
    def passes(self) -> int:
        """How many passes the probe is made of."""
        return len(self._recorder.draws)

    def step(self, passes: Optional[int] = None) -> Optional[Probe]:
        """Submit the next ``passes`` passes, or all of those left where it is None; the probe once none is left, else
        None.
        """
        if not self._recorder.submit(passes):
            return None
        sampler = self._device.create_sampler(filter='linear', wrap='clamp')
        return Probe(self.source, self._irradiance, self._prefilter, self._brdf, sampler, self.layers)


def build_probe(device: Device, source: EnvironmentSource, layers: int = 1) -> Probe:
    """The irradiance map, the specular map and the BRDF table of ``source``, drawn on ``device``.

    The environment is layer 0 of arrays of ``layers`` cubes.  The passes are recorded into one frame and submitted
    before this returns, so a frame that follows reads finished textures.  :class:`ProbeBuild` makes the same probe over
    several frames.
    """
    probe = ProbeBuild(device, source, layers).step()
    assert probe is not None
    return probe


def convolve_cube(device: Device, probe: Probe, cube: Texture, layer: int, frame: Optional[Frame] = None) -> None:
    """Fill layer ``layer`` of ``probe``'s maps from the cube ``cube``, which has a mip chain of 128 texel faces.

    The passes are the ones the scene's environment is convolved with.  They are recorded into ``frame`` where one is
    given, to be submitted after the faces of ``cube`` are drawn into it, and into a frame of their own, submitted
    before this returns, where it is not.
    """
    if not 0 < layer < probe.layers:
        raise ValueError('layer %d is not a zone layer of a probe of %d layers' % (layer, probe.layers))
    recorder = _Recorder(device, frame)
    _convolutions(recorder, cube, probe.irradiance, probe.prefilter, float(ENV_SIZE), first=6 * layer)
    recorder.submit()


def upload_light(device: Device, probe: Probe, light: Any, layer: int) -> None:
    """Fill layer ``layer`` of ``probe``'s maps from the image-based light ``light``, as the scene's own light fills
    layer 0.
    """
    if not 0 < layer < probe.layers:
        raise ValueError('layer %d is not a zone layer of a probe of %d layers' % (layer, probe.layers))
    recorder = _Recorder(device)
    _light_passes(recorder, device, light, probe.irradiance, probe.prefilter, first=6 * layer)
    recorder.submit()


def _environment_cube(recorder: _Recorder, device: Device, source: EnvironmentSource) -> Texture:
    """The 128 texel environment cube, with every mip level, from a panorama, a face set or the studio."""
    env = _cube(device, ENV_SIZE, _levels_of(ENV_SIZE))
    if source.kind == 'equirect':
        chain = prepare_panorama(source.data).levels
        panorama = device.create_texture(
            chain[0].shape[1], chain[0].shape[0], FORMAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST,
            mip_levels=len(chain))
        for level, pixels in enumerate(chain):
            panorama.write(pixels, level=level)
        for face in range(6):
            recorder.draw('equirect_fragment', env, face, 0, _Block(face=face, size=float(ENV_SIZE)),
                          (TextureBinding(0, panorama), SamplerBinding(1, recorder.equirect_sampler)))
    elif source.kind == 'cube':
        for offset, pixels in source.data.items():
            env.write(half_faces(pixels), level=0, layer=offset)
    elif source.kind == 'generated':
        for face in range(6):
            recorder.draw('cube_copy_fragment', env, face, 0, _Block(face=face, size=float(ENV_SIZE)),
                          (SamplerBinding(1, recorder.sampler), TextureBinding(2, source.data[0])))
    else:
        for face in range(6):
            recorder.draw('studio_fragment', env, face, 0, _Block(face=face, size=float(ENV_SIZE)))
    for level in range(1, env.mip_levels):
        for face in range(6):
            recorder.draw('downsample_fragment', env, face, level,
                          _Block(face=face, size=float(max(ENV_SIZE >> level, 1))),
                          (SamplerBinding(1, recorder.nearest), TextureBinding(2, env, levels=(level - 1, 1))))
    return env


def _convolutions(recorder: _Recorder, env: Texture, irradiance: Texture, prefilter: Texture,
                  environment_size: float, turn: Any = None, scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
                  with_irradiance: bool = True, first: int = 0) -> None:
    """The irradiance map and every level of the specular map, convolved from the cube ``env`` into the cube that starts
    at layer ``first``.
    """
    reading = (SamplerBinding(1, recorder.sampler), TextureBinding(2, env))
    if with_irradiance:
        for face in range(6):
            recorder.draw('irradiance_fragment', irradiance, first + face, 0,
                          _Block(turn=turn, scale=scale, face=face, size=float(IRRADIANCE_SIZE)), reading)
    for level in range(PREFILTER_LEVELS):
        size = max(1, PREFILTER_SIZE >> level)
        roughness = level / float(max(1, PREFILTER_LEVELS - 1))
        for face in range(6):
            recorder.draw('prefilter_fragment', prefilter, first + face, level,
                          _Block(turn=turn, scale=scale, face=face, roughness=roughness,
                                 environment_size=environment_size, size=float(size)), reading)


def _light_passes(recorder: _Recorder, device: Device, light: Any, irradiance: Texture,
                  prefilter: Texture, first: int = 0) -> None:
    """Fill the maps from an image-based light.

    The irradiance is its coefficients evaluated into the six faces.  A light whose images are
    convolved already is read at the level each of the probe's roughness levels falls on
    (:func:`~OpenGLContext.passes.ibl.roughness_lod`), turned and scaled by the light's rotation and
    intensity; a light whose one image is the environment is filtered for each roughness.
    """
    from OpenGLContext.passes import ibl  # noqa: PLC0415 the GL probe's module imports GL
    from OpenGLContext.passes.ibl import _resized  # noqa: PLC0415 the GL probe's own resampling of a light's level
    from OpenGLContext.scenegraph.imagebasedlight import _rotation_matrix  # noqa: PLC0415 kept with its use

    _write_faces(irradiance, light.irradiance_faces(IRRADIANCE_SIZE), first=first)
    intensity = float(light.intensity)
    turn = _rotation_matrix(light.rotation) if light.rotated else None
    scale = (intensity, intensity, intensity)
    prefiltered = getattr(light, 'prefiltered', True)
    chain = light.specular if prefiltered else light.specular[:1]
    size = int(chain[0][0].shape[0])
    levels = _levels_of(size)
    count = min(len(chain), levels)
    cube = _cube(device, size, count if prefiltered else levels)
    for level in range(count):
        wanted = max(1, size >> level)
        _write_faces(cube, [_resized(np.asarray(pixels, np.float32)[..., :3], wanted) for pixels in chain[level]],
                     level=level)
    if not prefiltered:
        mips = [float_mip_chain(np.asarray(pixels, np.float32)[..., :3]) for pixels in chain[0]]
        for level in range(1, cube.mip_levels):
            _write_faces(cube, [mips[face][level] for face in range(6)], level=level)
    if prefiltered:
        reading = (SamplerBinding(1, recorder.sampler), TextureBinding(2, cube))
        for level in range(PREFILTER_LEVELS):
            lod = ibl.roughness_lod(level, count, PREFILTER_LEVELS)
            for face in range(6):
                recorder.draw('resample_fragment', prefilter, first + face, level,
                              _Block(turn=turn, scale=scale, face=face,
                                     size=float(max(1, PREFILTER_SIZE >> level)), lod=lod), reading)
    else:
        _convolutions(recorder, cube, irradiance, prefilter, float(size), turn, scale, with_irradiance=False,
                      first=first)
