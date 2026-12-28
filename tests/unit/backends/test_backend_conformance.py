"""The conformance suite of a graphics API's backend, run against every registered API.

``OpenGLContext.testing.conformance`` holds the cases and the ``conformance`` fixture makes each
registered API's context, so a case that applies to the API runs on a real context
and a case that does not skips with the reason.
"""
import contextlib
import inspect
import sys

import pytest

from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.testing import conformance
from OpenGLContext.testing.conformance import ConformanceTarget, open_target


class TestBackend(conformance.BackendConformance):
    pass


class TestResources(conformance.ResourceConformance):
    pass


class TestPrograms(conformance.ProgramConformance):
    pass


class TestTargets(conformance.TargetConformance):
    pass


class TestDraws(conformance.DrawConformance):
    pass


class TestState(conformance.StateConformance):
    pass


class TestErrors(conformance.ErrorConformance):
    pass


class TestDevice(conformance.DeviceConformance):
    pass


# -- the suite can fail -------------------------------------------------------------------------------
#
# A conformance case that no backend can fail checks nothing.  Each flaw below changes one behaviour of
# a real backend, and the case that names it has to fail on it.

#: What a failed case raises: an assertion, or ``pytest.fail`` where it expected an error and got none.
FAILS = (AssertionError, pytest.fail.Exception)


class Flawed:
    """A backend whose attributes are the real backend's except the ones named in ``replaced``."""

    def __init__(self, real, **replaced):
        self.real = real
        self.replaced = replaced

    def __getattr__(self, name):
        if name in self.replaced:
            value = self.replaced[name]
            if value is None:
                raise AttributeError(name)
            return value
        return getattr(self.real, name)


class Wrapping:
    """An object whose attributes are another's except the ones named in ``replaced``."""

    def __init__(self, real, **replaced):
        self.__dict__['_real'] = real
        self.__dict__['_replaced'] = replaced

    def __getattr__(self, name):
        replaced = self.__dict__['_replaced']
        return replaced[name] if name in replaced else getattr(self.__dict__['_real'], name)

    def __setattr__(self, name, value):
        setattr(self.__dict__['_real'], name, value)


@pytest.fixture(params=['gl', 'gles'])
def real(request):
    with open_target(request.param) as target:
        yield target


def flawed(real, **replaced):
    return ConformanceTarget(real.api, Flawed(real.backend, **replaced))


def run(cls, case, target):
    getattr(cls(), case)(target)


