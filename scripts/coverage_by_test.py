"""The pytest plugin of ``coverage_pass.py --by-test``: each test is the context of the lines it runs.

In pytest's own process the running measurement changes context at each test.  A process a test starts measures itself with the
context of ``COVERAGE_TEST``, which ``coverage.rc`` names.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import coverage
import pytest


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_protocol(item: Any) -> Iterator[None]:
    name = item.nodeid.split('@')[0]    # a loadgroup run ends the id with the test's group
    os.environ['COVERAGE_TEST'] = name
    measuring = coverage.Coverage.current()
    if measuring is not None:
        measuring.switch_context(name)
    try:
        return (yield)
    finally:
        os.environ.pop('COVERAGE_TEST', None)
        if measuring is not None:
            measuring.switch_context('')
