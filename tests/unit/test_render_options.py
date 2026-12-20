"""Rendering features declared on the ContextDefinition rather than hidden.

Each of these was an environment variable read deep inside a pass, which meant
it could only be set before the process started and could not be shown to a
player at all.  They are now fields, with the environment variable as the
field's *default*, so a settings screen can offer them and a script can still
pin one from the shell.
"""


import pathlib
import re

from vrml import protofunctions

from OpenGLContext import renderoptions
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import bloom, flatcore, ibl
from OpenGLContext.passes.flatcore import FlatPass
from OpenGLContext.passes.flateffects import _FlatEffectsMixin as FlatEffectsMixin
from OpenGLContext.passes.pbrpass import PBRPass
from OpenGLContext.passes.shadowpool import _CascadeControllerMixin
from OpenGLContext.scenegraph import tessellationlod


class FakeContext:
    def __init__(self, definition):
        self.contextDefinition = definition


class FakePass:
    def __init__(self, definition):
        self.context = FakeContext(definition)


class TestLookup:
    def test_a_pass_finds_the_definition_through_its_context(self):
        definition = ContextDefinition()
        assert renderoptions.definition(FakePass(definition)) is definition

    def test_a_context_offers_its_own_definition(self):
        definition = ContextDefinition()
        assert renderoptions.definition(FakeContext(definition)) is definition

    def test_something_with_no_definition_gives_none(self):
        assert renderoptions.definition(object()) is None

    def test_a_missing_definition_falls_back_to_the_default(self):
        assert renderoptions.flag(object(), 'shadows', False) is False
        assert renderoptions.flag(object(), 'shadows', True) is True

    def test_a_flag_reads_the_field(self):
        definition = ContextDefinition(shadows=False)
        assert renderoptions.flag(FakePass(definition), 'shadows', True) is False

    def test_a_choice_reads_the_field(self):
        definition = ContextDefinition(ibl='analytic')
        assert renderoptions.choice(FakePass(definition), 'ibl', 'auto') == 'analytic'

    def test_auto_leaves_the_decision_to_the_engine(self):
        assert renderoptions.choice(FakePass(ContextDefinition()), 'ibl',
                                    'auto') == 'auto'

    def test_a_number_reads_the_field(self):
        definition = ContextDefinition(maximumLights=2)
        assert renderoptions.number(FakePass(definition), 'maximumLights', 8) == 2

    def test_an_unknown_name_falls_back(self):
        definition = ContextDefinition()
        assert renderoptions.flag(FakePass(definition), 'nosuch', True) is True

    def test_an_attribute_that_is_not_a_field_is_not_an_option(self):
        definition = ContextDefinition()
        definition.nosuch = False
        assert renderoptions.flag(FakePass(definition), 'nosuch', True) is True


class TestDefaults:
    def test_shadows_are_on_by_default(self):
        assert ContextDefinition().shadows

    def test_the_environment_still_sets_the_default(self, monkeypatch):
        # No reload: a field default is a callable the field runs the first
        # time each definition is asked for it, so a variable set now reaches
        # a definition made now.  Reloading the module would build a second
        # ContextDefinition class, and anything holding the first -- another
        # test module's import, a class that declares a definition -- would go
        # on using a class this one's isinstance checks no longer recognise.
        monkeypatch.setenv('OPENGLCONTEXT_SHADOWS', '0')
        assert not ContextDefinition().shadows

    def test_every_declared_render_option_has_a_field(self):
        definition = ContextDefinition()
        for name in ('shadows', 'shadowsSoft', 'shadowCascades', 'maximumLights',
                     'bloom', 'ibl', 'iblIntensity', 'transmission',
                     'instancing', 'tessellationLOD', 'vsync'):
            assert hasattr(definition, name), name

    def test_the_choices_are_declared_for_the_settings_screen(self):
        assert 'analytic' in renderoptions.CHOICES['ibl']
        assert 'blend' in renderoptions.CHOICES['transmission']
        assert renderoptions.CHOICES['ibl'][0] == 'auto'


