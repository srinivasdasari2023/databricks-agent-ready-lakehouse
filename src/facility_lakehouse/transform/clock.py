"""Contract time: how many seconds of a service-level clock pass between two moments.

A business-hours clock runs only while the building is open. Expanding every interval into days
or hours is the obvious way to count that time, and it multiplies the data. Instead, each
building gets a running total of open seconds. A moment then has a position on that running
total, and elapsed time is one subtraction, however long the interval is.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from facility_lakehouse.frames import without

FRIDAY = 4  # weekday() counts from Monday = 0


def business_calendar(sites: DataFrame, holidays: DataFrame, span: DataFrame) -> DataFrame:
    """One row per building and local day. ``span`` has one row: first_at and last_at, in UTC."""
    # A local date can be a day away from the UTC date, so pad both ends.
    days = span.select(
        F.explode(
            F.sequence(F.date_sub(F.to_date("first_at"), 1), F.date_add(F.to_date("last_at"), 1))
        ).alias("local_date")
    )
    closed = holidays.select(
        "country", F.col("holiday_date").alias("local_date"), F.lit(1).alias("h")
    )
    is_open = F.col("h").isNull() & (F.weekday("local_date") <= FRIDAY)
    earlier_days = (
        Window.partitionBy("site_id")
        .orderBy("local_date")
        .rowsBetween(Window.unboundedPreceding, -1)
    )
    calendar = (
        sites.select("site_id", "country", "timezone", "opens_at_hour", "closes_at_hour")
        .crossJoin(days)
        .join(closed, ["country", "local_date"], "left")
        .withColumn("is_open", is_open)
        .withColumn(
            "open_seconds",
            F.when(is_open, (F.col("closes_at_hour") - F.col("opens_at_hour")) * 3600).otherwise(0),
        )
        .withColumn(
            "open_seconds_before",
            F.coalesce(F.sum("open_seconds").over(earlier_days), F.lit(0)),
        )
    )
    return without(calendar, "h", "country")


def with_position(moments: DataFrame, calendar: DataFrame, at: str) -> DataFrame:
    """Add ``open_position``: open seconds in the building from the calendar start until ``at``."""
    day = F.broadcast(calendar)
    zones = F.broadcast(calendar.select("site_id", "timezone").distinct())
    local = moments.join(zones, "site_id").withColumn(
        "_local", F.from_utc_timestamp(at, F.col("timezone"))
    )
    second_of_day = F.hour("_local") * 3600 + F.minute("_local") * 60 + F.second("_local")
    into_day = F.greatest(
        F.lit(0), F.least(second_of_day - F.col("opens_at_hour") * 3600, F.col("open_seconds"))
    )
    placed = (
        without(local.withColumn("local_date", F.to_date("_local")), "timezone")
        .join(day, ["site_id", "local_date"])
        .withColumn("open_position", F.col("open_seconds_before") + into_day)
    )
    return without(
        placed,
        "_local",
        "timezone",
        "opens_at_hour",
        "closes_at_hour",
        "is_open",
        "open_seconds",
        "open_seconds_before",
    )


def wall_seconds(start: Column, end: Column) -> Column:
    return F.unix_timestamp(end) - F.unix_timestamp(start)
