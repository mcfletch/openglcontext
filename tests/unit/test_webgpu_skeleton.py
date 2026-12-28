"""A crowd's skeletons composed and blended by compute passes on a WebGPU device, against the numpy path.

The numpy path is the definition of where a joint ends up, so what the compute passes have to do is agree
with it: palettes for a deep rig and a shallow one, blends of one and two clips, a layer masked to part of
the body, the joints a figure carrying something writes to the scenegraph, and the picture the palette poses.
"""
import numpy as np
import pytest

from OpenGLContext.character import gpuskeleton
from OpenGLContext.character.attachment import attach
from OpenGLContext.character.crowd import Crowd
from OpenGLContext.character.model import CharacterModel
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from OpenGLContext.loaders.gltf.animation import quat_xyzw_to_vrml_rows
from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.scenegraph.basenodes import DirectionalLight, Transform
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers._crowd_asset import crowd_character_glb
from tests.unit._character_assets import skinned_bar_glb

SIZE = (96, 96)
MATRIX_BYTES = 64


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def read(device, buffer, size):
    """The first ``size`` bytes of a device buffer: through the wgpu queue, or the buffer's own read on a Vulkan device."""
    if getattr(device, 'wgpu', None) is None:
        return bytes(buffer.read(size))
    return bytes(device.wgpu.queue.read_buffer(buffer.wgpu, 0, size))


def models_of(glb, tmp_path, count):
    path = tmp_path / 'rig.glb'
    path.write_bytes(glb)
    document = parse_gltf(str(path))
    models = [CharacterModel(load_gltf(document=document)) for _ in range(count)]
    for model in models:
        model.mixer.pose_write = 'exposed'
    return models


def scene_of(models):
    return [Transform(translation=(index * 1.5 - 2.0, 0.0, 0.0), children=[model.group])
            for index, model in enumerate(models)] + [
        DirectionalLight(direction=(-0.3, -0.4, -1.0), color=(1, 1, 1), intensity=2.0)]


def palettes_of(context, crowd, models):
    """``(worst difference, matrices checked)`` between the palette on the device and the numpy joint matrices."""
    palette = webgpu_pass(context).skin_palette()
    device = context.windowsystem.device
    stored = np.frombuffer(read(device, palette.buffer, palette.used * MATRIX_BYTES), dtype='<f4').reshape(-1, 4, 4)
    worst, checked = 0.0, 0
    for model in models:
        for wanted, plan in zip(model.mixer.joint_matrices(), model.mixer._skin_plans, strict=True):  # noqa: SLF001 the mixer offers no public list of its skin plans
            for mesh in plan[0].meshes:
                base = palette.reserved_base(mesh)
                assert base is not None, 'the mesh holds no range of the palette'
                got = stored[base:base + len(wanted)]
                worst = max(worst, float(np.abs(got - wanted.astype('f4')).max()))
                checked += len(wanted)
    return worst, checked


