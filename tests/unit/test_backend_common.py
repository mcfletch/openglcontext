"""The pure Python the backends share: shader text handling and the arithmetic around API calls."""

import numpy as np
import pytest

from OpenGLContext.backends.common import driver, immediate, shadertext


class TestActiveText:
    def test_a_branch_the_defines_turn_off_is_dropped(self):
        source = '#define A\n#ifdef B\nhidden\n#endif\n#ifdef A\nkept\n#endif\n'
        kept = shadertext.active_text(source).split('\n')
        assert 'kept' in kept
        assert 'hidden' not in kept

    def test_else_takes_the_other_branch(self):
        source = '#ifdef A\none\n#else\ntwo\n#endif\n'
        assert 'two' in shadertext.active_text(source)
        assert 'one' not in shadertext.active_text(source)
        assert 'one' in shadertext.active_text('#define A\n' + source)

    def test_not_defined_and_defined_are_followed(self):
        source = '#if !defined(A)\nnot_a\n#endif\n#if defined(A)\nis_a\n#endif\n'
        text = shadertext.active_text(source)
        assert 'not_a' in text and 'is_a' not in text

    def test_a_condition_it_cannot_evaluate_counts_as_taken(self):
        assert 'inside' in shadertext.active_text('#if A && B\ninside\n#endif\n')

    def test_undef_turns_a_name_off(self):
        source = '#define A\n#undef A\n#ifdef A\nhidden\n#endif\n'
        assert 'hidden' not in shadertext.active_text(source)

    def test_if_zero_is_dropped(self):
        assert 'dead' not in shadertext.active_text('#if 0\ndead\n#endif\nlive\n')


class TestNextNumber:
    def test_physical_lines_count_one_each(self):
        assert shadertext.next_number(['a', 'b'], 1) == 3

    def test_a_line_directive_sets_the_number_of_the_line_after_it(self):
        assert shadertext.next_number(['a', '#line 40', 'b'], 1) == 41


class TestPreprocessorLines:
    def test_a_version_line_is_found_with_its_profile(self):
        assert shadertext.VERSION.search('#version 330 core\nvoid main() {}').group(0) == '#version 330 core'

    def test_an_extension_line_gives_the_name_and_behaviour(self):
        match = shadertext.EXTENSION.search('#extension GL_ARB_gpu_shader5 : enable\n')
        assert match.groups() == ('GL_ARB_gpu_shader5', 'enable')

    def test_a_directive_requires_the_extension(self):
        assert shadertext.directive('GL_EXT_x') == '#extension GL_EXT_x : require'


class TestSourceText:
    def test_a_list_of_parts_is_one_string(self):
        assert shadertext.source_text([b'a\n', 'b\n']) == 'a\nb\n'

    def test_bytes_are_decoded(self):
        assert shadertext.source_text(b'x') == 'x'

    def test_text_is_returned_as_it_is(self):
        assert shadertext.source_text('x') == 'x'

    def test_something_else_is_returned_as_it_is(self):
        marker = object()
        assert shadertext.source_text(marker) is marker


class TestDriverStrings:
    def test_bytes_are_latin_1_text(self):
        assert driver.text(b'4.6 \xe9') == '4.6 \xe9'

    def test_none_is_empty(self):
        assert driver.text(None) == ''

    def test_the_limit_names_are_listed_once(self):
        names = [name for name, _constant in driver.LIMITS]
        assert len(names) == len(set(names))
        assert 'max_texture_units' in names


class FakeBinding:
    """A binding module that answers what a driver of the given strings and integers would."""

    GL_VERSION, GL_VENDOR, GL_RENDERER, GL_EXTENSIONS, GL_NUM_EXTENSIONS = 1, 2, 3, 4, 5
    GL_SHADING_LANGUAGE_VERSION = 6
    GL_MAX_TEXTURE_SIZE = 7

    class Error(Exception):
        """What the binding raises for an error in a call."""

    def __init__(self, version=b'4.6 Mesa', extensions=(), integers=None, viewports=True):
        if viewports:
            self.GL_MAX_VIEWPORTS = 8
        self.strings = {1: version, 2: b'Vendor', 3: b'Renderer', 6: b'4.60'}
        self.extensions = list(extensions)
        self.integers = {5: len(self.extensions), 7: 4096, 8: 16, **(integers or {})}

    def glGetString(self, name):
        if name == self.GL_EXTENSIONS:
            return ' '.join(self.extensions).encode()
        return self.strings.get(name)

    def glGetStringi(self, name, index):
        return self.extensions[index].encode()

    def glGetIntegerv(self, name):
        if name not in self.integers:
            raise self.Error('no such limit')
        return self.integers[name]


