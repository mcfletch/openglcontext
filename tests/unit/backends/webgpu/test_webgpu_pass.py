"""What the WebGPU pass does with a scene frame by frame."""

import logging

import numpy as np
import pytest

from OpenGLContext.passes.device.shapestatics import DeviceStatics  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes
from vrml import node
from vrml.vrml97 import nodetypes
from OpenGLContext.testing.scenes import draw_scene, drawn_image, scene_context, settled_image
from tests.helpers import scenes

pytestmark = pytest.mark.needs_api('webgpu')


def drawn(children, frames=2, **definition):
    definition = {'ibl': 'off', **definition}
    image = draw_scene(children, size=(48, 48), api='webgpu', frames=frames, **definition)
    return image


def test_an_empty_scene_is_the_clear_colour():
    assert not drawn([]).any()


def test_a_shape_with_no_geometry_draws_nothing():
    assert not drawn([scenes.sun(), basenodes.Shape()]).any()


class TestMeshes:
    def test_a_meshs_buffers_are_kept_while_its_geometry_is_unchanged(self):
        box = basenodes.Box(size=(2, 2, 2))
        with scene_context([scenes.sun(), scenes.lit(box)], size=(32, 32), api='webgpu') as context:
            drawn_image(context)
            held = context._devicePass.statics.meshes[box]
            drawn_image(context)
            assert context._devicePass.statics.meshes[box] is held

    def test_a_changed_geometry_is_uploaded_again_and_drawn_at_its_new_size(self):
        box = basenodes.Box(size=(1, 1, 1))
        with scene_context([scenes.sun(), scenes.lit(box)], size=(48, 48), api='webgpu') as context:
            small = drawn_image(context)
            held = context._devicePass.statics.meshes[box]
            box.size = (3, 3, 3)
            large = drawn_image(context)
            assert context._devicePass.statics.meshes[box] is not held
        assert int(large.any(axis=2).sum()) > 2 * int(small.any(axis=2).sum())

    def test_a_changed_texture_is_uploaded_again(self):
        texture = basenodes.PixelTexture(image=[1, 1, 3, 0xFF0000])
        appearance = basenodes.Appearance(material=basenodes.Material(), texture=texture)
        shape = basenodes.Shape(appearance=appearance, geometry=basenodes.Box(size=(3, 3, 3)))
        with scene_context([scenes.sun(), shape], size=(48, 48), api='webgpu') as context:
            red = drawn_image(context)
            texture.image = [1, 1, 3, 0x0000FF]
            blue = drawn_image(context)
        centre = (24, 24)
        assert red[centre][0] > red[centre][2]
        assert blue[centre][2] > blue[centre][0]


class Unmeshed(nodetypes.Geometry, node.Node):
    """A geometry that draws itself and has neither triangles, lines nor points to give"""

    PROTO = 'Unmeshed'