class TestComposingSkeletonsOnTheDevice:
    def drive(self, glb, tmp_path, figures=4):
        models = models_of(glb, tmp_path, figures)
        crowd = Crowd()
        for index, model in enumerate(models):
            model.play(sorted(model.clips)[0])
            model.mixer.layers[0].tracks[0].time = 0.17 * index
            crowd.add(model)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(8):
                crowd.update(1 / 60.0, mode=context)
                drawn_image(context)
            assert crowd._skeleton is not None, 'the crowd did not compose its skeletons on the device'  # noqa: SLF001 Crowd offers no public view of its compute skeleton
            return palettes_of(context, crowd, models)

    def test_the_palettes_match_the_numpy_ones_over_a_deep_rig(self, tmp_path):
        worst, checked = self.drive(crowd_character_glb(joints=57, vertices=512), tmp_path)
        assert checked >= 57 * 4
        assert worst < 1e-5

    def test_the_poses_are_submitted_outside_the_frames_in_flight(self, tmp_path):
        models = models_of(skinned_bar_glb(), tmp_path, 3)
        crowd = Crowd()
        for index, model in enumerate(models):
            model.play(sorted(model.clips)[0])
            model.mixer.layers[0].tracks[0].time = 0.17 * index
            crowd.add(model)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            device = context.windowsystem.device
            submit, submit_with_next = device.submit, device.submit_with_next
            counted = []

            def spy(frame, **named):
                counted.append(named.get('counted', True))
                return submit(frame, **named)

            def spy_with_next(frame):
                counted.append(False)
                return submit_with_next(frame)

            device.submit, device.submit_with_next = spy, spy_with_next
            try:
                for _ in range(3):
                    crowd.update(1 / 60.0, mode=context)
            finally:
                del device.submit, device.submit_with_next
            assert counted, 'the crowd made no submission'
            assert not any(counted), 'a pose is compute work for the frame that draws it, and holds no place among the frames in flight'

    def test_the_ranges_a_compute_pass_writes_are_counted_by_the_palette(self, tmp_path):
        models = models_of(skinned_bar_glb(), tmp_path, 3)
        crowd = Crowd()
        for model in models:
            model.play(sorted(model.clips)[0])
            crowd.add(model)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(2):
                crowd.update(1 / 60.0, mode=context)
                drawn_image(context)
            palette = webgpu_pass(context).skin_palette()
            bases = np.array([palette.reserved_base(mesh) for model in models for plan in model.mixer._skin_plans for mesh in plan[0].meshes])  # noqa: SLF001 the mixer offers no public list of its skin plans
            before = palette.serial
            crowd.update(1 / 60.0, members=crowd.members[1:], mode=context)
            written = palette.written_at(bases)
            assert written[0] <= before and (written[1:] > before).all(), 'the figures posed are written and the other is not'

    def test_a_shallow_rig_agrees_too(self, tmp_path):
        worst, checked = self.drive(skinned_bar_glb(), tmp_path)
        assert checked > 0
        assert worst < 1e-5

    def test_the_switch_off_leaves_the_crowd_on_the_processor(self, tmp_path, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_GPU_SKELETON', '0')
        models = models_of(skinned_bar_glb(), tmp_path, 2)
        crowd = Crowd()
        for model in models:
            model.play(sorted(model.clips)[0])
            crowd.add(model)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(3):
                crowd.update(1 / 60.0, mode=context)
                drawn_image(context)
            assert crowd._skeleton is None  # noqa: SLF001 Crowd offers no public view of its compute skeleton


class TestBlendingClipsOnTheDevice:
    def drive(self, tmp_path, tracks=2, interpolation='LINEAR', equipped=0, masked=0, figures=5, alternate=False, blends=None,
              added=0):
        models = models_of(crowd_character_glb(joints=57, vertices=256, clips=6, interpolation=interpolation),
                           tmp_path, figures)
        crowd = Crowd()
        names = sorted(models[0].clips)
        for index, model in enumerate(models):
            model.play(names[index % len(names)])
            if tracks > 1:
                model.play(names[(index + 1) % len(names)], fade=0.5)
                model.mixer.layers[0].tracks[0].weight = 0.35 + 0.1 * index
                model.mixer.layers[0].tracks[-1].weight = 0.65 - 0.1 * index
            for position, track in enumerate(model.mixer.layers[0].tracks):
                track.time = 0.13 * index + 0.07 * position
            if masked and (index % 2 or not alternate):
                upper = frozenset(range(masked, model.mixer.rig.n))
                layer = model.mixer.layer('upper', mask=upper, weight=0.8 if index % 2 else 1.0)
                layer.play(names[(index + 2) % len(names)])
                layer.tracks[0].time = 0.09 * index
            if added:
                legs = frozenset(range(20, model.mixer.rig.n))
                pedal = model.mixer.layer('pedal', mask=legs, weight=0.0 if index == 2 else 0.5 + 0.1 * index, additive=True)
                for position in range(added):
                    pedal.play(names[(index + 3 + position) % len(names)], fade=0.5 if position else 0.0,
                               reference=0.2 * position + 0.1)
                for position, track in enumerate(pedal.tracks):
                    track.weight = 0.8 - 0.25 * position
                    track.time = 0.11 * index + 0.05 * position
            if equipped:
                rig = model.mixer.rig
                attach(rig.transforms[min(equipped, rig.n - 1)], Transform())
            crowd.add(model)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(9):
                crowd.update(0.0, mode=context)
                drawn_image(context)
            skeleton = crowd._skeleton  # noqa: SLF001 Crowd offers no public view of its compute skeleton
            assert skeleton is not None and skeleton.clip_index, 'the crowd did not blend on the device'
            if blends is not None:
                held = skeleton.blend
                skeleton.blend = lambda *given: blends.append(len(given[2])) or held(*given)
                crowd.update(0.0, mode=context, bounds=False)
                skeleton.blend = held
            joints = skeleton.joints_per_figure
            pose_size = len(models) * joints * 3 * 16
            raw = read(context.windowsystem.device, skeleton._tables['pose'].buffer, pose_size)  # noqa: SLF001 the compute skeleton offers no public view of its pose buffer
            return models, np.frombuffer(raw, dtype='<f4').reshape(len(models), joints, 3, 4)

    @staticmethod
    def blended(model):
        wanted = model.mixer.pose()
        for layer in model.mixer.layers:
            if layer.weight and layer.tracks:
                model.mixer._apply_layer(layer, wanted, {})  # noqa: SLF001 the mixer offers no public blended pose with its layers applied
        return wanted

    def worst(self, models, read):
        worst = {'translation': 0.0, 'rotation': 0.0, 'scale': 0.0}
        for figure, model in enumerate(models):
            wanted = self.blended(model)
            for path, (name, width) in enumerate((('translation', 3), ('rotation', 4), ('scale', 3))):
                got = read[figure, :, path, :width]
                mine = np.asarray(wanted[path])[:, :width]
                if name == 'rotation':
                    flip = np.sign(np.sum(got * mine, axis=1))[:, None]
                    flip[flip == 0] = 1.0
                    got = got * flip
                worst[name] = max(worst[name], float(np.abs(got - mine).max()))
        return worst

    @pytest.mark.parametrize('interpolation', ['LINEAR', 'CUBICSPLINE'])
    @pytest.mark.parametrize('tracks', [1, 2])
    def test_the_pose_matches_the_numpy_one(self, tracks, interpolation, tmp_path):
        models, read = self.drive(tmp_path, tracks, interpolation)
        for name, value in self.worst(models, read).items():
            assert value < 1e-5, name

    @pytest.mark.parametrize('tracks', [1, 2])
    def test_a_layer_masked_to_part_of_the_body_matches_too(self, tracks, tmp_path):
        models, read = self.drive(tmp_path, tracks, masked=30)
        for name, value in self.worst(models, read).items():
            assert value < 1e-5, name

    @pytest.mark.parametrize('interpolation', ['LINEAR', 'CUBICSPLINE'])
    @pytest.mark.parametrize('added', [1, 2])
    def test_an_additive_layer_adds_the_difference_from_its_reference_frame_as_the_numpy_blend_does(self, added, interpolation, tmp_path):
        models, read = self.drive(tmp_path, 2, interpolation, added=added)
        for name, value in self.worst(models, read).items():
            assert value < 1e-5, name

    def test_figures_doing_different_things_are_blended_in_one_pass_and_match_the_numpy_pose(self, tmp_path):
        blends = []
        models, read = self.drive(tmp_path, 2, masked=30, alternate=True, figures=6, blends=blends)
        assert blends == [6], 'one blend for the six figures, whatever each is playing'
        for name, value in self.worst(models, read).items():
            assert value < 1e-5, name


class TestAFigureCarryingSomethingOnTheDevice:
    def drive(self, tmp_path, equipped, masked=0):
        return TestBlendingClipsOnTheDevice().drive(tmp_path, 2, equipped=equipped, masked=masked)

    def test_it_keeps_the_blend_on_the_device_and_writes_the_joints_the_scenegraph_reads(self, tmp_path):
        models, _ = self.drive(tmp_path, equipped=40)
        worst, checked = 0.0, 0
        for model in models:
            mixer = model.mixer
            written = mixer.writable_slots()
            assert len(written), 'nothing was hung on a joint'
            wanted = TestBlendingClipsOnTheDevice.blended(model)
            turned = quat_xyzw_to_vrml_rows(wanted[1][written])
            for index, slot in enumerate(written):
                node = mixer.rig.transforms[int(slot)]
                for got, mine in ((node.translation, wanted[0][int(slot)]), (node.rotation, turned[index]),
                                  (node.scale, wanted[2][int(slot)])):
                    worst = max(worst, float(np.abs(np.asarray(got, dtype='d') - mine).max()))
                checked += 1
        assert checked > 0
        assert worst < 1e-5

    def test_a_masked_layer_reaches_the_joints_it_writes(self, tmp_path):
        models, _ = self.drive(tmp_path, equipped=40, masked=30)
        for model in models:
            written = model.mixer.writable_slots()
            wanted = TestBlendingClipsOnTheDevice.blended(model)
            for slot in written:
                node = model.mixer.rig.transforms[int(slot)]
                assert np.abs(np.asarray(node.translation, dtype='d') - wanted[0][int(slot)]).max() < 1e-5


class TestThePictureThePalettePoses:
    def picture(self, tmp_path, compute):
        models = models_of(crowd_character_glb(joints=12, vertices=512, clips=4), tmp_path, 3)
        crowd = Crowd(compute=compute)
        for index, model in enumerate(models):
            model.play(sorted(model.clips)[index])
            model.mixer.layers[0].tracks[0].time = 0.2 + 0.15 * index
            crowd.add(model)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            context.platform.setPosition((0, 1, 6))
            for _ in range(8):
                crowd.update(1 / 60.0, mode=context)
                image = drawn_image(context)
            assert (crowd._skeleton is not None) == compute  # noqa: SLF001 Crowd offers no public view of its compute skeleton
            return image.astype(int)

    def test_a_crowd_posed_on_the_device_is_drawn_as_the_processor_poses_it(self, tmp_path):
        on_device = self.picture(tmp_path, True)
        on_processor = self.picture(tmp_path, False)
        assert (on_processor.sum(axis=2) > 90).sum() > 100, 'the figures are in the picture'
        assert np.abs(on_device - on_processor).max() <= 2


@pytest.fixture
def device():
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

    made = WebGPUDevice.create()
    yield made
    made.close()


class Owner:
    """A mesh, as far as the palette's ranges read one."""


class TestThePaletteTheSkeletonWrites:
    def test_a_range_a_compute_pass_fills_keeps_its_matrices_where_the_palette_outgrows_its_buffer(self, device):
        from OpenGLContext.passes import webgpuskin

        palette = webgpuskin.SkinPalette(device, capacity=4)
        filled, placed, newcomer = Owner(), Owner(), Owner()
        base = palette.reserve(filled, 2)
        palette.buffer.write(np.full((2, 16), 7.0, dtype=np.float32).tobytes(), base * MATRIX_BYTES)
        palette.place(placed, np.full((2, 4, 4), 3.0), 1)
        before = palette.buffer
        palette.place(newcomer, np.full((3, 4, 4), 5.0), 1)
        assert palette.buffer is not before and palette.generation == 1
        palette.flush()
        stored = np.frombuffer(read(device, palette.buffer, 7 * MATRIX_BYTES), dtype='<f4').reshape(-1, 16)
        assert (stored[:2] == 7.0).all(), 'the range the pass filled'
        assert (stored[2:4] == 3.0).all() and (stored[4:7] == 5.0).all()

    def test_a_pose_placed_in_a_range_a_pass_filled_is_written_again(self, device):
        from OpenGLContext.passes import webgpuskin

        palette = webgpuskin.SkinPalette(device, capacity=8)
        owner = Owner()
        palette.place(owner, np.full((2, 4, 4), 1.0), 4)
        assert palette.reserve(owner, 2) == 0 and palette.reserved_base(owner) == 0
        palette.buffer.write(np.full((2, 16), 9.0, dtype=np.float32).tobytes())
        assert palette.place(owner, np.full((2, 4, 4), 1.0), 4) == 0
        palette.flush()
        assert (np.frombuffer(read(device, palette.buffer, 2 * MATRIX_BYTES), dtype='<f4') == 1.0).all()

    def test_a_mesh_that_holds_no_range_has_none(self, device):
        from OpenGLContext.passes import webgpuskin

        assert webgpuskin.SkinPalette(device, capacity=4).reserved_base(Owner()) is None


class TestTheArithmeticOfAPose:
    """Worlds and palettes from a pose made of every kind of transform, against float64 matrices.

    The crowds of the character tests carry their mesh nodes outside the rig, so the inverse of the mesh node's world is the
    identity there; here the mesh node is a joint with a rotation, a non-uniform scale and a translation.
    """

    FIGURES = 3

    def pose(self):
        rng = np.random.default_rng(5)
        translation = rng.normal(size=(self.FIGURES, 4, 3))
        rotation = rng.normal(size=(self.FIGURES, 4, 4))
        rotation /= np.linalg.norm(rotation, axis=2, keepdims=True)
        scale = rng.uniform(0.5, 1.5, size=(self.FIGURES, 4, 3))
        return translation.astype(np.float32), rotation.astype(np.float32), scale.astype(np.float32)

    def expected(self, pose, parents, slots, inverse_bind, mesh_slot):
        from OpenGLContext.character.rig import compose_local

        local = compose_local(pose[0].reshape(-1, 3).astype(float), pose[1].reshape(-1, 4).astype(float),
                              pose[2].reshape(-1, 3).astype(float)).reshape(self.FIGURES, 4, 4, 4)
        world = local.copy()
        for joint in range(4):
            if parents[joint] >= 0:
                world[:, joint] = local[:, joint] @ world[:, parents[joint]]
        palettes = []
        for figure in range(self.FIGURES):
            joints = np.stack([world[figure, slot] if slot >= 0 else np.eye(4) for slot in slots])
            inverse = np.linalg.inv(world[figure, mesh_slot]) if mesh_slot >= 0 else np.eye(4)
            palettes.append(inverse_bind @ joints @ inverse)
        return np.concatenate(palettes)

    @pytest.mark.parametrize('mesh_slot', [3, -1])
    def test_a_palette_is_the_inverse_bind_the_joint_and_the_inverse_of_the_mesh_node(self, device, mesh_slot):
        from OpenGLContext.character import webgpuskeleton
        from OpenGLContext.render.device import BufferUsage

        parents = np.array([-1, 0, 1, 1], dtype=np.int32)
        slots = np.array([1, 2, -1], dtype=np.int32)
        rng = np.random.default_rng(9)
        inverse_bind = np.tile(np.eye(4), (3, 1, 1))
        inverse_bind[:, 3, :3] = rng.normal(size=(3, 3))
        skeleton = webgpuskeleton.WebGPUSkeleton(device, parents, 4)
        skeleton.describe_skins([(slots, inverse_bind.astype(np.float32))])
        palette = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, size=self.FIGURES * 3 * MATRIX_BYTES)
        pose = self.pose()
        targets = [(figure, 0, mesh_slot, figure * 3) for figure in range(self.FIGURES)]
        assert skeleton.run(pose, targets, palette)
        found = np.frombuffer(read(device, palette, self.FIGURES * 3 * MATRIX_BYTES), dtype='<f4').reshape(-1, 4, 4)
        assert np.abs(found - self.expected(pose, parents, slots, inverse_bind, mesh_slot)).max() < 1e-4

    def test_a_joint_scaled_to_nothing_has_the_identity_for_the_inverse_of_a_mesh_node(self, device):
        from OpenGLContext.character import webgpuskeleton
        from OpenGLContext.render.device import BufferUsage

        skeleton = webgpuskeleton.WebGPUSkeleton(device, np.array([-1, 0], dtype=np.int32), 2)
        skeleton.describe_skins([(np.array([0], dtype=np.int32), np.eye(4, dtype=np.float32).reshape(1, 4, 4))])
        palette = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, size=MATRIX_BYTES)
        translation = np.zeros((1, 2, 3), dtype=np.float32)
        rotation = np.tile(np.array([0, 0, 0, 1], dtype=np.float32), (1, 2, 1))
        scale = np.ones((1, 2, 3), dtype=np.float32)
        scale[0, 1] = 0.0
        assert skeleton.run((translation, rotation, scale), [(0, 0, 1, 0)], palette)
        found = np.frombuffer(read(device, palette, MATRIX_BYTES), dtype='<f4').reshape(4, 4)
        assert np.isfinite(found).all() and np.allclose(found, np.eye(4), atol=1e-6)


