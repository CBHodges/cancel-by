"""Notifier clock: logical Eastern day, DST-correct 08:00 schedule and lateness window (T_RECOVER)."""

from datetime import date, datetime, timedelta, timezone

import pytest

from cancelby_notifier.clock import is_late, logical_day_for, scheduled_instant, utc_iso
from notifier_support import et


def test_after_eight_belongs_to_same_day():
    assert logical_day_for(et(2027, 1, 9, 8, 0)) == date(2027, 1, 9)


def test_before_eight_belongs_to_previous_day():
    assert logical_day_for(et(2027, 1, 9, 7, 59)) == date(2027, 1, 8)


def test_logical_day_uses_eastern_not_utc():
    # 2027-01-10 03:00Z is 2027-01-09 22:00 ET.
    assert logical_day_for(datetime(2027, 1, 10, 3, 0, tzinfo=timezone.utc)) == date(2027, 1, 9)


def test_naive_time_rejected():
    with pytest.raises(ValueError):
        logical_day_for(datetime(2027, 1, 9, 9, 0))


@pytest.mark.parametrize("day, utc_hour", [
    (date(2027, 1, 9), 13), (date(2027, 3, 13), 13), (date(2027, 3, 14), 12),
    (date(2027, 11, 6), 12), (date(2027, 11, 7), 13),
])
def test_schedule_is_eight_eastern_across_dst(day, utc_hour):
    instant = scheduled_instant(day).astimezone(timezone.utc)
    assert (instant.date(), instant.hour, instant.minute) == (day, utc_hour, 0)


def test_dst_spring_boundary_logical_day():
    spring = datetime(2027, 3, 14, 12, 0, tzinfo=timezone.utc)
    assert logical_day_for(spring) == date(2027, 3, 14)
    assert logical_day_for(spring - timedelta(minutes=1)) == date(2027, 3, 13)


def test_dst_fall_boundary_logical_day():
    fall = datetime(2027, 11, 7, 13, 0, tzinfo=timezone.utc)
    assert logical_day_for(fall) == date(2027, 11, 7)
    assert logical_day_for(fall - timedelta(minutes=1)) == date(2027, 11, 6)


def test_lateness_window():
    assert not is_late(et(2027, 1, 9, 8, 15), date(2027, 1, 9))
    assert is_late(et(2027, 1, 9, 8, 16), date(2027, 1, 9))


def test_utc_iso_is_canonical():
    assert utc_iso(et(2027, 1, 9, 8, 0)) == "2027-01-09T13:00:00+00:00"
