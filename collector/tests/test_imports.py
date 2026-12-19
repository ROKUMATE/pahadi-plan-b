"""Smoke test: collector modules import cleanly and every feed exposes fetch/parse."""

import importlib

import pytest

FEEDS = ["openmeteo", "sachet", "imd", "news"]


def test_handler_imports():
    importlib.import_module("collector.handler")


@pytest.mark.parametrize("feed", FEEDS)
def test_feed_interface(feed):
    module = importlib.import_module(f"collector.feeds.{feed}")
    assert callable(module.fetch)
    assert callable(module.parse)