class TestWhatItCannotDraw:
    def test_a_geometry_of_no_triangles_is_skipped_without_an_error_and_what_else_is_there_is_drawn(self, caplog):
        unmeshed = basenodes.Shape(geometry=Unmeshed())
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            image = drawn([scenes.sun(), unmeshed, scenes.lit(basenodes.Sphere(radius=1.8))], frames=3)
        assert image.any()
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
        said = [r for r in caplog.records if 'Unmeshed' in r.getMessage()]
        assert len(said) == 1, 'said once, not every frame'

    def test_wide_lines_are_drawn_one_pixel_and_said_once(self, caplog):
        lines = scenes.solid_lines()[0]
        lines.appearance.lineProperties = basenodes.LineProperties(
            applied=True, linewidthScaleFactor=4.0)
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            image = drawn([lines], frames=3)
        assert image.any()
        said = [r for r in caplog.records if 'line width' in r.getMessage()]
        assert len(said) == 1

    def test_a_full_probe_is_built_once_and_lights_the_scene_it_is_asked_for(self, caplog):
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            with scene_context(scenes.probe_of_the_studio_and_a_sun(), size=(48, 48), api='webgpu',
                               ibl='full') as context:
                first = settled_image(context)
                held = context._devicePass.environment.probe
                second = drawn_image(context)
                assert context._devicePass.environment.probe is held and held is not None
        assert (first == second).all()
        assert not [r for r in caplog.records if 'prefiltered' in r.getMessage()]
        with scene_context(scenes.probe_of_the_studio_and_a_sun(), size=(48, 48), api='webgpu', ibl='off') as context:
            unlit = settled_image(context)
        assert np.abs(first.astype(int) - unlit.astype(int)).max() > 20

    def test_the_analytic_sky_lights_a_sphere_and_is_not_said_to_be_missing(self, caplog):
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            sky = drawn(scenes.sphere(), ibl='analytic')
        plain = drawn(scenes.sphere())
        assert np.abs(sky.astype(int) - plain.astype(int)).max() > 20
        assert not [r for r in caplog.records if 'prefiltered' in r.getMessage()]

    def test_the_default_environment_on_a_software_adapter_is_the_analytic_sky(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_WEBGPU_ADAPTER', raising=False)
        auto = drawn(scenes.sphere(), ibl='auto', webgpuAdapter='software')
        assert (auto == drawn(scenes.sphere(), ibl='analytic', webgpuAdapter='software')).all()

    def test_the_default_environment_on_a_hardware_adapter_is_the_probe(self):
        with scene_context(scenes.probe_of_the_studio(), size=(48, 48), api='webgpu', ibl='auto',
                           environment={'OPENGLCONTEXT_IBL': 'auto'}) as context:
            device = context.windowsystem.device
            device.software, device.description = False, 'AMD Radeon 8060S (IntegratedGPU, Vulkan)'
            drawn_image(context)
            assert 'probe' in context._devicePass.report().stages

    def test_a_panorama_that_changes_builds_the_probe_again(self):
        from OpenGLContext.passes import ibl

        try:
            with scene_context(scenes.probe_of_the_studio(), size=(48, 48), api='webgpu', ibl='full') as context:
                studio = drawn_image(context)
                held = context._devicePass.environment.probe
                assert held.studio
                ibl.set_equirect_env(scenes.panorama(16, 32))
                for _ in range(40):
                    lit = drawn_image(context)
                    if context._devicePass.environment.probe is not held:
                        break
                assert context._devicePass.environment.probe is not held
                assert not context._devicePass.environment.probe.studio
        finally:
            ibl.set_equirect_env(None)
        assert np.abs(studio.astype(int) - lit.astype(int)).max() > 20

    def test_the_previous_probe_lights_the_frames_a_new_one_is_drawn_over(self):
        from OpenGLContext.passes import ibl
        from OpenGLContext.passes.device import environmentstage

        try:
            with scene_context(scenes.probe_of_the_studio(), size=(48, 48), api='webgpu', ibl='full') as context:
                drawn_image(context)
                held = context._devicePass.environment.probe
                ibl.set_equirect_env(scenes.panorama(16, 32))
                drawn_image(context)
                building = context._devicePass.environment.probe_build
                assert building is not None and context._devicePass.environment.probe is held
                assert building.passes > environmentstage.PROBE_STEP_PASSES
                frames = 1
                while context._devicePass.environment.probe_build is not None:
                    drawn_image(context)
                    frames += 1
                    assert frames <= building.passes
                assert frames == -(-building.passes // environmentstage.PROBE_STEP_PASSES)
                assert context._devicePass.environment.probe is not held
        finally:
            ibl.set_equirect_env(None)

    def test_an_edited_light_is_drawn_in_the_frame_that_asks_for_it(self):
        light = scenes.image_light()
        with scene_context(scenes.probe_spheres(light), size=(48, 48), api='webgpu', ibl='full') as context:
            drawn_image(context)
            light.intensity = 2.0
            drawn_image(context)
            assert context._devicePass.environment.probe.source.data is light
            assert context._devicePass.environment.probe_build is None

    def test_the_first_probe_is_finished_in_the_frame_that_asks_for_it(self):
        with scene_context(scenes.probe_of_the_studio(), size=(48, 48), api='webgpu', ibl='full') as context:
            drawn_image(context)
            assert 'probe' in context._devicePass.report().stages and context._devicePass.environment.probe_build is None

    def test_an_image_light_that_is_edited_builds_the_probe_again(self):
        light = scenes.image_light()
        with scene_context(scenes.probe_spheres(light), size=(48, 48), api='webgpu', ibl='full') as context:
            before = drawn_image(context)
            held = context._devicePass.environment.probe
            light.intensity = 2.0
            after = drawn_image(context)
            assert context._devicePass.environment.probe is not held
        assert np.abs(before.astype(int) - after.astype(int)).max() > 20

    @pytest.mark.tolerates_failures
    def test_a_probe_that_cannot_be_built_is_logged_once_and_the_analytic_sky_stands_in(self, monkeypatch, caplog):
        from OpenGLContext.passes.device import environmentprobe

        def refuse(device, source, layers):
            raise RuntimeError('no probe today')

        monkeypatch.setattr(environmentprobe, 'ProbeBuild', refuse)
        with caplog.at_level(logging.ERROR, logger='OpenGLContext'):
            failed = drawn(scenes.probe_of_the_studio_and_a_sun(), frames=3, ibl='full')
        assert len([r for r in caplog.records if 'probe could not be built' in r.getMessage()]) == 1
        monkeypatch.undo()
        assert (failed == drawn(scenes.probe_of_the_studio_and_a_sun(), frames=3, ibl='analytic')).all()


class TestGlass:
    """Transmissive draws: the mode chosen, the backdrop made, and what is drawn without one."""

    def glass_scene(self, **fields):
        return [*scenes.stripes(), scenes.glass(**fields)]

    def test_a_software_adapter_blends_glass_by_default(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_WEBGPU_ADAPTER', raising=False)
        with scene_context(self.glass_scene(), size=(48, 48), api='webgpu', ibl='off', webgpuAdapter='software') as context:
            drawn_image(context)
            assert context._devicePass.statics.transmission_mode() == 'blend'
            assert 'backdrop' not in context._devicePass.report().stages

    def test_a_hardware_adapter_refracts_glass_by_default(self):
        with scene_context(self.glass_scene(), size=(48, 48), api='webgpu', ibl='off') as context:
            device = context.windowsystem.device
            device.software, device.description = False, 'AMD Radeon 8060S (IntegratedGPU, Vulkan)'
            drawn_image(context)
            assert context._devicePass.statics.transmission_mode() == 'full'
            assert 'backdrop' in context._devicePass.report().stages

    def test_the_backdrop_is_kept_while_the_target_is_the_same_size(self):
        with scene_context(self.glass_scene(), size=(48, 48), api='webgpu', ibl='off', transmission='full') as context:
            drawn_image(context)
            held = context._devicePass._backdrop
            assert held is not None and held.size == (48, 48)
            drawn_image(context)
            assert context._devicePass._backdrop is held

    def test_a_frame_with_no_glass_makes_no_backdrop(self):
        with scene_context(scenes.box(), size=(48, 48), api='webgpu', ibl='off', transmission='full') as context:
            drawn_image(context)
            assert 'backdrop' not in context._devicePass.report().stages

    def test_glass_that_blends_by_its_alpha_mode_is_not_refracted(self):
        shape = scenes.glass()
        appearance = shape.children[0].appearance
        appearance.alphaMode = 'BLEND'
        with scene_context([*scenes.stripes(), shape], size=(48, 48), api='webgpu', ibl='off',
                           transmission='full') as context:
            drawn_image(context)
            assert 'backdrop' not in context._devicePass.report().stages

    def test_glass_refracts_what_is_behind_it_in_full_and_is_solid_when_off(self):
        full = drawn(self.glass_scene(), transmission='full')
        solid = drawn(self.glass_scene(), transmission='off')
        assert np.abs(full.astype(int) - solid.astype(int)).max() > 40

    def test_glass_is_drawn_after_the_opaque_draws_whatever_the_order_of_the_scene(self):
        front, behind = self.glass_scene(), [scenes.glass(), *scenes.stripes()]
        assert (drawn(front, transmission='full') == drawn(behind, transmission='full')).all()

    def test_a_changed_transmission_is_drawn_at_its_new_factor(self):
        shape = scenes.glass(transmission=1.0)
        material = shape.children[0].appearance.material
        with scene_context([*scenes.stripes(), shape], size=(48, 48), api='webgpu', ibl='off',
                           transmission='full') as context:
            clear = drawn_image(context).astype(int)
            material.transmission = 0.2
            dim = drawn_image(context).astype(int)
        assert np.abs(clear - dim).max() > 40


@pytest.mark.tolerates_failures
def test_a_shape_that_fails_is_logged_and_the_rest_of_the_frame_is_drawn(monkeypatch, caplog):
    from OpenGLContext.passes.device import devicepass

    real = DeviceStatics.build_static
    broken = basenodes.Box(size=(9, 9, 9))

    def sometimes(self, device, shape):
        if shape.geometry is broken:
            raise RuntimeError('this shape cannot be prepared')
        return real(self, device, shape)

    monkeypatch.setattr(DeviceStatics, 'build_static', sometimes)
    with caplog.at_level(logging.ERROR, logger='OpenGLContext'):
        image = drawn([scenes.sun(), scenes.lit(broken), scenes.lit(basenodes.Sphere(radius=1.8))])
    assert image.any()
    assert any('could not be prepared' in r.getMessage() for r in caplog.records)


def test_a_context_given_a_new_device_starts_its_resources_again():
    with scene_context(scenes.box(), size=(32, 32), api='webgpu') as context:
        drawn_image(context)
        pass_ = context._devicePass
        first_pipelines = dict(pass_.recorder.made)
        assert first_pipelines
        pass_._forget(object())
        assert pass_.recorder.made == {} and pass_.report().meshes == 0
        assert pass_.recorder.made is not first_pipelines


def test_the_gl_context_is_never_needed():
    from OpenGL import platform

    with scene_context(scenes.box(), size=(32, 32), api='webgpu') as context:
        drawn_image(context)
        assert not platform.PLATFORM.GetCurrentContext()
        assert np.asarray(context.windowsystem.readFrame()).any()


class TestWhatIsKeptBetweenFrames:
    """A shape's static state is made again when a field it was made from is set, and not otherwise."""

    def count_builds(self, monkeypatch):
        from OpenGLContext.passes.device import devicepass

        made = []
        real = DeviceStatics.build_static

        def counting(self, device, shape):
            made.append(shape)
            return real(self, device, shape)

        monkeypatch.setattr(DeviceStatics, 'build_static', counting)
        return made

    def sphere(self):
        material = basenodes.Material(diffuseColor=(0.8, 0.1, 0.1))
        geometry = basenodes.Sphere(radius=1.0)
        shape = basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=geometry)
        return shape, material, geometry

    def test_a_still_scene_makes_each_shape_once(self, monkeypatch):
        made = self.count_builds(monkeypatch)
        shape, _material, _geometry = self.sphere()
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            for _ in range(5):
                drawn_image(context)
        assert made.count(shape) == 1

    @pytest.mark.parametrize('edit', [
        lambda shape, material, geometry: setattr(material, 'diffuseColor', (0.1, 0.9, 0.1)),
        lambda shape, material, geometry: setattr(material, 'transparency', 0.5),
        lambda shape, material, geometry: setattr(geometry, 'radius', 0.4),
        lambda shape, material, geometry: setattr(shape, 'appearance', basenodes.Appearance(
            material=basenodes.Material(diffuseColor=(0.1, 0.1, 0.9)))),
    ], ids=['colour', 'transparency', 'radius', 'appearance'])
    def test_setting_a_field_the_shape_was_made_from_changes_the_picture(self, edit):
        shape, material, geometry = self.sphere()
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            drawn_image(context)
            edit(shape, material, geometry)
            after = drawn_image(context).astype(int)
        assert np.abs(before - after).max() > 20

    def test_a_texture_that_loads_later_is_drawn_once_it_has(self):
        texture = basenodes.PixelTexture()
        shape = basenodes.Shape(
            appearance=basenodes.Appearance(material=basenodes.Material(), texture=texture),
            geometry=basenodes.Box(size=(2, 2, 2)))
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            texture.image = [2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00]
            after = drawn_image(context).astype(int)
        assert np.abs(before - after).max() > 50


@pytest.mark.usefixtures('built_at_once')
class TestMaterialMaps:
    """The maps of a material are read, kept between frames, and drawn again when an input of theirs is set."""

    def test_each_map_changes_the_picture(self):
        plain = drawn(scenes.mapped_scene(metallic=0.5, roughness=0.5)).astype(int)
        for fields in ({'baseTexture': scenes.weave()}, {'metallicRoughnessTexture': scenes.roughness_and_metal()},
                       {'normalTexture': scenes.bumps()},
                       {'emissiveTexture': scenes.glow_map(), 'emissiveColor': (1.0, 1.0, 1.0)}):
            mapped = drawn(scenes.mapped_scene(metallic=0.5, roughness=0.5, **fields)).astype(int)
            assert np.abs(plain - mapped).max() > 20, sorted(fields)

    def test_the_occlusion_map_darkens_the_ambient_light_only(self):
        fields = {'occlusionTexture': scenes.shade_map(), 'occlusionStrength': 1.0}
        lit = drawn(scenes.mapped_scene(**fields), ibl='analytic').astype(int)
        flat = drawn(scenes.mapped_scene(), ibl='analytic').astype(int)
        assert np.abs(lit - flat).max() > 5
        direct = drawn(scenes.mapped_scene(**fields), ibl='off').astype(int)
        assert np.abs(direct - drawn(scenes.mapped_scene(), ibl='off').astype(int)).max() == 0, (
            'a lamp\'s light is not scaled by occlusion')

    def test_a_maps_texels_set_later_are_drawn(self):
        glow = scenes.glow_map()
        shape = scenes.mapped(emissiveTexture=glow, emissiveColor=(1.0, 1.0, 1.0))
        with scene_context([scenes.sun(), shape], size=(48, 48), api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            glow.image = scenes.picture_texture(np.zeros((16, 16, 3), np.uint8)).image
            after = drawn_image(context).astype(int)
        assert np.abs(before - after).max() > 50

    @pytest.mark.parametrize('edit', [
        lambda transform, material: setattr(transform, 'scale', (4.0, 4.0)),
        lambda transform, material: setattr(transform, 'rotation', 1.0),
        lambda transform, material: setattr(material, 'baseTextureMapping', 'TEXCOORD_1'),
        lambda transform, material: setattr(material, 'baseTexture', scenes.noise_map(16)),
    ], ids=['scale', 'rotation', 'mapping label', 'texture'])
    def test_setting_a_field_the_mapping_was_read_from_changes_the_picture(self, edit):
        transform = basenodes.TextureTransform(scale=(1.0, 1.0))
        shape = scenes.mapped(appearance_fields={'textureTransform': transform}, baseTexture=scenes.weave())
        material = shape.appearance.material
        with scene_context([scenes.sun(), shape], size=(48, 48), api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            drawn_image(context)
            edit(transform, material)
            after = drawn_image(context).astype(int)
        assert np.abs(before - after).max() > 20

    def test_a_still_scene_uploads_its_textures_once(self):
        shape = scenes.mapped(baseTexture=scenes.weave(), normalTexture=scenes.bumps())
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            held = {node: entry[2] for node, entry in context._devicePass.textures.uploads.items()}
            assert len(held) == 2
            for _ in range(3):
                drawn_image(context)
            assert {node: entry[2] for node, entry in context._devicePass.textures.uploads.items()} == held

    def test_shapes_that_read_the_same_textures_share_their_bind_resources(self):
        base, normal = scenes.weave(), scenes.bumps()
        first = scenes.mapped(baseTexture=base, normalTexture=normal)
        second = scenes.mapped(basenodes.Box(size=(1, 1, 1)), baseTexture=base, normalTexture=normal)
        third = scenes.mapped(baseTexture=scenes.weave())
        with scene_context([scenes.sun(), first, second, third], size=(32, 32), api='webgpu',
                           ibl='off') as context:
            drawn_image(context)
            statics = [context.cache.getData(shape, 'webgpu.shape') for shape in (first, second, third)]
        assert statics[0].resources is statics[1].resources
        assert statics[0].resources is not statics[2].resources

    def test_only_a_shape_that_needs_tangents_or_a_second_coordinate_set_has_them_uploaded(self):
        flat = scenes.mapped(baseTexture=scenes.weave())
        bumped = scenes.mapped(basenodes.Box(size=(2, 2, 2)), normalTexture=scenes.bumps())
        with scene_context([scenes.sun(), flat, bumped], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            meshes = context._devicePass.statics.meshes
            assert meshes[flat.geometry]._extras is None
            assert meshes[bumped.geometry]._extras is not None

    def test_a_texture_with_no_pixels_yet_is_left_out_as_gl_leaves_it_out(self):
        loading = basenodes.ImageTexture()
        shape = scenes.mapped(normalTexture=loading, baseTexture=scenes.weave())
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            image = drawn_image(context)
            static = context.cache.getData(shape, 'webgpu.shape')
        assert image.any()
        assert not static.extras

    def test_the_second_texture_coordinate_set_is_read_where_a_label_names_it(self):
        first = drawn(scenes.second_coordinate_set()).astype(int)
        shape = scenes.second_coordinate_set()[1]
        shape.appearance.material.baseTextureMapping = ''
        unlabelled = drawn([scenes.sun(), shape]).astype(int)
        assert np.abs(first - unlabelled).max() > 20


class TestInstancing:
    """Shapes that draw alike are one instanced draw, and the picture is the one their separate draws make."""

    def drawn_stats(self, children, **definition):
        definition = {'ibl': 'off', **definition}
        with scene_context(children, size=(48, 48), api='webgpu', **definition) as context:
            # A frame has a slice of time to prepare shapes in, so a busy machine takes several to have them all.
            image = settled_image(context)
            scenes.shadows_every_frame(context)
            drawn_image(context)
            stats = context._devicePass.stats
            counts = list(context._devicePass.layer_draw_counts)
            return image, stats, counts

    def test_twelve_spheres_of_one_radius_are_one_draw(self):
        _image, stats, _counts = self.drawn_stats(scenes.sphere_field())
        assert (stats.shapes, stats.draws, stats.instanceGroups, stats.instances) == (12, 1, 1, 12)

    def test_the_instanced_picture_is_the_separate_draws_picture(self):
        grouped, _stats, _counts = self.drawn_stats(scenes.sphere_field())
        apart, stats, _counts = self.drawn_stats(scenes.sphere_field(), instancing=False)
        assert stats.draws == 12 and stats.instanceGroups == 0
        assert np.abs(grouped.astype(int) - apart.astype(int)).max() <= 1

    def test_fewer_than_the_minimum_draw_singly(self):
        _image, stats, _counts = self.drawn_stats(scenes.sphere_field()[:4])
        assert (stats.shapes, stats.draws, stats.instanceGroups) == (3, 3, 0)

    def test_shapes_of_different_radii_are_different_groups(self):
        def radius(index):
            return scenes.lit(basenodes.Sphere(radius=0.4 if index % 2 else 0.6), scenes.tint(index, 8))

        _image, stats, _counts = self.drawn_stats([scenes.sun()] + scenes.ring(8, 2.4, radius))
        assert (stats.draws, stats.instanceGroups, stats.instances) == (2, 2, 8)

    def test_shapes_of_two_textures_are_two_groups(self):
        first, second = scenes.weave(), scenes.bumps()
        boxes = scenes.ring(8, 2.4, lambda i: scenes.mapped(
            basenodes.Box(size=(0.8, 0.8, 0.8)), baseTexture=first if i % 2 else second))
        _image, stats, _counts = self.drawn_stats([scenes.sun()] + boxes)
        assert (stats.draws, stats.instanceGroups) == (2, 2)

    def test_a_blended_shape_is_drawn_by_itself(self):
        _image, stats, _counts = self.drawn_stats(scenes.spheres_among_glass())
        assert (stats.shapes, stats.draws, stats.instanceGroups, stats.transparent) == (7, 2, 1, 1)

    def test_mirrored_shapes_are_apart_from_the_others(self):
        _image, stats, _counts = self.drawn_stats(scenes.mirrored_boxes())
        assert (stats.draws, stats.instanceGroups) == (2, 2)

    def test_a_shape_of_placements_is_a_draw_of_them_all_and_an_empty_one_draws_nothing(self):
        _image, stats, _counts = self.drawn_stats(scenes.placed_shape())
        assert (stats.draws, stats.instanceGroups, stats.instances) == (1, 1, 6)

    def test_a_shape_of_two_placements_is_still_a_draw_of_both(self):
        import numpy as np

        from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices

        shape = InstancedShape(
            geometry=basenodes.Box(size=(1, 1, 1)),
            placements=placement_matrices(translations=np.array([(-1.5, 0, 0), (1.5, 0, 0)], 'f')))
        image, stats, _counts = self.drawn_stats([scenes.sun(), shape])
        assert (stats.draws, stats.instances) == (1, 2)
        assert image[:, :22].any() and image[:, 26:].any() and not image[:, 23:25].any()

    def test_shapes_with_equal_geometry_share_one_mesh_on_the_device(self):
        field = scenes.sphere_field()
        shapes = [placed.children[0] for placed in field[1:]]
        with scene_context(field, size=(32, 32), api='webgpu', ibl='off') as context:
            settled_image(context)
            meshes = {id(context._devicePass.statics.meshes[shape.geometry]) for shape in shapes}
        assert len(meshes) == 1

    def test_a_geometry_changed_after_sharing_a_mesh_has_a_mesh_of_its_own(self):
        field = scenes.sphere_field()
        shapes = [placed.children[0] for placed in field[1:]]
        with scene_context(field, size=(32, 32), api='webgpu', ibl='off') as context:
            settled_image(context)
            shapes[0].geometry.radius = 1.2
            settled_image(context)
            held = context._devicePass.statics.meshes
            assert held[shapes[0].geometry] is not held[shapes[1].geometry]
            assert held[shapes[1].geometry] is held[shapes[2].geometry]
            assert context._devicePass.stats.instanceGroups == 1

    def test_each_shadow_map_draws_its_casters_instanced(self):
        _image, stats, counts = self.drawn_stats(scenes.sphere_shadows_of_a_sun())
        assert counts and all(count == 2 for count in counts), 'the floor, and the eight spheres'
        assert stats.draws == 2

    def test_a_shadow_map_draws_casters_singly_where_instancing_is_off(self):
        _image, _stats, counts = self.drawn_stats(scenes.sphere_shadows_of_a_sun(), instancing=False)
        assert counts and all(count == 9 for count in counts)

    def test_a_still_scene_creates_no_buffers_after_its_first_frame(self, monkeypatch):
        from OpenGLContext.backends.webgpu import device as webgpudevice

        with scene_context(scenes.sphere_field(), size=(32, 32), api='webgpu', ibl='off') as context:
            # The buffers grow with the shapes, which a busy machine prepares over several frames.
            settled_image(context)
            made = []
            real = webgpudevice.WebGPUDevice.create_buffer

            def counting(self, *args, **kwargs):
                made.append(args)
                return real(self, *args, **kwargs)

            monkeypatch.setattr(webgpudevice.WebGPUDevice, 'create_buffer', counting)
            for _ in range(3):
                drawn_image(context)
        assert not made

    def test_groups_past_the_storage_binding_are_drawn_singly(self, monkeypatch):
        with scene_context(scenes.sphere_field(), size=(32, 32), api='webgpu', ibl='off') as context:
            from OpenGLContext.passes.device import framescene  # noqa: PLC0415 kept with its use

            monkeypatch.setattr(context.windowsystem.device, 'storage_limit', 5 * framescene.OBJECT_BYTES)
            settled_image(context)
            stats = context._devicePass.stats
        assert (stats.draws, stats.instanceGroups) == (12, 0)


class TestBackgrounds:
    """Image sides, panoramas and transparency: what a frame holds, kept between frames and drawn again when it changes."""

    @pytest.fixture(autouse=True)
    def no_environment_is_left_registered(self):
        from OpenGLContext.passes import ibl

        yield
        ibl.set_equirect_env(None)

    def frame(self, children, frames=2, **definition):
        definition = {'ibl': 'off', **definition}
        with scene_context(children, size=(48, 48), api='webgpu', **definition) as context:
            for _ in range(frames):
                image = drawn_image(context)
            device = context.windowsystem.device
            return image.astype(int), device.read_texture(context.windowsystem.color).astype(int)

    def test_a_sides_image_is_drawn_where_the_side_is_seen(self):
        face, _rgba = self.frame([scenes.looking_about(), scenes.cube_background(('front',))])
        nothing, _rgba = self.frame([scenes.looking_about(), scenes.cube_background(())])
        assert not nothing.any()
        assert face.any()

    def test_every_side_is_drawn_from_the_view_that_sees_it(self):
        looks = {'front': (0, 0, 1, 0), 'back': (0, 1, 0, 3.14159), 'left': (0, 1, 0, 1.5708),
                 'right': (0, 1, 0, -1.5708), 'top': (1, 0, 0, 1.5708), 'bottom': (1, 0, 0, -1.5708)}
        for side, orientation in looks.items():
            view = basenodes.Viewpoint(position=(0, 0, 0), orientation=orientation, fieldOfView=0.8)
            seen, _rgba = self.frame([view, scenes.cube_background((side,))], frames=1)
            others = [name for name in scenes.SIDES if name != side]
            hidden, _rgba = self.frame([view, scenes.cube_background(others)], frames=1)
            assert seen.any() and not hidden.any(), side

    def test_a_side_whose_image_loads_later_is_drawn_once_it_has(self):
        background = scenes.cube_background(())
        view = basenodes.Viewpoint(position=(0, 0, 0), fieldOfView=0.8)
        with scene_context([view, background], size=(32, 32), api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            background.front.setImage(scenes.side_picture(4))
            after = drawn_image(context).astype(int)
        assert not before.any() and after.any()

    def test_a_still_background_uploads_its_images_once(self, monkeypatch):
        from OpenGLContext.backends.webgpu import device as webgpudevice

        with scene_context([scenes.looking_about(), scenes.cube_background()], size=(32, 32), api='webgpu',
                           ibl='off') as context:
            drawn_image(context)
            made = []
            real = webgpudevice.WebGPUDevice.create_texture

            def counting(self, *args, **kwargs):
                made.append(args)
                return real(self, *args, **kwargs)

            monkeypatch.setattr(webgpudevice.WebGPUDevice, 'create_texture', counting)
            for _ in range(3):
                drawn_image(context)
        assert not made

    def test_the_sides_are_drawn_over_the_sky_and_a_transparent_part_shows_it(self):
        view = basenodes.Viewpoint(position=(0, 0, 0), fieldOfView=0.8)
        sky = {'skyColor': [(0.0, 1.0, 0.0)]}
        opaque = self.frame([view, scenes.cube_background(('front',), **sky)], frames=1)[0]
        see_through = self.frame([view, scenes.cube_background(('front',), alpha=True, **sky)], frames=1)[0]
        assert see_through[:, 40:, 1].mean() > opaque[:, 40:, 1].mean() + 20, 'the sky shows through the clear half'

    def test_a_texture_background_draws_the_sides_that_are_images(self):
        image, _rgba = self.frame(scenes.texture_background())
        assert image.any()

    def test_a_transparent_background_clears_to_transparent_black_and_blends_its_sky(self):
        _image, rgba = self.frame([basenodes.Background(skyColor=[(1.0, 1.0, 1.0)], transparency=0.5)])
        assert abs(int(rgba[24, 24, 3]) - 128) <= 1
        assert abs(int(rgba[24, 24, 0]) - 128) <= 2

    def test_a_background_that_is_clear_draws_nothing_and_leaves_the_target_transparent(self):
        _image, rgba = self.frame([basenodes.Background(skyColor=[(1.0, 1.0, 1.0)], transparency=1.0)])
        assert not rgba[..., :].any()

    def test_an_opaque_background_leaves_the_target_opaque(self):
        _image, rgba = self.frame([basenodes.Background(skyColor=[(1.0, 0.0, 0.0)])])
        assert (rgba[..., 3] == 255).all()

    def test_a_panorama_is_drawn_and_one_set_later_replaces_it(self):
        from OpenGLContext.scenegraph.hdrbackground import HDRBackground

        background = HDRBackground()
        view = basenodes.Viewpoint(position=(0, 0, 0), fieldOfView=1.0)
        with scene_context([view, background], size=(32, 32), api='webgpu', ibl='off') as context:
            none = drawn_image(context).astype(int)
            background.setImage(np.full((8, 16, 3), (1.0, 0.0, 0.0), np.float32))
            red = drawn_image(context).astype(int)
            background.setImage(np.full((8, 16, 3), (0.0, 0.0, 1.0), np.float32))
            blue = drawn_image(context).astype(int)
        assert not none.any()
        assert red[16, 16, 0] > 100 and red[16, 16, 2] < 20
        assert blue[16, 16, 2] > 100 and blue[16, 16, 0] < 20

    def test_the_panoramas_exposure_scales_it(self):
        from OpenGLContext.scenegraph.hdrbackground import HDRBackground

        background = HDRBackground(image=np.full((8, 16, 3), (0.2, 0.2, 0.2), np.float32), exposure=1.0)
        view = basenodes.Viewpoint(position=(0, 0, 0), fieldOfView=1.0)
        with scene_context([view, background], size=(32, 32), api='webgpu', ibl='off',
                           toneMapping='none') as context:
            dim = drawn_image(context).astype(int)
            background.exposure = 2.0
            bright = drawn_image(context).astype(int)
        # sRGB encoded: twice the radiance of 0.2 is 170 where 0.2 is 124
        assert abs(int(dim[16, 16, 0]) - 124) <= 1 and abs(int(bright[16, 16, 0]) - 170) <= 1

    def test_the_panorama_is_kept_between_frames(self, monkeypatch):
        from OpenGLContext.backends.webgpu import device as webgpudevice
        from OpenGLContext.scenegraph.hdrbackground import HDRBackground

        background = HDRBackground(image=scenes.panorama())
        with scene_context([scenes.looking_about(), background], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            made = []
            real = webgpudevice.WebGPUDevice.create_texture

            def counting(self, *args, **kwargs):
                made.append(args)
                return real(self, *args, **kwargs)

            monkeypatch.setattr(webgpudevice.WebGPUDevice, 'create_texture', counting)
            for _ in range(3):
                drawn_image(context)
        assert not made

    def test_a_prepared_panorama_is_not_converted_again_to_draw(self, monkeypatch):
        from OpenGLContext.passes.device import framescene
        from OpenGLContext.scenegraph.hdrbackground import HDRBackground

        image = HDRBackground.prepare(scenes.panorama())
        converted = []
        real = framescene.half_panorama

        def counting(radiance):
            converted.append(radiance)
            return real(radiance)

        monkeypatch.setattr(framescene, 'half_panorama', counting)
        background = HDRBackground(image=image)
        with scene_context([scenes.looking_about(), background], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
        assert not converted


class TestBloom:
    def test_a_sky_is_the_same_colour_with_bloom_on_as_off(self):
        scene = scenes.glowing_over_a_sky()[:1] + scenes.sphere()
        plain = drawn(scene).astype(int)
        bloomed = drawn(scene, bloom=True).astype(int)
        assert np.abs(plain - bloomed).max() <= 2

    @pytest.mark.parametrize('curve', ['none', 'aces_narkowicz', 'aces_hill', 'aces_hill_exposure_boost',
                                       'khr_pbr_neutral'])
    def test_a_scene_with_nothing_bright_is_the_same_under_each_curve(self, curve):
        plain = drawn(scenes.sphere(), toneMapping=curve).astype(int)
        bloomed = drawn(scenes.sphere(), toneMapping=curve, bloom=True).astype(int)
        assert np.abs(plain - bloomed).max() <= 2

    def test_a_glowing_sphere_lights_the_pixels_around_it(self):
        plain = drawn(scenes.glowing()).astype(int)
        bloomed = drawn(scenes.glowing(), bloom=True).astype(int)
        assert plain[2, 2].sum() == 0
        assert (bloomed.sum(axis=2) > plain.sum(axis=2) + 30).sum() > 100

    def test_the_bloom_targets_are_kept_between_frames(self):
        with scene_context(scenes.glowing(), size=(48, 48), api='webgpu', ibl='off', bloom=True) as context:
            drawn_image(context)
            first = context._devicePass.bloom.chain
            drawn_image(context)
            assert context._devicePass.bloom.chain is first


class TestShadowCasters:
    """Lines and points cast shadows as vertices; a Text does not."""

    def casters(self, children):
        from OpenGLContext.passes.renderpass import device_pass

        with scene_context(children, size=(32, 32), api='webgpu', ibl='off', shadowCascades=2) as context:
            drawn_image(context)
            scenes.shadows_every_frame(context)
            planned = device_pass(context).prepare(context)
            return [(d.kind, d.caster) for d in planned.draws if d.kind in ('mesh', 'line', 'point')], planned

    def test_a_line_and_a_point_set_are_casters_and_a_shape_that_opts_out_is_not(self):
        found, _planned = self.casters(scenes.SHADOW_STREAM_SCENES['the shadow of a line']())
        assert ('line', True) in found
        found, _planned = self.casters(scenes.SHADOW_STREAM_SCENES['the shadow of points']())
        assert ('point', True) in found
        found, _planned = self.casters(scenes.SHADOW_STREAM_SCENES['a line that casts no shadow']())
        assert ('line', False) in found

    def test_each_shadow_map_draws_the_vertices_of_a_line_through_a_pass_of_its_own(self):
        _found, planned = self.casters(scenes.SHADOW_STREAM_SCENES['the shadow of a line']())
        streams = [d for layer in planned.layer_draws for d in layer if d.stream]
        assert streams and all(d.stream == 'line' and d.kind == 'shadow' for d in streams)
        assert len(streams) == len(planned.layer_draws)

    def test_a_mesh_of_lines_has_the_corners_of_its_positions(self):
        found, planned = self.casters(scenes.SHADOW_STREAM_SCENES['the shadow of a line']())
        line = next(d for d in planned.draws if d.kind == 'line')
        low, high = line.mesh.corners().min(axis=0), line.mesh.corners().max(axis=0)
        assert low.tolist() == [-2.0, 0.0, -1.0] and high.tolist() == [2.0, 0.0, 1.0]


class TestTheBackgroundAsTheEnvironment:
    """A document's bound Background lights and is reflected by its scene, as in the GL pass."""

    def metal(self):
        return basenodes.Shape(
            geometry=basenodes.Sphere(radius=2.0),
            appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(
                baseColor=(1, 1, 1), metallic=1.0, roughness=0.2)))

    def centre(self, *children):
        return draw_scene(
            [basenodes.NavigationInfo(headlight=False), *children], size=(48, 48), api='webgpu', ibl='full', lighting='x3d', settle=True)[24, 24].astype(int)

    def test_a_metal_reflects_the_sky_of_a_background(self):
        red = self.centre(basenodes.Background(skyColor=[(1, 0, 0)]), self.metal())
        assert red[0] > 60 and red[0] > 2 * red[2]

    def test_a_metal_reflects_the_background_that_is_bound_now(self):
        sky = basenodes.Background(skyColor=[(1, 0, 0)])
        with scene_context([basenodes.NavigationInfo(headlight=False), sky, self.metal()], size=(48, 48), api='webgpu', ibl='full', lighting='x3d') as context:
            settled_image(context)
            sky.skyColor = [(0, 0, 1)]
            # A replaced panorama's probe is built a few passes a frame
            for _ in range(30):
                image = drawn_image(context)
            blue = image[24, 24].astype(int)
        assert blue[2] > 60 and blue[2] > 2 * blue[0]

    def test_a_capture_is_lit_by_the_probe_of_the_sky_it_shows(self):
        sky = basenodes.Background(skyColor=[(1, 0, 0)])
        with scene_context([basenodes.NavigationInfo(headlight=False), sky, self.metal()], size=(48, 48),
                           api='webgpu', ibl='full', lighting='x3d') as context:
            type(context).renderingForCapture = property(lambda _self: True)
            settled_image(context)
            sky.skyColor = [(0, 0, 1)]
            blue = drawn_image(context)[24, 24].astype(int)
        assert blue[2] > 60 and blue[2] > 2 * blue[0]


class TestATransformAsTheScene:
    """A context's scene may be a Transform, whose own transform places what it holds."""

    def covered(self, scene):
        with scene_context([], size=(48, 48), api='webgpu', ibl='off') as context:
            context.getSceneGraph = lambda: scene
            return int(drawn_image(context).any(axis=2).sum())

    def test_its_scale_applies(self):
        def held():
            return [scenes.sun(), scenes.lit(basenodes.Box(size=(3, 3, 3)))]

        whole = self.covered(basenodes.Transform(children=held()))
        halved = self.covered(basenodes.Transform(scale=(0.5, 0.5, 0.5), children=held()))
        assert 0 < halved < whole / 2


class TestAMeshThatMoves:
    """A simulation writes a mesh's vertices in place, relative to a point of its own."""

    QUAD = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], dtype=np.float32)

    def shape(self, **named):
        from OpenGLContext.scenegraph.pbrmesh import PBRMesh

        mesh = PBRMesh(positions=self.QUAD.copy(), normals=np.tile((0, 0, 1), (4, 1)).astype(np.float32),
                       indices=np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32), **named)
        return mesh, basenodes.Shape(geometry=mesh, appearance=basenodes.Appearance(
            material=basenodes.Material(emissiveColor=(1, 1, 1))))

    def columns(self, image):
        return np.flatnonzero(image.any(axis=2).any(axis=0))

    def test_it_is_drawn_at_the_point_its_vertices_are_relative_to(self):
        mesh, shape = self.shape()
        mesh.origin = np.array((2.0, 0.0, 0.0))
        columns = self.columns(drawn([shape]))
        assert len(columns) and columns.min() > 24

    def test_vertices_written_in_place_are_drawn_where_they_are_now(self):
        mesh, shape = self.shape()
        mesh.set_vertices(self.QUAD - (2, 0, 0))
        with scene_context([shape], size=(48, 48), api='webgpu', ibl='off') as context:
            left = self.columns(drawn_image(context))
            mesh.set_vertices(self.QUAD + (2, 0, 0))
            right = self.columns(drawn_image(context))
        assert left.max() < 24 < right.min()

    def test_the_point_they_are_relative_to_moves_with_them(self):
        mesh, shape = self.shape()
        mesh.set_vertices(self.QUAD, origin=(-2.0, 0.0, 0.0))
        with scene_context([shape], size=(48, 48), api='webgpu', ibl='off') as context:
            left = self.columns(drawn_image(context))
            mesh.set_vertices(self.QUAD, origin=(2.0, 0.0, 0.0))
            right = self.columns(drawn_image(context))
        assert left.max() < 24 < right.min()

    def test_a_set_of_double_precision_points_is_drawn_where_its_points_are(self):
        points = (self.QUAD + (2, 0, 0)).astype(np.float64)
        geometry = basenodes.TriangleSet(coord=basenodes.CoordinateDouble(point=points[[0, 1, 2, 0, 2, 3]]))
        assert geometry.meshOrigin() is not None
        columns = self.columns(drawn([basenodes.Shape(geometry=geometry, appearance=basenodes.Appearance(
            material=basenodes.Material(emissiveColor=(1, 1, 1))))]))
        assert len(columns) and columns.min() > 24
