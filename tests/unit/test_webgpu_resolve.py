"""The temporal resolve on a WebGPU device: converging on the anti-aliased image, and carrying history through a moving camera.

The cases of ``test_taa_resolve.py`` (GL) with the same thresholds. A slanted edge is drawn with each frame's jittered projection
into an HDR colour and a depth target, resolved by :class:`~OpenGLContext.passes.device.temporalresolve.HistoryResolve`, and compared with the
same edge drawn at eight times the size and averaged down, which is the coverage each pixel should converge to.
"""
import numpy as np
import pytest

from OpenGLContext.backends.common import pipelines
from OpenGLContext.passes import shadowmath, temporalaa
from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.taapass import camera_motion_pixels
from OpenGLContext.passes.device.temporalresolve import HDR_FORMAT, RESOLVE_BYTES, HistoryResolve, resolve_settings
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BufferBinding, BufferUsage, CompareFunction, DepthState, ShaderStages, TextureFormat, TextureUsage,
)
from OpenGLContext.render.state import PipelineState

SIZE = 64

#: The half plane to the right of the line from (-2, -3) to (2, 3), at depth 5, as two triangles.
CORNERS = [(-2, -3, -5), (2, 3, -5), (22, 3, -5), (-2, -3, -5), (22, 3, -5), (18, -3, -5)]

EDGE = '''
struct Edge { clip: mat4x4<f32> }
@group(0) @binding(0) var<uniform> edge: Edge;
const CORNERS = array<vec3<f32>, 6>(%s);
@vertex fn edge_vertex(@builtin(vertex_index) i: u32) -> @builtin(position) vec4<f32> {
    return edge.clip * vec4<f32>(CORNERS[i], 1.0);
}
@fragment fn edge_fragment() -> @location(0) vec4<f32> { return vec4<f32>(1.0, 1.0, 1.0, 1.0); }
''' % ', '.join('vec3<f32>(%f, %f, %f)' % corner for corner in CORNERS)


class Edges:
    """Draws the half plane through a jittered projection into colour and depth targets of any size."""

    def __init__(self, device):
        self.device = device
        self.pipeline = device.create_pipeline(pipelines.description(
            PipelineState(depth=DepthState(True, CompareFunction.LESS)), shader=EDGE, vertex_entry='edge_vertex',
            fragment_entry='edge_fragment', bind_groups=((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.VERTEX),),),
            color_format=HDR_FORMAT, depth_format=TextureFormat.DEPTH24))
        self.block = device.create_buffer(BufferUsage.UNIFORM, size=64)
        self.group = device.create_bind_group(self.pipeline, 0, [BufferBinding(0, self.block)])

    def targets(self, size):
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
        return (self.device.create_texture(size, size, HDR_FORMAT, usage),
                self.device.create_texture(size, size, TextureFormat.DEPTH24, usage))

    def draw(self, commands, colour, depth, view_projection):
        self.block.write(framescene.matrix_bytes(framescene.device_clip(view_projection)))
        with commands.render_pass(colour, depth, clear=(0.0, 0.0, 0.0, 1.0)) as encoder:
            encoder.set_pipeline(self.pipeline)
            encoder.set_bind_group(0, self.group)
            encoder.draw(6)

    def image(self, view_projection, size):
        colour, depth = self.targets(size)
        commands = self.device.begin_frame()
        self.draw(commands, colour, depth, view_projection)
        self.device.submit(commands)
        return self.device.read_texture(colour)[..., 0].astype('d')


@pytest.fixture(scope='module')
def edges(webgpu_device_shared):
    return Edges(webgpu_device_shared)


def view_projection(shift=0.0, rise=0.0):
    projection = shadowmath.perspective_matrix(1.0, 1.0, 0.1, 50.0).astype('d')
    view = np.identity(4)
    view[3, 0] = -shift
    view[3, 1] = -rise
    return view @ projection


def reference(edges, matrix):
    """The coverage of each pixel, from the same edge drawn eight times the size and averaged."""
    return edges.image(matrix, SIZE * 8).reshape(SIZE, 8, SIZE, 8).mean(axis=(1, 3))


def resolved_after(edges, plan, shifts, believed=None, rise=0.0):
    """Each of ``shifts`` drawn as one frame of ``plan`` and resolved; the last result, as an image.

    ``believed`` gives the shift the resolve is told each frame's camera had (at its starting height), where it is not the pose the frame was drawn with.
    ``rise`` is the camera's height above where it started, in the same unit, in every frame.
    """
    device = edges.device
    resolve = HistoryResolve(device)
    inside = round(SIZE * plan.effective_scale)
    colour, depth = edges.targets(inside)
    image = None
    for number, shift in enumerate(shifts):
        matrix = view_projection(shift, rise * number)
        planned = plan.begin_frame(size=(SIZE, SIZE), fov=1.0, layout='one', scene=1)
        commands = device.begin_frame()
        edges.draw(commands, colour, depth, plan.jitter.jittered(matrix, planned.index, planned.internal_size))
        resolve.begin(commands)
        told = matrix if believed is None else view_projection(believed[number])
        shown = resolve.resolve(colour, depth, planned, told, plan.accumulation)
        device.submit(commands)
        image = device.read_texture(shown)[..., 0].astype('d')
    return image


