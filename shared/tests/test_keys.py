from datetime import date, datetime

import pytest

from shared import keys

IST_EVENING = datetime.fromisoformat("2026-12-26T17:10:00+05:30")


def test_key_formats():
    assert keys.trip_pk("fam") == "TRIP#fam"
    assert keys.meta_sk() == "META"
    assert keys.day_sk(date(2026, 12, 27)) == "DAY#2026-12-27"
    assert keys.seg_pk("ATN-SIS") == "SEG#ATN-SIS"
    assert keys.sig_sk(IST_EVENING, "abc") == "SIG#2026-12-26T11:40:00Z#abc"
    assert keys.decision_sk(IST_EVENING) == "DECISION#2026-12-26T11:40:00Z"
    assert keys.draft_sk("d1") == "DRAFT#d1"
    assert keys.seen_pk("abc") == "SEEN#abc"
    assert (keys.TABLE_NAME_ENV, keys.BUCKET_ENV) == ("PPB_TABLE", "PPB_BUCKET")


def test_time_keys_sort_chronologically_across_offsets():
    earlier_ist = datetime.fromisoformat("2026-12-26T17:00:00+05:30")  # 11:30Z
    later_utc = datetime.fromisoformat("2026-12-26T11:35:00+00:00")
    assert keys.decision_sk(earlier_ist) < keys.decision_sk(later_utc)


def test_naive_timestamps_rejected():
    with pytest.raises(ValueError):
        keys.decision_sk(datetime(2026, 12, 26, 17, 10))


def test_weather_keys():
    assert keys.wx_sk(IST_EVENING) == "WX#2026-12-26T11:40:00Z"
    assert keys.wxtrig_sk("ATN-SIS") == "WXTRIG#ATN-SIS"
    assert keys.WX_TTL_DAYS == 3


def test_ttl_in():
    assert keys.ttl_in(3, now=IST_EVENING) == int(IST_EVENING.timestamp()) + 3 * 86400
    assert keys.ttl_in(1) > int(datetime.now().timestamp())
    with pytest.raises(ValueError):
        keys.ttl_in(1, now=datetime(2026, 12, 26))


def test_run_sk_is_utc_and_sorts_chronologically():
    from datetime import UTC, datetime, timedelta, timezone

    ist = timezone(timedelta(hours=5, minutes=30))
    assert keys.run_sk(datetime(2026, 12, 19, 15, 30, tzinfo=ist)) == "RUN#2026-12-19T10:00:00Z"
    assert keys.run_sk(datetime(2026, 12, 19, 9, tzinfo=UTC)) < keys.run_sk(
        datetime(2026, 12, 19, 10, tzinfo=UTC)
    )
