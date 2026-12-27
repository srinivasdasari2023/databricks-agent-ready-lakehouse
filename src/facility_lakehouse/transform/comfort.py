"""Zone comfort during opening hours, without trusting dead or stuck sensors."""

from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from facility_lakehouse.frames import without
from facility_lakehouse.transform.clock import business_calendar

READINGS_PER_HOUR = 4
# Air temperature never repeats to two decimals for three hours. A sensor that does is stuck.
STUCK_AFTER = 12


def flag_stuck(readings: DataFrame) -> DataFrame:
    """Add ``is_stuck`` to each reading in a run of STUCK_AFTER or more identical values."""
    by_time = Window.partitionBy("zone_id").orderBy("read_at")
    changed = ~F.col("temperature_c").eqNullSafe(F.lag("temperature_c").over(by_time))
    run = Window.partitionBy("zone_id", "_run")
    flagged = (
        readings.withColumn("_changed", changed.cast("int"))
        .withColumn("_run", F.sum("_changed").over(by_time))
        .withColumn("is_stuck", F.count("*").over(run) >= STUCK_AFTER)
    )
    return without(flagged, "_changed", "_run")


def zone_hours(
    readings: DataFrame, zones: DataFrame, sites: DataFrame, holidays: DataFrame
) -> DataFrame:
    """One row per zone and opening hour, including hours in which no reading arrived."""
    span = readings.agg(F.min("read_at").alias("first_at"), F.max("read_at").alias("last_at"))
    calendar = business_calendar(sites, holidays, span).where("is_open")
    hour_start = F.to_utc_timestamp(
        F.to_timestamp(F.col("local_date")) + F.make_dt_interval(hours=F.col("local_hour")),
        F.col("timezone"),
    )
    hours = (
        calendar.withColumn(
            "local_hour",
            F.explode(F.sequence(F.col("opens_at_hour"), F.col("closes_at_hour") - 1)),
        )
        .withColumn("hour_start", hour_start)
        .crossJoin(F.broadcast(span))
        .where(
            (F.col("hour_start") >= F.col("first_at"))
            & (F.col("hour_start") + F.expr("INTERVAL 45 MINUTES") <= F.col("last_at"))
        )
        .join(F.broadcast(sites.select("site_id", "client_id")), "site_id")
        .join(F.broadcast(zones), "site_id")
        .select(
            "client_id",
            "site_id",
            "zone_id",
            "zone_name",
            "local_date",
            "local_hour",
            "hour_start",
            "min_c",
            "max_c",
        )
    )
    # Buildings in India sit on a half-hour offset, so their local hours start at :30 UTC.
    half_hour = F.when(F.minute("hour_start") == 30, 30).otherwise(0)
    hours = hours.withColumn("_offset", half_hour)
    offsets = hours.select("zone_id", "_offset").distinct()
    measured = (
        flag_stuck(readings)
        .join(F.broadcast(offsets), "zone_id")
        .withColumn(
            "hour_start",
            F.date_trunc("hour", F.col("read_at") - F.make_dt_interval(mins=F.col("_offset")))
            + F.make_dt_interval(mins=F.col("_offset")),
        )
        .select("zone_id", "hour_start", "temperature_c", "is_stuck")
    )
    usable = F.col("temperature_c").isNotNull() & ~F.col("is_stuck")
    comfortable = usable & F.col("temperature_c").between(F.col("min_c"), F.col("max_c"))
    keys = ["client_id", "site_id", "zone_id", "zone_name", "local_date", "local_hour"]
    return (
        without(hours, "_offset")
        .join(measured, ["zone_id", "hour_start"], "left")
        .groupBy(*keys)
        .agg(
            F.lit(READINGS_PER_HOUR).alias("expected_readings"),
            F.count_if(usable).cast("int").alias("usable_readings"),
            F.count_if(comfortable).cast("int").alias("comfortable_readings"),
            F.count_if(F.col("is_stuck")).cast("int").alias("stuck_readings"),
        )
    )
