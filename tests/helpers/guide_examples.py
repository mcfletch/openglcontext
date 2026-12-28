"""Loads the example scripts of the rendering guide (``docs/guide/examples``) so a test can call what a page shows."""
from __future__ import annotations

import importlib.util
import pathlib
import sys
from types import ModuleType

EXAMPLES = pathlib.Path(__file__).resolve().parents[2] / 'docs' / 'guide' / 'examples'


def load(name: str) -> ModuleType:
    """The module of ``docs/guide/examples/<name>.py``, imported once under the name ``guide_example_<name>``."""
    key = 'guide_example_' + name
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, EXAMPLES / (name + '.py'))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module