class TestTheCrowdLeavesTheDevice:
    @pytest.mark.parametrize('figures', [2, 5])
    def test_a_figure_taken_out_of_the_crowd_is_posed_from_its_own_matrices_again(self, tmp_path, figures):
        models = models_of(crowd_character_glb(joints=12, vertices=256, clips=3), tmp_path, figures)
        crowd = Crowd()
        for model in models:
            model.play(sorted(model.clips)[0])
            crowd.add(model)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(4):
                crowd.update(1 / 60.0, mode=context)
                drawn_image(context)
            leaving = models[0]
            crowd.remove(leaving)
            leaving.update(0.3)
            drawn_image(context)
            worst, checked = palettes_of(context, crowd, [leaving])
        assert checked > 0
        assert worst < 1e-5

    def test_a_context_given_a_new_palette_gets_a_new_skeleton(self, tmp_path):
        models = models_of(skinned_bar_glb(), tmp_path, 2)
        crowd = Crowd()
        for model in models:
            model.play(sorted(model.clips)[0])
            crowd.add(model)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(3):
                crowd.update(1 / 60.0, mode=context)
                drawn_image(context)
            first = crowd._skeleton  # noqa: SLF001 Crowd offers no public view of its compute skeleton
            webgpu_pass(context).skin.palette = None  # noqa: SLF001 what the pass does when its context is given a new device
            crowd.update(1 / 60.0, mode=context)
            drawn_image(context)
            assert crowd._skeleton is not None and crowd._skeleton is not first  # noqa: SLF001 Crowd offers no public view of its compute skeleton
            worst, _ = palettes_of(context, crowd, models)
        assert worst < 1e-5


