"""Smoke test: collector modules import cleanly and every feed exposes the same interface."""

import importlib

import pytest

FEEDS = ["openmeteo", "sachet", "imd", "news"]


def test_handler_imports():
    importlib.import_module("collector.handler")


@pytest.mark.parametrize("feed", FEEDS)
def test_feed_interface(feed):
    module = importlib.import_module(f"collector.feeds.{feed}")
    for name in ("fetch", "parse", "entry_count"):
        assert callable(getattr(module, name)), name