class TestAFlawedCallDrivenBackendFails:
    def test_a_buffer_that_reads_back_zeros(self, real):
        family = real.backend

        def create_buffer(*args, **named):
            buffer = family.create_buffer(*args, **named)
            return Wrapping(buffer, read=lambda offset=0, size=None: bytes(buffer.size))
        with pytest.raises(FAILS):
            run(conformance.ResourceConformance, 'test_a_buffer_made_of_data_reads_it_back', flawed(real, create_buffer=create_buffer))

    def test_a_texture_that_keeps_nothing(self, real):
        family = real.backend

        def create_texture(description):
            texture = family.create_texture(description)
            return Wrapping(texture, write=lambda *args, **named: None)
        with pytest.raises(FAILS):
            run(conformance.ResourceConformance, 'test_a_texture_written_reads_back_as_written', flawed(real, create_texture=create_texture))

    def test_a_delete_that_forgets_the_name_is_still_a_delete(self, real):
        family = real.backend

        def create_buffer(*args, **named):
            buffer = family.create_buffer(*args, **named)

            def delete():
                buffer.delete()
                buffer.id = 7
            return Wrapping(buffer, delete=delete)
        with pytest.raises(FAILS):
            run(conformance.ResourceConformance, 'test_a_buffer_deleted_twice_is_deleted_once', flawed(real, create_buffer=create_buffer))

    def test_a_program_that_links_what_the_compiler_refused(self, real):
        family = real.backend

        def create_program(description, *args, **named):
            try:
                return family.create_program(description, *args, **named)
            except conformance.ProgramError:
                return None
        with pytest.raises(FAILS):
            run(conformance.ProgramConformance, 'test_a_stage_the_compiler_refuses_names_the_stage_the_log_and_the_line',
                flawed(real, create_program=create_program))

    def test_a_program_error_that_loses_the_stage(self, real):
        family = real.backend

        def create_program(description, *args, **named):
            try:
                return family.create_program(description, *args, **named)
            except conformance.ProgramError as error:
                raise conformance.ProgramError('unknown', error.log, error.source) from error
        with pytest.raises(FAILS):
            run(conformance.ProgramConformance, 'test_a_link_the_driver_refuses_is_a_program_error_of_stage_link',
                flawed(real, create_program=create_program))

    def test_a_missing_location_that_is_zero(self, real):
        with pytest.raises(FAILS):
            run(conformance.ProgramConformance, 'test_a_uniform_has_a_location_and_a_missing_one_is_minus_one',
                flawed(real, uniform_location=lambda program, name: 0))

    def test_a_draw_that_draws_nothing(self, real):
        with pytest.raises(FAILS):
            run(conformance.DrawConformance, 'test_draw_arrays_draws_the_bound_inputs',
                flawed(real, draw_arrays=lambda *args, **named: None))

    def test_a_topology_refused_without_naming_it(self, real):
        def draw_arrays(*args, **named):
            raise DeviceUnavailable('this API cannot do that')
        with pytest.raises(FAILS):
            run(conformance.DrawConformance, 'test_every_topology_but_patches_draws_or_raises_device_unavailable',
                flawed(real, draw_arrays=draw_arrays))

    def test_a_base_vertex_that_is_ignored(self, real):
        family = real.backend

        def draw_elements(topology, count, format=None, first_index=0, instances=1, base_vertex=0, first_instance=0):
            family.draw_elements(topology, count, format, first_index, instances, 0, first_instance)
        with pytest.raises(FAILS):
            run(conformance.DrawConformance, 'test_a_base_vertex_draws_where_the_context_has_it_and_raises_device_unavailable_where_not',
                flawed(real, draw_elements=draw_elements))

    def test_block_offsets_that_are_all_zero(self, real):
        with pytest.raises(FAILS):
            run(conformance.ProgramConformance, 'test_a_block_member_has_the_byte_offset_the_driver_gave_it',
                flawed(real, uniform_offsets=lambda program, names: {name: 0 for name in names}))

    def test_a_depth_clear_that_clears_to_zero(self, real):
        family = real.backend

        def create_target(*args, **named):
            target = family.create_target(*args, **named)
            return Wrapping(target, read_depth=lambda *a, **k: target.read_depth(*a, **k) * 0)
        with pytest.raises(FAILS):
            run(conformance.TargetConformance, 'test_a_depth_attachment_is_cleared_and_read_back',
                flawed(real, create_target=create_target))

    def test_a_readback_that_starts_at_the_top(self, real):
        family = real.backend

        def create_target(*args, **named):
            target = family.create_target(*args, **named)
            return Wrapping(target, read_color=lambda *a, **k: target.read_color(*a, **k)[::-1])
        with pytest.raises(FAILS):
            run(conformance.TargetConformance, 'test_the_first_row_read_is_the_bottom_row', flawed(real, create_target=create_target))

    def test_an_incomplete_target_that_is_accepted(self, real):
        family = real.backend

        def create_target(*args, **named):
            return Wrapping(family.create_target(*args, **named), check=lambda: None)
        with pytest.raises(FAILS):
            run(conformance.TargetConformance, 'test_a_target_of_no_attachments_is_incomplete_with_a_status',
                flawed(real, create_target=create_target))

    def test_a_fence_that_is_never_reached(self, real):
        family = real.backend

        def create_fence():
            return Wrapping(family.create_fence(), wait=lambda timeout=1.0: False)
        with pytest.raises(FAILS):
            run(conformance.TargetConformance, 'test_a_fence_is_reached_once_the_commands_before_it_finish',
                flawed(real, create_fence=create_fence))

    def test_a_state_cache_that_forgets_nothing(self, real):
        family = real.backend

        def make_state_cache():
            return Wrapping(family.make_state_cache(), forget=lambda: None)
        with pytest.raises(FAILS):
            run(conformance.StateConformance, 'test_forget_makes_the_next_apply_reach_the_context_again',
                flawed(real, make_state_cache=make_state_cache))

    def test_a_state_cache_that_changes_the_context_every_time(self, real):
        family = real.backend

        def make_state_cache():
            cache = family.make_state_cache()
            return Wrapping(cache, apply=lambda state: (cache.forget(), cache.apply(state)))
        with pytest.raises(FAILS):
            run(conformance.StateConformance, 'test_applying_a_state_twice_changes_the_context_once',
                flawed(real, make_state_cache=make_state_cache))

    def test_an_api_error_class_the_binding_never_raises(self, real):
        with pytest.raises(real.backend.api_error):
            run(conformance.ErrorConformance, 'test_the_api_error_is_an_exception_class_the_api_raises_for_a_refused_call',
                flawed(real, api_error=KeyError))

    def test_a_backend_missing_a_method_of_a_protocol(self, real):
        with pytest.raises(FAILS):
            run(conformance.BackendConformance, 'test_a_call_driven_backend_has_every_method_of_the_protocols',
                flawed(real, memory_barrier=None))

    def test_a_method_that_takes_other_arguments_than_the_protocol_says(self, real):
        with pytest.raises(FAILS):
            run(conformance.BackendConformance, 'test_a_call_driven_backend_has_every_method_of_the_protocols',
                flawed(real, dispatch_compute=lambda groups: None))

    def test_a_context_key_that_is_none_in_a_context(self, real):
        with pytest.raises(FAILS):
            run(conformance.BackendConformance, 'test_the_context_key_is_none_or_names_the_current_context',
                flawed(real, context_key=lambda: None))

    def test_a_backend_that_names_another_api(self, real):
        with pytest.raises(FAILS):
            run(conformance.BackendConformance, 'test_the_api_is_a_registered_name', flawed(real, api='metal'))


