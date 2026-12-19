"""Smoke test: api modules import cleanly (catches broken stubs/deps early)."""

import importlib

import pytest


@pytest.mark.parametrize("module", ["api.handler", "api.telegram", "api.ses"])
def test_imports(module):
    importlib.import_module(module)
