"""Measures two ways to count opening hours between two moments.

    uv run python benchmarks/clock.py

"Expand" turns every interval into one row per day and adds up the overlaps. "Position" is what
the pipeline does: two lookups on a running total and one subtraction. Both must give the same
answer, and the script fails if they do not.
"""

from __future__ import annotations

import argparse
import statistics
import tempfile
import time
from pathlib import Path

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from facility_lakehouse.local import Workspace
from facility_lakehouse.transform.clock import business_calendar, with_position


def expand(intervals: DataFrame, calendar: DataFrame) -> DataFrame:
    start, end = (F.from_utc_timestamp(name, F.col("timezone")) for name in ("start_at", "end_at"))
    zones = F.broadcast(calendar.select("site_id", "timezone").distinct())
    days = (
        intervals.join(zones, "site_id")
        .select("id", "site_id", start.alias("s"), end.alias("e"))
        .withColumn("local_date", F.explode(F.sequence(F.to_date("s"), F.to_date("e"))))
        .join(F.broadcast(calendar.where("is_open")), ["site_id", "local_date"])
    )
    midnight = F.unix_timestamp(F.to_timestamp("local_date"))
    opens = midnight + F.col("opens_at_hour") * 3600
    closes = midnight + F.col("closes_at_hour") * 3600
    overlap = F.least(F.unix_timestamp("e"), closes) - F.greatest(F.unix_timestamp("s"), opens)
    return days.groupBy("id").agg(F.sum(F.greatest(F.lit(0), overlap)).alias("open_seconds"))


def position(intervals: DataFrame, calendar: DataFrame) -> DataFrame:
    started = with_position(intervals, calendar, "start_at").withColumnRenamed(
        "open_position", "start_position"
    )
    started = started.selectExpr("* EXCEPT (local_date)")
    ended = with_position(started, calendar, "end_at")
    return ended.select(
        "id", (F.col("open_position") - F.col("start_position")).alias("open_seconds")
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=400_000)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as folder:
        workspace = Workspace(Path(folder))
        workspace.configure()
        spark = workspace.session()
        sites = spark.sql(
            "SELECT concat('S', id) AS site_id, 'GB' AS country, 'Europe/London' AS timezone, "
            "8 AS opens_at_hour, 18 AS closes_at_hour FROM range(200)"
        )
        holidays = spark.sql("SELECT 'GB' AS country, DATE'2025-12-25' AS holiday_date")
        span = spark.sql(
            "SELECT TIMESTAMP'2025-01-01' AS first_at, TIMESTAMP'2026-12-31' AS last_at"
        )
        calendar = business_calendar(sites, holidays, span).localCheckpoint()

        print(f"{args.rows:,} intervals, median of {args.runs} runs, seconds\n")
        print("| Average length | Expand | Position |\n|---|---|---|")
        for days in (2, 30, 180):
            seconds = days * 2 * 86400
            intervals = (
                spark.range(args.rows, numPartitions=8)
                .withColumn("site_id", F.expr("concat('S', id % 200)"))
                .withColumn("start_at", F.expr(
                    "timestamp_seconds(1735732800 + pmod(xxhash64(id), 31536000))"))
                .withColumn("end_at", F.expr(
                    f"timestamp_seconds(unix_timestamp(start_at) "
                    f"+ pmod(xxhash64(id, 1), {seconds}))"))
                .localCheckpoint()
            )  # fmt: skip
            both = (
                expand(intervals, calendar)
                .withColumnRenamed("open_seconds", "x")
                .join(position(intervals, calendar), "id", "right")
            )
            if both.where("coalesce(x, 0) <> open_seconds").count():
                raise SystemExit("The two methods disagree.")

            def clock(method, intervals=intervals) -> float:
                times = []
                for _ in range(args.runs):
                    begin = time.monotonic()
                    method(intervals, calendar).agg(F.sum("open_seconds")).collect()
                    times.append(time.monotonic() - begin)
                return statistics.median(times)

            print(f"| {days} days | {clock(expand):.2f} | {clock(position):.2f} |", flush=True)
        workspace.stop(spark)


if __name__ == "__main__":
    main()
