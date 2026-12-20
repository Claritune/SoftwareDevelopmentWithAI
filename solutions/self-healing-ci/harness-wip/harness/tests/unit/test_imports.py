"""Every module imports (stubs included), so the CLI and workers share one API surface."""

from __future__ import annotations

import importlib
import pkgutil

import heal


def test_all_modules_import():
    names = [m.name for m in pkgutil.walk_packages(heal.__path__, "heal.")]
    assert len(names) > 40
    for name in names:
        importlib.import_module(name)