def aliased(edges, matrix, size=SIZE):
    return edges.image(matrix, size)


class TestTheSettings:
    """The values of the resolve's block, which are the GL resolve's."""

    def frame(self, mode='taa', scale=1.0, frames=1):
        plan = temporalaa.TemporalPlan(mode=mode, scale=scale)
        for _ in range(frames):
            planned = plan.begin_frame(size=(640, 360), fov=1.0, layout='one', scene=1)
        return planned

    def test_the_first_frame_has_no_history_to_read(self):
        settings = resolve_settings(self.frame(), view_projection(), None, 16)
        assert settings.jitter[2] == 0.0
        assert np.array_equal(settings.reproject, np.identity(4))

    def test_a_later_frame_reads_the_history_and_weighs_itself_by_the_frames_so_far(self):
        settings = resolve_settings(self.frame(frames=4), view_projection(), view_projection(), 16)
        assert settings.jitter[2] == 1.0
        assert settings.jitter[3] == pytest.approx(0.25)

    def test_a_history_made_for_this_frame_is_not_read(self):
        settings = resolve_settings(self.frame(frames=4), view_projection(), view_projection(), 16, fresh=True)
        assert settings.jitter[2] == 0.0

    def test_the_weight_stops_falling_at_the_history_length(self):
        settings = resolve_settings(self.frame(frames=40), view_projection(), view_projection(), 16)
        assert settings.jitter[3] == pytest.approx(1 / 16)

    def test_the_jitter_is_in_normalised_device_coordinates_of_the_scene(self):
        planned = self.frame(mode='taau', scale=0.5, frames=3)
        settings = resolve_settings(planned, view_projection(), view_projection(), 16)
        assert settings.jitter[0] == pytest.approx(2.0 * planned.jitter[0] / 320)
        assert settings.jitter[1] == pytest.approx(2.0 * planned.jitter[1] / 180)
        assert settings.texel == pytest.approx((1 / 640, 1 / 360, 1 / 320, 1 / 180))

    def test_the_kernel_is_a_gaussian_of_a_quarter_pixel_in_output_pixels_and_the_weight_cap_is_its_integral(self):
        settings = resolve_settings(self.frame(mode='taau', scale=0.5), view_projection(), None, 16)
        sigma = 0.24 * 0.5
        assert settings.clip[1] == pytest.approx(1 / (2 * sigma ** 2))
        assert settings.clip[2] == pytest.approx(16 * 2 * np.pi * sigma ** 2)

    def test_the_colour_box_narrows_as_the_camera_moves(self):
        planned = self.frame(frames=3)
        still = resolve_settings(planned, view_projection(), view_projection(), 16)
        moving = resolve_settings(planned, view_projection(), view_projection(0.2), 16)
        assert still.clip[0] == 2.0
        assert moving.clip[0] < 2.0
        assert camera_motion_pixels(moving.reproject, (640, 360)) > 4.0

    def test_the_block_is_the_size_the_shader_declares(self):
        settings = resolve_settings(self.frame(), view_projection(), None, 16)
        assert len(settings.pack()) == RESOLVE_BYTES


def test_a_still_edge_converges_on_the_coverage_each_pixel_has(edges):
    truth = reference(edges, view_projection())
    plain = aliased(edges, view_projection())
    resolved = resolved_after(edges, temporalaa.TemporalPlan(mode='taa'), [0.0] * 16)
    plain_error = np.abs(plain - truth).mean()
    resolved_error = np.abs(resolved - truth).mean()
    assert plain_error > 0.003
    assert resolved_error < plain_error / 2


def test_a_flat_image_stays_flat_through_every_frame(edges):
    device = edges.device
    resolve = HistoryResolve(device)
    colour, depth = edges.targets(SIZE)
    plan = temporalaa.TemporalPlan(mode='taa')
    for _ in range(5):
        planned = plan.begin_frame(size=(SIZE, SIZE), fov=1.0, layout='one', scene=1)
        commands = device.begin_frame()
        with commands.render_pass(colour, depth, clear=(0.25, 0.5, 2.0, 1.0)):
            pass
        resolve.begin(commands)
        shown = resolve.resolve(colour, depth, planned, view_projection())
        device.submit(commands)
        assert device.read_texture(shown)[..., 0] == pytest.approx(0.25, abs=2e-3)


