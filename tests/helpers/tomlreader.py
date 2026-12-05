"""``tomllib`` on every Python the engine supports.

The standard library has it from 3.11; 3.10 has the same reader as ``tomli``, which the ``dev``
extra installs there. A test reads TOML as ``from tests.helpers.tomlreader import tomllib``.
"""
import sys

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

__all__ = ['tomllib']