class TestAFlawedDeviceFails:
    def test_a_device_that_reads_back_zeros(self, webgpu_device):
        flawed_device = Wrapping(webgpu_device, read_texture=lambda texture, *a, **k: webgpu_device.read_texture(texture, *a, **k) * 0)
        target = ConformanceTarget('webgpu', None, flawed_device)
        with pytest.raises(FAILS):
            run(conformance.DeviceConformance, 'test_a_texture_written_reads_back_as_written', target)

    def test_a_device_that_ignores_close(self, webgpu_device):
        from OpenGLContext.testing.glcontext import webgpu_device as make

        @contextlib.contextmanager
        def new_device():
            with make() as device:
                yield Wrapping(device, close=lambda: None)
        target = ConformanceTarget('webgpu', None, webgpu_device, new_device)
        with pytest.raises(FAILS):
            run(conformance.DeviceConformance, 'test_a_closed_device_raises_device_closed', target)

    def test_a_device_that_draws_nothing(self, webgpu_device):
        flawed_device = Wrapping(webgpu_device, submit=lambda frame: None)
        target = ConformanceTarget('webgpu', None, flawed_device)
        with pytest.raises(FAILS):
            run(conformance.DeviceConformance, 'test_a_triangle_drawn_into_a_texture_reads_back_red', target)


class TestTheSuiteItself:
    def test_every_conformance_class_has_a_test_class_that_runs_it(self):
        module = sys.modules[__name__]
        run_here = {base for _name, found in inspect.getmembers(module, inspect.isclass)
                    if found.__name__.startswith('Test') for base in found.__mro__}
        assert [cls.__name__ for cls in conformance.CONFORMANCE if cls not in run_here] == []

    def test_every_case_takes_the_conformance_target(self):
        for cls in conformance.CONFORMANCE:
            for name, case in inspect.getmembers(cls, inspect.isfunction):
                if name.startswith('test_'):
                    assert list(inspect.signature(case).parameters)[:2] == ['self', 'conformance'], (cls.__name__, name)

    def test_the_registered_apis_are_the_ones_a_definition_accepts(self):
        assert conformance.registered_apis() == ('gl', 'gles', 'webgpu', 'vulkan')

    def test_a_protocol_method_is_listed_without_self(self):
        methods = conformance.protocol_methods(conformance.ProgramBackend)
        assert list(methods['dispatch_compute'].parameters) == ['x', 'y', 'z']
        assert 'create_program' in methods and '_backend' not in methods

    def test_an_api_the_machine_cannot_make_skips_with_the_reason(self, monkeypatch):
        monkeypatch.setattr(conformance, 'api_unavailable', lambda api: 'no %s driver here' % (api,))
        with pytest.raises(pytest.skip.Exception, match='no gles driver here'):
            with open_target('gles'):
                raise AssertionError('the body of an unavailable API does not run')

    def test_a_case_for_the_gl_family_skips_on_a_device_api(self):
        target = ConformanceTarget('webgpu', object())
        with pytest.raises(pytest.skip.Exception, match='driven through a device'):
            target.family()

    def test_a_case_for_a_device_skips_on_a_call_driven_api(self, real):
        with pytest.raises(pytest.skip.Exception, match='makes no device'):
            real.the_device()

    def test_a_case_that_requires_a_feature_skips_naming_it(self, real):
        absent = ConformanceTarget(real.api, Flawed(real.backend))
        absent.capabilities = lambda: type('Caps', (), {'has': staticmethod(lambda feature: False)})()

        class Case:
            @conformance.requires('compute')
            def test_it(self, conformance):
                raise AssertionError('a context without compute does not run it')
        with pytest.raises(pytest.skip.Exception, match='no compute'):
            Case().test_it(absent)


class TestAnApiWithNoContextMaker:
    """open_target does not open a desktop context under the name of an API it cannot make one for."""

    def test_a_registered_api_without_create_device_skips_with_the_reason(self):
        from tests.helpers import fake_render_api

        with fake_render_api.registered():
            with pytest.raises(pytest.skip.Exception, match='no context to make for the fake4 API'):
                with open_target(fake_render_api.NAME):
                    pytest.fail('a target was opened for an API with no way to make a device')