class TestPassesHonourTheFields:
    def test_a_pass_reads_shadows_from_the_definition(self):
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition(shadows=False))
        assert not render.use_shadows

    def test_an_explicit_assignment_still_wins(self):
        """A test or a demo that turns shadows off on one pass keeps working."""
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition(shadows=True))
        render.use_shadows = False
        assert not render.use_shadows

    def test_the_environment_settles_the_default_once_per_pass(self, monkeypatch):
        """A start-up switch, not a per-frame one.

        Something else editing ``os.environ`` mid-session -- another test
        module, a demo staging its next model -- must not silently flip a live
        pass; the field is the thing that is meant to change at runtime.
        """
        monkeypatch.setenv('OPENGLCONTEXT_SHADOWS', '0')
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition())
        assert not render.use_shadows
        monkeypatch.setenv('OPENGLCONTEXT_SHADOWS', '1')
        assert not render.use_shadows

    def test_the_field_still_outranks_a_settled_environment(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_SHADOWS', '0')
        definition = ContextDefinition()
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(definition)
        assert not render.use_shadows
        definition.shadows = True
        assert render.use_shadows

    def test_soft_shadows_come_from_the_definition(self):
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition(shadowsSoft=True))
        assert render.shadow_soft

    def test_instancing_comes_from_the_definition(self):
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition(instancing=False))
        assert not render.instancing_enabled

    def test_the_light_limit_comes_from_the_definition(self):
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition(maximumLights=2))
        assert render.maxLights(8) == 2

    def test_the_light_limit_never_exceeds_what_the_shader_has(self):
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition(maximumLights=64))
        assert render.maxLights(8) == 8

    def test_zero_lights_means_no_lights_at_all(self):
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition(maximumLights=0))
        assert render.maxLights(8) == 0

    def test_the_pbr_pass_reads_instancing_from_the_definition(self):
        render = PBRPass.__new__(PBRPass)
        render.context = FakeContext(ContextDefinition(instancing=False))
        assert not render.instancing_enabled

    def test_the_pbr_pass_reads_the_light_limit_from_the_definition(self):
        render = PBRPass.__new__(PBRPass)
        render.context = FakeContext(ContextDefinition(maximumLights=3))
        assert render.maxLights(8) == 3

    def test_transmission_can_be_turned_off_from_the_definition(self):
        render = FlatEffectsMixin.__new__(FlatEffectsMixin)
        render.context = FakeContext(ContextDefinition(transmission='off'))
        render._transmission_mode = None  # noqa: SLF001 clears the pass's memo so the definition decides
        render._gl_renderer = 'NVIDIA'  # noqa: SLF001 stands in for the renderer string a GL context would report
        assert render.transmissionMode() == 'off'

    def test_ibl_can_be_pinned_from_the_definition(self):
        assert ibl.resolve_ibl_mode('NVIDIA', probe=lambda: True,
                                    requested='analytic') == 'analytic'

    def test_ibl_auto_still_probes(self):
        assert ibl.resolve_ibl_mode('llvmpipe', probe=lambda: True,
                                    requested='auto') == 'analytic'

    def test_bloom_can_be_turned_on_from_the_definition(self):
        assert bloom.bloom_enabled(FakePass(ContextDefinition(bloom=True)))

    def test_bloom_stays_off_by_default(self):
        assert not __import__(
            'OpenGLContext.passes.bloom', fromlist=['bloom']
        ).bloom_enabled(FakePass(ContextDefinition()))

    def test_tessellation_lod_can_be_turned_off_from_the_definition(self):

        class Mode:
            context = FakeContext(ContextDefinition(tessellationLOD=False))
            matrix = None
        assert not tessellationlod.lod_enabled(Mode())

    def test_the_shadow_cascade_count_can_be_pinned_from_the_definition(self):

        class Program:
            MAX_CASCADES = 4

        render = _CascadeControllerMixin.__new__(_CascadeControllerMixin)
        render.context = FakeContext(ContextDefinition(shadowCascades=2))
        render.shader_program = Program()
        assert render._effectiveCascades() == 2  # noqa: SLF001 the cascade count the pass settles on has no public reader