class TestWhatTheDeviceAllows:
    def test_a_device_that_binds_fewer_than_ten_storage_buffers_to_a_stage_keeps_the_blend_on_the_processor(self, device):
        from OpenGLContext.character import webgpuskeleton

        device.storage_stage_limit = 8
        skeleton = webgpuskeleton.WebGPUSkeleton(device, np.array([-1, 0, 1], dtype=np.int32), 3)
        assert skeleton.ok
        assert not skeleton.describe_clips([], None)
        assert not skeleton.blend([], [], [])

    def test_a_pose_of_more_joints_than_a_dispatch_reaches_is_left_to_the_processor(self, device):
        from OpenGLContext.character import webgpuskeleton
        from OpenGLContext.render.device import BufferUsage

        skeleton = webgpuskeleton.WebGPUSkeleton(device, np.array([-1, 0], dtype=np.int32), 2)
        skeleton.describe_skins([(np.array([0, 1], dtype=np.int32), np.tile(np.eye(4, dtype=np.float32), (2, 1, 1)))])
        count = webgpuskeleton.MAX_GROUPS * webgpuskeleton.GROUP
        assert not skeleton.run(None, [(0, 0, -1, 0)], device.create_buffer(BufferUsage.STORAGE, size=128),
                                count=count)

    def test_a_context_with_no_compute_is_not_given_a_skeleton(self, device, caplog):
        from OpenGLContext.character import webgpuskeleton
        from OpenGLContext.render.device import DeviceUnavailable

        class Bare:
            api = device.api
            shader_language = device.shader_language
            uniform_alignment = 256

            def create_compute_pipeline(self, description):
                raise DeviceUnavailable('this device has no compute pipelines')

        assert not webgpuskeleton.WebGPUSkeleton(Bare(), np.array([-1], dtype=np.int32), 1).ok
        assert 'no compute pipelines' in caplog.text


