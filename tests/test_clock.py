import random
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from conftest import SITE
from pyspark.sql import functions as F

from facility_lakehouse.transform.clock import business_calendar, with_position

SITES = [
    SITE,
    SITE | {"site_id": "S2", "country": "IN", "timezone": "Asia/Kolkata", "opens_at_hour": 7},
    SITE | {"site_id": "S3", "country": "AE", "timezone": "Asia/Dubai", "closes_at_hour": 24},
]
HOLIDAYS = [{"country": "IN", "holiday_date": "2026-10-02", "holiday_name": "Holiday"}]


def open_minutes(site: dict, start: datetime, end: datetime) -> int:
    """Counts minute by minute. Slow, and too simple to be wrong."""
    zone, total = ZoneInfo(site["timezone"]), 0
    while start < end:
        local = start.astimezone(zone)
        holiday = (site["country"], local.date().isoformat()) == ("IN", "2026-10-02")
        in_hours = site["opens_at_hour"] <= local.hour < site["closes_at_hour"]
        total += local.weekday() < 5 and not holiday and in_hours
        start += timedelta(minutes=1)
    return total


def test_open_time_matches_a_minute_by_minute_count(spark, silver):
    # The period includes the end of British summer time, a holiday and several weekends.
    rng, rows = random.Random(3), []
    first = datetime(2026, 9, 28, tzinfo=UTC)
    for number in range(60):
        start = first + timedelta(minutes=rng.randrange(30 * 1440))
        end = start + timedelta(minutes=rng.randrange(6 * 1440))
        rows.append((number, rng.choice(SITES)["site_id"], start, end))
    span = spark.createDataFrame(
        [(first, first + timedelta(days=40))], "first_at TIMESTAMP, last_at TIMESTAMP"
    )
    calendar = business_calendar(silver("sites", SITES), silver("holidays", HOLIDAYS), span)
    moments = spark.createDataFrame(
        [(n, s, at) for n, s, *ends in rows for at in ends], "id INT, site_id STRING, at TIMESTAMP"
    )
    elapsed = (
        with_position(moments, calendar, "at")
        .groupBy("id")
        .agg((F.max("open_position") - F.min("open_position")).alias("seconds"))
    )
    actual = {r["id"]: r["seconds"] / 60 for r in elapsed.collect()}
    sites = {s["site_id"]: s for s in SITES}
    assert actual == {n: open_minutes(sites[s], start, end) for n, s, start, end in rows}