class TestEnvironmentIsReadOnceAndOnlyOnce:
    """One rule for when an environment variable is read, in one place.

    These are start-up switches: a pass that changed its mind mid-session
    because something else edited ``os.environ`` would be unpredictable, and
    the ContextDefinition field is the thing meant to change at runtime.  So
    the variable settles the *default* once and the field outranks it from
    then on.
    """

    def test_a_flag_is_read_once_per_process(self, monkeypatch):
        renderoptions.reset_env_cache()
        monkeypatch.setenv('OPENGLCONTEXT_TEST_FLAG', '1')
        assert renderoptions.env_flag_once('OPENGLCONTEXT_TEST_FLAG', False)
        monkeypatch.setenv('OPENGLCONTEXT_TEST_FLAG', '0')
        assert renderoptions.env_flag_once('OPENGLCONTEXT_TEST_FLAG', False), \
            "the memo re-read the environment"

    def test_resetting_makes_the_next_read_consult_it_again(self, monkeypatch):
        renderoptions.reset_env_cache()
        monkeypatch.setenv('OPENGLCONTEXT_TEST_FLAG', '1')
        assert renderoptions.env_flag_once('OPENGLCONTEXT_TEST_FLAG', False)
        renderoptions.reset_env_cache()
        monkeypatch.setenv('OPENGLCONTEXT_TEST_FLAG', '0')
        assert not renderoptions.env_flag_once('OPENGLCONTEXT_TEST_FLAG', True)

    def test_a_number_is_memoised_the_same_way(self, monkeypatch):
        renderoptions.reset_env_cache()
        monkeypatch.setenv('OPENGLCONTEXT_TEST_NUMBER', '4')
        assert renderoptions.env_number_once('OPENGLCONTEXT_TEST_NUMBER', 1) == 4
        monkeypatch.setenv('OPENGLCONTEXT_TEST_NUMBER', '9')
        assert renderoptions.env_number_once('OPENGLCONTEXT_TEST_NUMBER', 1) == 4

    def test_instancing_does_not_re_read_the_environment_each_frame(
            self, monkeypatch):
        """The property said one thing and the helper beside it did another."""
        renderoptions.reset_env_cache()
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', '1')
        flat = flatcore.FlatPass.__new__(flatcore.FlatPass)
        assert flat.instancing_enabled
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', '0')
        assert flat.instancing_enabled, "re-read the environment mid-session"

    def test_the_pbr_pass_does_not_re_read_the_instancing_variable_each_frame(self, monkeypatch):
        from OpenGLContext.passes import pbrpass
        renderoptions.reset_env_cache()
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', '1')
        assert pbrpass.instancing_is_enabled()
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', '0')
        assert pbrpass.instancing_is_enabled(), "re-read the environment mid-session"
        renderoptions.reset_env_cache()
        assert not pbrpass.instancing_is_enabled()

    def test_the_instance_minimum_is_not_frozen_at_import(self, monkeypatch):
        """Read at import, ``monkeypatch.setenv`` could never reach it."""
        renderoptions.reset_env_cache()
        monkeypatch.setenv('OPENGLCONTEXT_INSTANCE_MIN', '7')
        flat = flatcore.FlatPass.__new__(flatcore.FlatPass)
        assert flat.instanceMinimum() == 7


class TestABadEnvironmentValueIsReported:
    """A typo that silently reverses a switch makes a CI result a lie."""

    def test_an_unrecognised_boolean_warns(self, monkeypatch, caplog):
        monkeypatch.setenv('OPENGLCONTEXT_TEST_FLAG', 'ture')
        with caplog.at_level('WARNING'):
            assert renderoptions.env_flag('OPENGLCONTEXT_TEST_FLAG', True)
        assert 'ture' in caplog.text

    def test_an_unrecognised_choice_warns(self, monkeypatch, caplog):
        monkeypatch.setenv('OPENGLCONTEXT_TEST_CHOICE', 'sideways')
        with caplog.at_level('WARNING'):
            assert renderoptions.env_choice(
                'OPENGLCONTEXT_TEST_CHOICE', ('auto', 'off'), {}) == 'auto'
        assert 'sideways' in caplog.text

    def test_an_unparseable_number_warns(self, monkeypatch, caplog):
        monkeypatch.setenv('OPENGLCONTEXT_TEST_NUMBER', 'lots')
        with caplog.at_level('WARNING'):
            assert renderoptions.env_number('OPENGLCONTEXT_TEST_NUMBER', 2.0) == 2.0
        assert 'lots' in caplog.text

    def test_an_empty_value_means_unset_for_both(self, monkeypatch):
        """Same spelling, same meaning: an unexported shell variable."""
        monkeypatch.setenv('OPENGLCONTEXT_TEST_FLAG', '')
        monkeypatch.setenv('OPENGLCONTEXT_TEST_CHOICE', '')
        assert renderoptions.env_flag('OPENGLCONTEXT_TEST_FLAG', True) is True
        assert renderoptions.env_choice(
            'OPENGLCONTEXT_TEST_CHOICE', ('auto', 'off'), {}) == 'auto'

    def test_a_good_value_is_silent(self, monkeypatch, caplog):
        monkeypatch.setenv('OPENGLCONTEXT_TEST_FLAG', 'off')
        with caplog.at_level('WARNING'):
            assert not renderoptions.env_flag('OPENGLCONTEXT_TEST_FLAG', True)
        assert not caplog.text


