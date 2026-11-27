"""Which lighting options a backend and a context can run, and the settings page that shows the rest dimmed (no GL)."""
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import optionsupport
from OpenGLContext.ui import generate


def test_a_full_desktop_context_runs_everything():
    assert optionsupport.unavailable('gl', True, 8, 8) == {}


def test_webgpu_cannot_run_the_options_that_read_the_g_buffer_or_time_the_frame():
    found = optionsupport.unavailable('webgpu')
    assert 'ambientOcclusion' in found and 'screenSpaceGI' in found and 'dynamicResolution' in found
    assert 'temporalAA' not in found and 'renderScale' not in found


def test_a_context_that_cannot_render_to_float_targets_loses_every_option_that_draws_into_one():
    found = optionsupport.unavailable('gles', False)
    assert {'temporalAA', 'renderScale', 'ambientOcclusion', 'screenSpaceReflections', 'screenSpaceGI',
            'dynamicResolution'} <= set(found)
    assert 'depthPrepass' not in found


def test_a_context_with_four_draw_buffers_loses_the_options_that_read_the_g_buffer_and_keeps_temporal_ones():
    found = optionsupport.unavailable('gles', True, 4, 4)
    assert set(optionsupport.G_BUFFER_OPTIONS) <= set(found)
    assert 'temporalAA' not in found
    assert '4' in found['ambientOcclusion']


def test_the_settings_page_dims_an_unavailable_option_and_says_why():
    page = generate.page_for(ContextDefinition(), include=['ambientOcclusion', 'temporalAA'],
                             unavailable={'ambientOcclusion': 'WebGPU draws no G-buffer'})
    widgets = {child.name: child for child in page.children}
    assert not widgets['ambientOcclusion'].enabled
    assert widgets['temporalAA'].enabled
    assert 'WebGPU draws no G-buffer' in widgets['ambientOcclusion.label'].text
    assert 'WebGPU' not in widgets['temporalAA.label'].text