def test_history_follows_a_camera_that_moves(edges):
    """The edge is where the camera's matrices put it; told the camera stood still, the resolve smears it."""
    pixel = 2 * 5 * np.tan(0.5) / SIZE
    shifts = [i * 3 * pixel for i in range(8)]
    truth = reference(edges, view_projection(shifts[-1]))
    followed = resolved_after(edges, temporalaa.TemporalPlan(mode='taa'), shifts)
    stood_still = resolved_after(edges, temporalaa.TemporalPlan(mode='taa'), shifts, believed=[0.0] * len(shifts))
    plain = aliased(edges, view_projection(shifts[-1]))
    followed_error = np.abs(followed - truth).mean()
    assert followed_error < np.abs(plain - truth).mean()
    assert followed_error * 2 < np.abs(stood_still - truth).mean()


def test_history_follows_a_camera_that_rises(edges):
    """The same, for a camera moving along the vertical axis of the picture, whose rows run from the top."""
    pixel = 2 * 5 * np.tan(0.5) / SIZE
    rise = 3 * pixel
    shifts = [0.0] * 8
    truth = reference(edges, view_projection(0.0, rise * 7))
    followed = resolved_after(edges, temporalaa.TemporalPlan(mode='taa'), shifts, rise=rise)
    stood_still = resolved_after(edges, temporalaa.TemporalPlan(mode='taa'), shifts, rise=rise, believed=[0.0] * 8)
    followed_error = np.abs(followed - truth).mean()
    assert followed_error < np.abs(aliased(edges, view_projection(0.0, rise * 7)) - truth).mean()
    assert followed_error * 2 < np.abs(stood_still - truth).mean()


def test_a_reset_gives_the_frame_as_it_was_drawn(edges):
    resolved = resolved_after(edges, temporalaa.TemporalPlan(mode='taa'), [0.0])
    assert np.isin(np.round(resolved, 3), [0.0, 1.0]).mean() > 0.9


def test_the_history_is_made_again_for_a_window_of_another_size(edges):
    device = edges.device
    resolve = HistoryResolve(device)
    plan = temporalaa.TemporalPlan(mode='taa')
    for size in (SIZE, SIZE, SIZE // 2):
        colour, depth = edges.targets(size)
        planned = plan.begin_frame(size=(size, size), fov=1.0, layout='one', scene=1)
        commands = device.begin_frame()
        edges.draw(commands, colour, depth, view_projection())
        resolve.begin(commands)
        resolve.resolve(colour, depth, planned, view_projection())
        device.submit(commands)
        assert resolve.size == (size, size)


def test_a_resolve_with_no_frame_to_record_into_says_so(edges):
    colour, depth = edges.targets(SIZE)
    plan = temporalaa.TemporalPlan(mode='taa')
    planned = plan.begin_frame(size=(SIZE, SIZE), fov=1.0, layout='one', scene=1)
    with pytest.raises(RuntimeError, match='begin'):
        HistoryResolve(edges.device).resolve(colour, depth, planned, view_projection())


def bilinear_up(image, size):
    """``image`` brought to ``size`` pixels across by bilinear filtering, as a plain upscale does."""
    inside = image.shape[0]
    positions = (np.arange(size) + 0.5) * inside / size - 0.5
    low = np.clip(np.floor(positions).astype(int), 0, inside - 1)
    high = np.clip(low + 1, 0, inside - 1)
    t = np.clip(positions - low, 0.0, 1.0)
    rows = image[low] * (1 - t)[:, None] + image[high] * t[:, None]
    return rows[:, low] * (1 - t)[None, :] + rows[:, high] * t[None, :]


class TestUpscaling:
    """A frame drawn at half the size resolves to the full size from the samples of many frames."""

    def test_the_answer_is_the_output_size_while_the_scene_is_half_of_it(self, edges):
        plan = temporalaa.TemporalPlan(mode='taau', scale=0.5)
        assert resolved_after(edges, plan, [0.0] * 2).shape == (SIZE, SIZE)

    def test_a_still_edge_converges_closer_to_the_coverage_than_a_bilinear_upscale_of_one_frame(self, edges):
        truth = reference(edges, view_projection())
        small = aliased(edges, view_projection(), SIZE // 2)
        plain_error = np.abs(bilinear_up(small, SIZE) - truth).mean()
        resolved = resolved_after(edges, temporalaa.TemporalPlan(mode='taau', scale=0.5), [0.0] * 32)
        assert np.abs(resolved - truth).mean() < plain_error / 2

    def test_a_flat_image_stays_flat_through_every_frame(self, edges):
        device = edges.device
        resolve = HistoryResolve(device)
        colour, depth = edges.targets(SIZE // 2)
        plan = temporalaa.TemporalPlan(mode='taau', scale=0.5)
        for _ in range(5):
            planned = plan.begin_frame(size=(SIZE, SIZE), fov=1.0, layout='one', scene=1)
            commands = device.begin_frame()
            with commands.render_pass(colour, depth, clear=(0.25, 0.5, 2.0, 1.0)):
                pass
            resolve.begin(commands)
            shown = resolve.resolve(colour, depth, planned, view_projection())
            device.submit(commands)
            assert device.read_texture(shown)[..., 0] == pytest.approx(0.25, abs=2e-3)