class TestEveryHintReachesTheScreen:
    """A hint for a field no section shows is presentation nobody can reach.

    The generated page exists so a new setting cannot silently go missing; the
    same guarantee is worth having in the other direction, or the hints drift
    into describing controls that were dropped.
    """

    def _sections(self):
        definition = ContextDefinition
        return set(definition.RENDERING_FIELDS + definition.INTERFACE_FIELDS
                   + definition.AUDIO_FIELDS + definition.DIAGNOSTIC_FIELDS)

    def test_every_hint_names_a_field_a_section_shows(self):
        unreachable = set(ContextDefinition.UI_HINTS) - self._sections()
        assert not unreachable, sorted(unreachable)

    def test_every_hint_names_a_field_that_exists(self):
        definition = ContextDefinition()
        for name in ContextDefinition.UI_HINTS:
            assert protofunctions.getField(definition, name) is not None, name

    def test_the_profile_is_not_offered(self):
        """Settled when the window is made; a screen cannot change it."""
        assert 'profile' not in self._sections()
        assert 'profile' not in ContextDefinition.UI_HINTS


class TestACleanRenderingEnvironment:
    """A capture that inherits the parent's rendering settings is not a baseline.

    Six test modules in this suite set `OPENGLCONTEXT_RENDERER` in `os.environ`
    at import time, because they need it before OpenGL is imported. It stays
    there for the rest of the run, so every capture subprocess started
    afterwards renders with a renderer nobody asked it for — which is a
    reference-image comparison whose answer depends on what ran before it.
    """

    def test_a_rendering_variable_is_dropped(self):
        found = renderoptions.clean_environment(
            {'OPENGLCONTEXT_RENDERER': 'pbr', 'PATH': '/usr/bin'})
        assert 'OPENGLCONTEXT_RENDERER' not in found

    def test_everything_else_is_kept(self):
        found = renderoptions.clean_environment({'PATH': '/usr/bin',
                                                 'HOME': '/home/somebody'})
        assert found == {'PATH': '/usr/bin', 'HOME': '/home/somebody'}

    def test_what_the_caller_pins_survives(self):
        found = renderoptions.clean_environment(
            {'OPENGLCONTEXT_PROFILE': 'compatibility'},
            OPENGLCONTEXT_PROFILE='core')
        assert found['OPENGLCONTEXT_PROFILE'] == 'core'

    def test_a_pinned_value_need_not_be_a_string(self):
        assert renderoptions.clean_environment(
            {}, OPENGLCONTEXT_AUTO_EXIT_FRAMES=8
        )['OPENGLCONTEXT_AUTO_EXIT_FRAMES'] == '8'

    def test_it_reads_the_process_environment_by_default(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_RENDERER', 'pbr')
        monkeypatch.setenv('OPENGLCONTEXT_CLEAN_ENV_MARKER', 'kept')
        found = renderoptions.clean_environment()
        assert 'OPENGLCONTEXT_RENDERER' not in found
        assert found['OPENGLCONTEXT_CLEAN_ENV_MARKER'] == 'kept'

    def test_every_variable_the_package_reads_is_listed(self):
        """The next one added is exactly the one nobody would think to clear."""
        root = pathlib.Path(renderoptions.__file__).parent
        seen = set()
        for path in root.rglob('*.py'):
            # Named, because Python source is UTF-8 and the default here is the
            # locale's encoding: on a host whose locale is cp1252 the scan stops
            # at the first source file carrying a character cp1252 has no byte
            # for, and the variables declared after it go unchecked.
            seen.update(re.findall(r'OPENGLCONTEXT_[A-Z0-9_]+',
                                   path.read_text(encoding='utf-8')))
        # The ones that are not about what a frame looks like or how it is
        # produced, and so are deliberately inherited.  Each says why, because
        # the list is the only thing standing between a diagnostic and a
        # subprocess that silently drops it -- or between a rendering setting
        # and a reference image that inherited it.
        allowed = {
            # Sound is not pixels.  A capture compares images.
            'OPENGLCONTEXT_AUDIO',
            'OPENGLCONTEXT_AUDIO_VOLUME',
            'OPENGLCONTEXT_AUDIO_MICROPHONE',
            # Whether a physics handler's exception is raised from the frame or
            # only logged: a run that draws at all draws the same pixels, and a
            # subprocess of a test run should fail on one as the run does.
            'OPENGLCONTEXT_PHYSICS_HANDLER_ERRORS',
            # Diagnostics.  These decide when a log line is written and what
            # counts as a stall; a capture renders the same pixels either way,
            # and a diagnostic a subprocess silently dropped would be no
            # diagnostic at all.
            'OPENGLCONTEXT_DEBUG_WHEEL',
            'OPENGLCONTEXT_STALL_MS',
            'OPENGLCONTEXT_TRACE_STALLS',
            'OPENGLCONTEXT_STALL_TRACE',
            # Which tests are collected, not what any of them draws.  Nothing
            # in a render pass reads it.
            'OPENGLCONTEXT_PERFORMANCE_TESTS',
            # Whether a pytest run refuses desktop OpenGL imports.  Only the
            # plugin of a pytest process reads it, and a child process that is
            # not pytest draws the same pixels whatever it says.  See
            # OpenGLContext.testing.desktopgl.
            'OPENGLCONTEXT_FORBID_DESKTOP_GL',
            # What the Vulkan device audits of its own use (a violation raised or
            # logged, where the log goes, the validation features asked for).  A
            # diagnostic: the frames drawn are the same either way, and a
            # subprocess that dropped it would audit nothing.
            'OPENGLCONTEXT_VULKAN_AUDIT',
            'OPENGLCONTEXT_VULKAN_AUDIT_FILE',
            'OPENGLCONTEXT_VULKAN_VALIDATION_FEATURES',
            # Which memory the Vulkan device places its buffers in (a device with
            # memory of its own, or one that shares the host's).  The frames drawn
            # are the same either way, and a child of a run that forced the
            # copies a discrete device makes should make them too.
            'OPENGLCONTEXT_VULKAN_PLACEMENT',
            # The memory layout of a discrete card the Vulkan device places its
            # buffers by on any device.  The frames drawn are the same, and a
            # child of a run made under it should make the same copies.
            'OPENGLCONTEXT_VULKAN_MEMORY',
            # Which workarounds for a driver's faults the Vulkan device records
            # (forced on or off).  They change the commands a device records and
            # not the frames it draws, and a child process runs on the driver
            # its parent did, so it inherits the choice.
            'OPENGLCONTEXT_VULKAN_QUIRKS',
            # Whether the device pass keeps its scene targets readable, for the
            # frame debugger.  A diagnostic: the frame drawn is the same with it.
            'OPENGLCONTEXT_DEBUG_TARGETS',
            # Whether garbage is collected at the boundary of a frame.  It moves
            # when a collection happens and not what any frame holds.
            'OPENGLCONTEXT_GC_BETWEEN_FRAMES',
            # Where the linked programs are kept as the driver's binaries.  A
            # program linked from one draws what it would compiled, and a child
            # that inherits it reuses what its parent linked (renderoptions.MACHINE).
            'OPENGLCONTEXT_PROGRAM_CACHE',
            # How a *test* is given a GL context -- a hidden window or a
            # windowless surface.  It decides nothing about the frame: the same
            # profile, the same size, the same pixels either way.  And a run
            # that is windowless because this machine has no window system must
            # not hand a child one it cannot open, so it is inherited on
            # purpose.  See OpenGLContext.testing.glcontext.
            'OPENGLCONTEXT_TEST_WINDOWING',
            # Whether a process hands its GL contexts back or leaks them on the
            # way out.  Nothing about a frame: it is read after the last one
            # has been drawn.  Inherited on purpose -- a child renders on the
            # same driver as its parent, so the answer is the same one, and
            # inheriting it spares the child a probe of its own.  See
            # OpenGLContext.testing.glfwteardown.
            'OPENGLCONTEXT_GLFW_TEARDOWN',
            # Whether the driver's vertex-stage culling is switched off where
            # it draws back faces with a vertex at clip w = 0.  It is the
            # driver's setting, so a child renders on the same driver as its
            # parent, inherits AMD_DEBUG with it, and is spared a probe of its
            # own.
            # See OpenGLContext.testing.drivercull.
            'OPENGLCONTEXT_NGG_CULLING',
            # Where content packs are found instead of downloading them. It
            # names the same data whichever process reads it, and a child that
            # did not inherit it would go to the network for content its parent
            # already has on disk -- or fail, on a machine that has no network
            # and is pointed at a local copy for exactly that reason. See
            # OpenGLContext.contentpacks.store.
            'OPENGLCONTEXT_CONTENT',
            # Which physics engine a whole run is made on. A game's suite run on
            # one engine runs the captures it starts on that engine too, which is
            # what running the suite on that engine means; a capture that needs
            # one engine pins it. See OpenGLContext.physics.settings.
            'OPENGLCONTEXT_PHYSICS_ENGINE',
            # Which WebGPU adapter a process renders on: a device, as
            # LIBGL_ALWAYS_SOFTWARE is for GL. The same scene on a GPU or a CPU
            # adapter is the same picture to within rounding, and a child that
            # did not inherit it would render on a different device from the run
            # that started it. See OpenGLContext.renderapi.webgpu.device.
            'OPENGLCONTEXT_WEBGPU_ADAPTER',
            # The same question of a Vulkan context: which device it renders on.
            # See OpenGLContext.backends.vulkan.device.
            'OPENGLCONTEXT_VULKAN_ADAPTER',
            # Whether the static store makes its runs with the native loop or with
            # NumPy.  The same matrices and records come out of both, and a
            # subprocess that did not inherit the choice draws the same pixels.
            # See OpenGLContext.passes.webgpustore.
            'OPENGLCONTEXT_NATIVE',
            # Where the Slang compiler is: the same modules whichever process
            # reads it.  See OpenGLContext.render.slang.
            'OPENGLCONTEXT_SLANGC',
            # Where the WGSL translator is: the same shaders whichever process
            # reads it.  See OpenGLContext.backends.vulkan.shaders.
            'OPENGLCONTEXT_NAGA',
            # Where the Parthenon model a demo or a regression tool opens is, for a
            # checkout that is not beside the parthenon project.  It names a file,
            # and the frame is the same whichever process reads it.  See
            # OpenGLContext.loaders.gltf_demos.
            'OPENGLCONTEXT_PARTHENON',
            # Whether the Vulkan validation layer watches.  A diagnostic: the
            # frame is the same with it, and a child of a validated run should
            # be validated too.
            'OPENGLCONTEXT_VULKAN_VALIDATION',
        }
        assert not (seen - set(renderoptions.ENVIRONMENT) - allowed)

    def test_the_exemptions_are_not_rendering_settings(self):
        """Anything that moves the camera or the objects belongs in the tuple.

        ``OPENGLCONTEXT_PHYSICS`` drops the avatar under gravity and collides
        it with the scene, and ``OPENGLCONTEXT_VIEW_YAW`` turns the model on
        the framing turntable.  Both decide where the camera ends up, so a
        reference image rendered with either inherited is a reference for
        whatever the parent process happened to be carrying.
        """
        for name in ('OPENGLCONTEXT_PHYSICS', 'OPENGLCONTEXT_VIEW_YAW'):
            assert name in renderoptions.ENVIRONMENT, name


class TestWhatCleanMeans:
    """Clean of things that change *what* is rendered, not *whether it is seen*.

    Every rendering variable is dropped so a capture cannot depend on what the
    parent process happened to be carrying.  Two are not rendering variables in
    that sense: whether the window is mapped and whether the swap waits for a
    compositor change nothing about the pixels, and dropping them meant every
    caller that forgot to pin them opened a window on somebody's desktop.
    """

    def test_the_offscreen_setting_survives(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_HIDDEN', '1')
        assert renderoptions.clean_environment()['OPENGLCONTEXT_HIDDEN'] == '1'

    def test_the_vsync_setting_survives(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_NO_VSYNC', '1')
        assert renderoptions.clean_environment()['OPENGLCONTEXT_NO_VSYNC'] == '1'

    def test_a_child_capture_does_not_take_over_the_session_journal(
            self, monkeypatch):
        """A journal names one file for one session; a child that inherited
        the name would open it afresh and overwrite its parent's."""
        monkeypatch.setenv('OPENGLCONTEXT_TELEMETRY', '/tmp/session.jsonl')
        assert 'OPENGLCONTEXT_TELEMETRY' not in renderoptions.clean_environment()

    def test_a_child_capture_does_not_inherit_a_replay(self, monkeypatch):
        """A replay drives the camera, so a reference image rendered under one
        is a reference for the recording rather than for the scene."""
        monkeypatch.setenv('OPENGLCONTEXT_TELEMETRY_REPLAY', '/tmp/session.jsonl')
        assert ('OPENGLCONTEXT_TELEMETRY_REPLAY'
                not in renderoptions.clean_environment())

    def test_a_child_capture_does_not_inherit_a_random_seed(self, monkeypatch):
        """A seed decides where the vegetation stands; a capture that wants a
        fixed one pins it rather than taking whatever the parent carried."""
        monkeypatch.setenv('OPENGLCONTEXT_SEED', '4242')
        assert 'OPENGLCONTEXT_SEED' not in renderoptions.clean_environment()

    def test_a_child_capture_runs_on_the_physics_engine_of_the_run(self, monkeypatch):
        """A suite run on one physics engine makes its captures on that engine."""
        monkeypatch.setenv('OPENGLCONTEXT_PHYSICS_ENGINE', 'jolt')
        assert renderoptions.clean_environment()['OPENGLCONTEXT_PHYSICS_ENGINE'] == 'jolt'

    def test_a_caller_can_still_say_otherwise(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_HIDDEN', '1')
        found = renderoptions.clean_environment(OPENGLCONTEXT_HIDDEN='0')
        assert found['OPENGLCONTEXT_HIDDEN'] == '0'

    def test_nothing_is_invented_when_it_was_not_set(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_HIDDEN', raising=False)
        assert 'OPENGLCONTEXT_HIDDEN' not in renderoptions.clean_environment()

    def test_it_carries_from_an_explicit_base_too(self):
        found = renderoptions.clean_environment(
            {'OPENGLCONTEXT_HIDDEN': '1', 'OPENGLCONTEXT_SHADOWS': '1'})
        assert found['OPENGLCONTEXT_HIDDEN'] == '1'
        assert 'OPENGLCONTEXT_SHADOWS' not in found

    def test_everything_that_changes_the_picture_still_goes(self, monkeypatch):
        for name in ('OPENGLCONTEXT_SHADOWS', 'OPENGLCONTEXT_IBL',
                     'OPENGLCONTEXT_BLOOM', 'OPENGLCONTEXT_PROFILE'):
            monkeypatch.setenv(name, 'something')
        found = renderoptions.clean_environment()
        for name in ('OPENGLCONTEXT_SHADOWS', 'OPENGLCONTEXT_IBL',
                     'OPENGLCONTEXT_BLOOM', 'OPENGLCONTEXT_PROFILE'):
            assert name not in found, name



class TestEveryListedVariableIsRead:
    """A variable in ``ENVIRONMENT`` that nothing reads is a promise unkept.

    ``clean_environment()`` drops it, the reference page documents it, and a
    user who sets it sees no change at all.  Every field on ContextDefinition
    that names a variable takes its default from it.
    """

    def test_the_light_ceiling_follows_its_variable(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_MAXIMUM_LIGHTS', '3')
        assert int(ContextDefinition().maximumLights) == 3

    def test_it_falls_back_to_every_light_the_pass_can_list(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_MAXIMUM_LIGHTS', raising=False)
        assert int(ContextDefinition().maximumLights) == 1024

    def test_the_pass_follows_the_variable_where_no_field_is_set(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_MAXIMUM_LIGHTS', '3')
        renderoptions.reset_env_cache()
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition())
        assert render.maxLights(8) == 3
        assert render.maxLights(1024) == 3

    def test_the_pass_takes_every_light_where_nothing_says(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_MAXIMUM_LIGHTS', raising=False)
        renderoptions.reset_env_cache()
        render = FlatPass.__new__(FlatPass)
        render.context = FakeContext(ContextDefinition())
        assert render.maxLights(8) == 8
        assert render.maxLights(1024) == 1024
