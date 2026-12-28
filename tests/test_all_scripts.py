"""Comprehensive subprocess tests for all OpenGLContext test scripts.

This module runs all test scripts in subprocesses with:
- Platform/library detection for conditional skipping
- Traceback detection in stderr for error reporting
- Coverage collection from subprocess runs
- Timeout handling for hung processes
- Visual regression testing with image capture
- HTML report generation with side-by-side comparisons

Scripts are categorized by their requirements:
- wxPython: Requires wx module
- Pygame: Requires pygame module
- Windows-specific (WGL): Requires Windows platform
- GLUT-specific: Requires GLUT/freeglut
- General: Should work on any platform with OpenGL

The suite draws with the API ``OPENGLCONTEXT_API`` names, and skips under it
the scripts that cannot run there (:mod:`OpenGLContext.testing.scriptapi`).
Where the variable is unset, a script runs as it does from a shell: on the API it
declares, and otherwise on the default, ``vulkan`` on Windows and Linux (``gl``
where Vulkan is unusable) and ``gl`` elsewhere. Each is compared with the same
reference image.

Visual Regression:
- Each test captures a screenshot after rendering
- Screenshots are compared against reference images (if available)
- Tests can be marked with @pytest.mark.expect_visual_diff for randomized output
- The reference images are drawn on a GPU: on a CPU rasteriser each script is
  run and checked for failures, and its comparison is skipped
- An HTML report is generated at tests/report.html
"""

import os
import traceback
from pathlib import Path

import pytest

from OpenGLContext.testing.plugin import skip_without_gpu
from tests.helpers.script_suite import (
    _ALL_TEST_SCRIPTS,
    _SCRIPT_PARAMS,
    NON_VISUAL_SCRIPTS,
    RANDOMIZED_SCRIPTS,
    REPORT_PATH,
    SKIP_SCRIPTS,
    _run_script,
    _run_visual_test,
    _test_results,
    generate_html_report,
    get_script_timeout,
    record_script,
    should_skip_script,
    tolerance_for,
    use_rays,
    use_results,
    verdict_of,
)


@pytest.fixture(scope='session', autouse=True)
def script_results(request):
    """Where ``--script-results`` leaves the frames, and ``--script-rays``, for the session"""
    use_results(request.config.getoption('--script-results'))
    if request.config.getoption('--script-rays'):
        use_rays()


@pytest.mark.visual
class TestScripts:
    """Run every test script once; capture + compare an image when it renders.

    This single runner supersedes the former TestScriptCategories / TestAllScripts
    / TestVisualRegression, which each independently subprocess-launched nearly the
    same script list 2-3x per session. Visual scripts (everything
    not in NON_VISUAL_SCRIPTS) go through the image-capturing regression path;
    non-visual scripts are just run and checked for tracebacks.

    Run with: pytest tests/test_all_scripts.py -v
    The HTML report is written to tests/report.html.
    """

    def test_count_scripts(self):
        """Sanity: a reasonable number of scripts was discovered."""
        assert len(_ALL_TEST_SCRIPTS) > 50, (
            f"Expected 50+ scripts, found {len(_ALL_TEST_SCRIPTS)}")

    def test_every_tutorial_script_is_run(self):
        """A tutorial's page says its script runs as it stands; this runs it."""
        from docbuild import tutorials  # noqa: PLC0415 the docs build's index of them, wanted by this test alone

        collected = {path.resolve() for path in _ALL_TEST_SCRIPTS}
        missing = [
            script
            for path in tutorials.PATHS
            for script in path.sources()
            if Path(script).resolve() not in collected
            and os.path.basename(script) not in SKIP_SCRIPTS
        ]
        assert missing == []

    @pytest.mark.parametrize('script_path', _SCRIPT_PARAMS)
    def test_script(self, script_path):
        """Run one script; visual scripts also capture and regress an image."""
        found = {}
        try:
            self.run_script(script_path, found)
        except pytest.skip.Exception as reason:
            # A script that ran and was not compared keeps its frame, beside the reason.
            record_script(script_path, 'SKIPPED', str(reason), found.get('result'))
            raise
        except (Exception, pytest.fail.Exception) as error:
            verdict, detail = verdict_of(found['result']) if 'result' in found else ('ERROR', '')
            record_script(script_path, verdict, detail or str(error).strip().splitlines()[-1], found.get('result'))
            raise
        if 'result' in found:
            record_script(script_path, *verdict_of(found['result']), found['result'])
        else:
            record_script(script_path, 'RAN')

    @staticmethod
    def run_script(script_path, found):
        """Run the script and raise what is wrong with it; ``found`` is given the ``result`` of a visual one."""
        script_name = script_path.name

        skip_reason = should_skip_script(script_path)
        if skip_reason:
            pytest.skip(skip_reason)

        timeout = get_script_timeout(script_name)

        if script_name in NON_VISUAL_SCRIPTS:
            # No graphical output to capture; just run and check for tracebacks.
            _run_script(script_path, timeout=timeout)
            return

        result = _run_visual_test(
            script_path,
            timeout=timeout,
            expect_visual_diff=script_name in RANDOMIZED_SCRIPTS,
            capture_image=True,
        )
        found['result'] = result
        if result.status == 'skip':
            pytest.skip(
                f"{script_name} needs an extension this driver does not have: "
                f"{result.stdout.strip().splitlines()[-1:]}"
            )
        if result.status == 'fail':
            if result.traceback:
                pytest.fail(f"Script produced traceback:\n{result.traceback}")
            pytest.fail(f"Script failed with return code {result.returncode}")
        elif result.status == 'error':
            pytest.fail(f"Script error: {result.stderr}")
        elif result.status == 'no_capture':
            pytest.fail(
                f"{script_name} was asked for a capture and wrote none, so "
                f"nothing was compared; the script's own output says why:"
                f"\n{result.stderr[-2000:]}")
        if result.reference_image is not None:
            skip_without_gpu('the script ran, and its reference image was drawn on a GPU')
        if result.status == 'visual_diff':
            # A reference image existed and the render no longer matches it within
            # tolerance. This is a real regression.
            stats = result.comparison_stats or {}
            pytest.fail(
                f"Visual regression for {script_name}: "
                f"{stats.get('percent_different', '?')}% of pixels differ "
                f"(tolerance {tolerance_for(script_name)}%); see {result.diff_image}")



# =============================================================================
# Pytest Hooks for Report Generation
# =============================================================================

def pytest_configure(config):
    """Register custom markers."""
    config.addinivalue_line(
        "markers", "expect_visual_diff: marks tests where visual differences are expected"
    )


@pytest.fixture(scope="session", autouse=True)
def generate_report_on_finish():
    """Generate HTML report after all tests complete."""
    yield
    # This runs after all tests in the session
    if _test_results:
        try:
            generate_html_report(_test_results, REPORT_PATH)
        except Exception as e:  # noqa: BLE001 a report that cannot be written does not fail the run it reports on
            traceback.print_exc()
            print(f"Failed to generate HTML report: {e}")