class TestReadReport:
    def test_the_report_carries_strings_extensions_and_limits(self):
        report = driver.read_report(FakeBinding(extensions=['GL_ARB_a', 'GL_ARB_b']), 'GL', FakeBinding.Error)
        assert report.version == b'4.6 Mesa'
        assert (report.vendor, report.renderer) == ('Vendor', 'Renderer')
        assert report.extensions == ('GL_ARB_a', 'GL_ARB_b')
        assert report.limits['max_texture_size'] == 4096

    def test_no_context_is_a_value_error_naming_the_api(self):
        binding = FakeBinding(version=None)
        with pytest.raises(ValueError, match='no ES context'):
            driver.read_report(binding, 'ES', FakeBinding.Error)

    def test_extensions_come_from_one_string_where_the_indexed_query_fails(self):
        binding = FakeBinding(extensions=['GL_A', 'GL_B'])
        del binding.integers[5]
        assert driver.extension_names(binding, binding.Error) == ['GL_A', 'GL_B']

    def test_viewports_are_reported_from_4_1_or_with_the_extension(self):
        assert driver.read_report(FakeBinding(b'4.1 x'), 'GL', FakeBinding.Error).limits['max_viewports'] == 16
        assert 'max_viewports' not in driver.read_report(FakeBinding(b'3.3 x'), 'GL', FakeBinding.Error).limits
        assert driver.read_report(
            FakeBinding(b'3.3 x', ['GL_ARB_viewport_array']), 'GL', FakeBinding.Error).limits['max_viewports'] == 16

    def test_a_binding_without_viewport_arrays_reports_none(self):
        binding = FakeBinding(b'4.6 x', viewports=False)
        assert 'max_viewports' not in driver.read_report(binding, 'ES', FakeBinding.Error).limits


class TestVideoMemory:
    def test_nvidia_reports_total_kilobytes(self):
        binding = FakeBinding(integers={0x9048: 8 * 1024 * 1024})
        assert driver.video_memory_kb(binding, {'GL_NVX_gpu_memory_info'}, FakeBinding.Error) == 8 * 1024 * 1024

    def test_amd_reports_the_first_of_a_list(self):
        binding = FakeBinding(integers={0x87FC: [4096, 0, 0, 0]})
        assert driver.video_memory_kb(binding, {'GL_ATI_meminfo'}, FakeBinding.Error) == 4096

    def test_amd_reports_a_scalar(self):
        assert driver.video_memory_kb(FakeBinding(integers={0x87FC: 2048}), {'GL_ATI_meminfo'}, FakeBinding.Error) == 2048

    def test_no_extension_asks_nothing(self):
        binding = FakeBinding()
        binding.glGetIntegerv = lambda name: pytest.fail('must not query')
        assert driver.video_memory_kb(binding, set(), FakeBinding.Error) == 0

    def test_a_failing_query_is_zero(self):
        assert driver.video_memory_kb(FakeBinding(), {'GL_NVX_gpu_memory_info'}, FakeBinding.Error) == 0


class TestAttachmentBuffers:
    NONE, COLOR0 = 0, 0x8CE0

    def test_attachment_zero_alone(self):
        assert immediate.attachment_buffers([0], self.NONE, self.COLOR0) == [self.COLOR0]

    def test_attachment_one_alone_is_none_then_one(self):
        assert immediate.attachment_buffers([1], self.NONE, self.COLOR0) == [self.NONE, self.COLOR0 + 1]

    def test_two_attachments(self):
        assert immediate.attachment_buffers([0, 2], self.NONE, self.COLOR0) == [
            self.COLOR0, self.NONE, self.COLOR0 + 2]

    def test_no_attachment_is_refused(self):
        with pytest.raises(ValueError, match='at least one'):
            immediate.attachment_buffers([], self.NONE, self.COLOR0)


class TestCheckRange:
    def test_a_range_inside_the_buffer_passes(self):
        assert immediate.check_range(16, 4, 12) is None

    @pytest.mark.parametrize('offset', [-1, 5])
    def test_a_range_outside_is_refused(self, offset):
        with pytest.raises(ValueError, match='outside the 16-byte buffer'):
            immediate.check_range(16, offset, 12)


class TestPixelConversions:
    def test_rgba_bytes_lose_their_alpha(self):
        raw = bytes(range(16))
        rgb = immediate.rgba_to_rgb(raw, 2, 2)
        assert rgb.shape == (2, 2, 3)
        assert rgb.flags['C_CONTIGUOUS']
        assert rgb[0, 1].tolist() == [4, 5, 6]

    def test_bytes_asked_for_as_floats_are_over_255(self):
        raw = bytes([255, 0, 51, 255])
        pixels = immediate.pixels_to_float(raw, 1, 1, stored_as_float=False, floats=True)
        assert pixels.dtype == np.float32
        assert pixels[0, 0].tolist() == pytest.approx([1.0, 0.0, 0.2, 1.0])

    def test_bytes_asked_for_as_bytes_stay_bytes(self):
        pixels = immediate.pixels_to_float(bytes([1, 2, 3, 4]), 1, 1, stored_as_float=False, floats=False)
        assert pixels.dtype == np.uint8

    def test_floats_read_as_floats_are_copied(self):
        raw = np.array([0.5, 0.25, 0.125, 1.0], dtype=np.float32).tobytes()
        pixels = immediate.pixels_to_float(raw, 1, 1, stored_as_float=True, floats=True)
        assert pixels[0, 0].tolist() == [0.5, 0.25, 0.125, 1.0]
        assert pixels.flags['OWNDATA']