class TestTheInterface:
    def test_the_two_backends_hold_the_same_methods(self):
        from OpenGLContext.character import webgpuskeleton

        for name in ('describe_skins', 'describe_clips', 'blend', 'run', 'mask_words', 'release'):
            assert callable(getattr(gpuskeleton.GPUSkeleton, name))
            assert callable(getattr(webgpuskeleton.WebGPUSkeleton, name))


class TestCrowdsOfOneLayoutPosedTogether:
    """The crowds of figures of other builds on one rig layout are blended, composed and written to the palette by one set of dispatches in a batch."""

    @staticmethod
    def crowds(tmp_path, reaches=(2.0, 3.0), figures=3):
        crowds, models = [], []
        for number, reach in enumerate(reaches):
            path = tmp_path / ('build%d.glb' % number)
            path.write_bytes(crowd_character_glb(joints=57, vertices=256, clips=4, seed=11 + number, spine=reach, still=False))
            document = parse_gltf(str(path))
            crowd = Crowd()
            for index in range(figures):
                model = CharacterModel(load_gltf(document=document))
                model.mixer.pose_write = 'exposed'
                names = sorted(model.clips)
                model.play(names[(index + number) % len(names)])
                model.mixer.layers[0].tracks[0].time = 0.11 * index + 0.05 * number
                crowd.add(model)
                models.append(model)
            crowds.append(crowd)
        return crowds, models

    @pytest.mark.parametrize('api', ['webgpu', 'vulkan'])
    def test_two_crowds_are_one_set_of_dispatches_and_each_figure_is_posed_from_its_own_rest(self, tmp_path, api):
        from OpenGLContext.character import webgpuskeleton
        from OpenGLContext.testing.glcontext import vulkan_unavailable

        if api == 'vulkan' and vulkan_unavailable(prefer='software'):
            pytest.skip(vulkan_unavailable(prefer='software'))
        crowds, models = self.crowds(tmp_path)
        dispatched = []
        real = webgpuskeleton.WebGPUSkeleton._dispatch

        def counting(self, *passes, **named):
            dispatched.append((self, [each[0] for each in passes]))
            return real(self, *passes, **named)

        software = {'software': True} if api == 'vulkan' else {}
        with scene_context(scene_of(models), size=SIZE, api=api, ibl='off', **software) as context:
            for _ in range(8):
                with webgpuskeleton.dispatch_batch(context):
                    for crowd in crowds:
                        crowd.update(0.0, mode=context, bounds=False)
                drawn_image(context)
            assert all(crowd._skeleton is not None for crowd in crowds)  # noqa: SLF001 Crowd offers no public view of its compute skeleton
            webgpuskeleton.WebGPUSkeleton._dispatch = counting
            try:
                with webgpuskeleton.dispatch_batch(context):
                    for crowd in crowds:
                        crowd.update(0.0, mode=context, bounds=False)
            finally:
                webgpuskeleton.WebGPUSkeleton._dispatch = real
            assert len(dispatched) == 1 and dispatched[0][1] == ['blend', 'world', 'palette'], dispatched
            assert all(dispatched[0][0] is not crowd._skeleton for crowd in crowds)  # noqa: SLF001 Crowd offers no public view of its compute skeleton
            for model in models:
                model.mixer.apply()            # the pose of each figure worked out on the processor, which the palette is held to
            worst, checked = 0.0, 0
            for number, crowd in enumerate(crowds):
                found = palettes_of(context, crowd, models[3 * number:3 * number + 3])
                worst, checked = max(worst, found[0]), checked + found[1]
            assert checked >= 57 * 6
            assert worst < 1e-4

    def test_a_device_whose_crowds_were_joined_is_collected_once_closed(self, tmp_path):
        """The joined skeleton holds the device; kept by a table keyed on the device, it would keep it, and its driver memory, for good."""
        import gc
        import weakref

        from OpenGLContext.character import webgpuskeleton

        crowds, models = self.crowds(tmp_path)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            with webgpuskeleton.dispatch_batch(context):
                for crowd in crowds:
                    crowd.update(0.0, mode=context, bounds=False)
            assert webgpuskeleton.joined_skeletons(context.windowsystem.device)
            gone = weakref.ref(context.windowsystem.device)
        del crowds, crowd, models, context
        gc.collect()
        assert gone() is None

    def test_the_joined_tables_are_kept_while_the_skeletons_and_their_descriptions_are(self, tmp_path):
        from OpenGLContext.character import webgpuskeleton

        crowds, models = self.crowds(tmp_path)
        with scene_context(scene_of(models), size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(3):
                with webgpuskeleton.dispatch_batch(context):
                    for crowd in crowds:
                        crowd.update(0.0, mode=context, bounds=False)
            skeletons = [crowd._skeleton for crowd in crowds]  # noqa: SLF001 Crowd offers no public view of its compute skeleton
            merged = next(iter(webgpuskeleton.joined_skeletons(context.windowsystem.device).values()))
            uploads = []
            real = merged.skeleton._upload
            merged.skeleton._upload = lambda name, data: uploads.append(name) or real(name, data)
            assert merged.holding(skeletons) and not uploads
            assert merged.holding(skeletons[::-1]) and not uploads, 'the same skeletons in another order'
            assert merged.holding(skeletons[:1]) and not uploads, 'a frame that poses one of the crowds joins nothing'
            skeletons[0]._upload('rest', skeletons[0].host['rest'])                  # described again
            assert merged.holding(skeletons[1:]) and not uploads, 'a frame that does not pose it asks nothing of it'
            assert merged.holding(skeletons[:1]) and uploads, 'a skeleton held is joined again where it was described again'
            uploads.clear()
            assert merged.holding(skeletons) and not uploads
            skeletons[1].ok = False                                                   # released
            assert merged.holding(skeletons[:1]) and uploads
            assert [ref() for ref, _described in merged.sources] == skeletons[:1]
