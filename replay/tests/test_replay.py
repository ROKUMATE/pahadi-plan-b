"""Replay seed + shift (offline)."""

from datetime import UTC, datetime, timedelta

import pytest

import replay.replay as r
from shared.corridor import SEGMENT_BY_ID

NOW = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)


def test_items_are_valid_original_replay_items():
    items = r.load_items()
    assert len(items) == 4
    for item in items:
        assert item.feed == "replay" and item.url is None and item.summary
        assert set(item.matched_segments) <= set(SEGMENT_BY_ID)
    assert len({i.item_id for i in items}) == 4


def test_shift_moves_items_into_the_last_20_minutes():
    items = r.load_items()
    payload = r.shift(items, NOW)
    published = [i.published for i in payload.new_items]
    assert published == sorted(published)
    assert published[0] == NOW - timedelta(minutes=20)
    assert published[-1] == NOW - timedelta(minutes=5)
    assert payload.trigger == "replay" and payload.replay is True
    assert payload.trip_id == "fam-manali-dec26"
    assert {i.title for i in payload.new_items} == {i.title for i in items}
    assert not {i.item_id for i in payload.new_items} & {i.item_id for i in items}  # re-dated ids


def test_shift_ids_change_per_run_so_the_collector_never_dedupes_them():
    items = r.load_items()
    first = r.shift(items, NOW)
    second = r.shift(items, NOW + timedelta(hours=1))
    assert not {i.item_id for i in first.new_items} & {i.item_id for i in second.new_items}


def test_cli_requires_local():
    with pytest.raises(SystemExit):
        r.main([])


def test_cli_local_runs_pipeline(tmp_path, monkeypatch, capsys):
    from agent import pipeline

    titles = []

    def fake_extract(item, now, use_browser):
        titles.append(item.title)
        result = pipeline.ExtractionResult(is_road_status_report=False, reason="test")
        return result, pipeline.Usage("fake")

    monkeypatch.setattr(r, "LOCAL_DIR", tmp_path)
    monkeypatch.setattr(pipeline, "extract_item", fake_extract)
    assert r.main(["--local", "--demo-dates", "--notify", "print"]) == 0
    assert len(titles) == 4
    assert "Agent run for fam-manali-dec26 (trigger=replay)" in capsys.readouterr().out
