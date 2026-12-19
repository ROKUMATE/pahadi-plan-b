"""Smoke test: agent modules import cleanly (catches broken stubs/deps early)."""

import importlib

import pytest


@pytest.mark.parametrize(
    "module",
    [
        "agent.app",
        "agent.tools",
        "agent.scoring",
        "agent.pipeline",
        "agent.prompts",
        "agent.places",
    ],
)
def test_imports(module):
    importlib.import_module(module)
