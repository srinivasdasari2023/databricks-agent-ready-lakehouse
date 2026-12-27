"""Rates every work order against the contract that applied when it was raised."""

from __future__ import annotations

from dataclasses import dataclass

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from facility_lakehouse.frames import without
from facility_lakehouse.transform.clock import business_calendar, wall_seconds, with_position

# Contract clause: the clock stops only while the contractor waits for the client.
EXCUSED_PAUSES = ("awaiting_client_access", "awaiting_client_approval")


@dataclass(frozen=True)
class Rules:
    """The contract rules. Switching one off reproduces a mistake of the old report."""

    count_open_breaches: bool = True
    terms_at_creation: bool = True
    business_clock: bool = True
    excuse_client_pauses: bool = True
    count_reopened: bool = True


CONTRACT = Rules()
LEGACY = Rules(False, False, False, False, False)


def data_span(events: DataFrame) -> DataFrame:
    """The period that the data covers. Its end is "now" for orders that are still open.

    Using the wall clock instead would report breaches whenever the feed is late.
    """
    return events.agg(F.min("event_at").alias("first_at"), F.max("event_at").alias("last_at"))


def rate_work_orders(
    events: DataFrame,
    sites: DataFrame,
    holidays: DataFrame,
    sla_terms: DataFrame,
    rules: Rules = CONTRACT,
) -> DataFrame:
    span = data_span(events)
    calendar = business_calendar(sites, holidays, span)

    created = events.where("event_type = 'created'").select(
        "work_order_id", "site_id", "asset_type", "priority", F.col("event_at").alias("created_at")
    )
    history = events.select("work_order_id", "event_type", "event_at", "source_seq", "reason").join(
        created, "work_order_id"
    )
    if not rules.count_reopened:
        # The old report stops reading at the first completion.
        first_done = (
            history.where("event_type = 'completed'")
            .groupBy("work_order_id")
            .agg(F.min("event_at").alias("_done"))
        )
        until_done = history.join(first_done, "work_order_id", "left").where(
            "_done IS NULL OR event_at <= _done"
        )
        history = without(until_done, "_done")

    # Close the last interval of each order at the end of the data.
    now = created.crossJoin(span).select(
        "work_order_id",
        F.lit("now").alias("event_type"),
        F.col("last_at").alias("event_at"),
        F.lit(2**62).alias("source_seq"),
        F.lit(None).cast("string").alias("reason"),
        "site_id",
        "asset_type",
        "priority",
        "created_at",
    )
    timeline = with_position(history.unionByName(now), calendar, "event_at")

    intervals = _running_intervals(timeline, rules)
    rated = _elapsed(intervals).join(_milestones(timeline), "work_order_id")
    return _outcome(_with_terms(rated, sites, sla_terms, rules), rules)


def _running_intervals(timeline: DataFrame, rules: Rules) -> DataFrame:
    """Time between consecutive status changes, and whether the clock runs during it."""
    order = Window.partitionBy("work_order_id").orderBy("event_at", "source_seq")
    excused = F.col("reason").isin(*EXCUSED_PAUSES) & F.lit(rules.excuse_client_pauses)
    clock_runs = (
        F.when(F.col("event_type").isin("created", "resumed", "reopened"), True)
        .when(F.col("event_type") == "paused", ~F.coalesce(excused, F.lit(False)))
        .otherwise(False)
    )
    first_visit = F.min(F.when(F.col("event_type").isin("on_site", "completed"), F.col("event_at")))
    whole_order = Window.partitionBy("work_order_id")
    return (
        timeline.withColumn("_responded_at", first_visit.over(whole_order))
        # Arriving on site does not start or stop the clock.
        .where("event_type <> 'on_site'")
        .withColumn("_ends_at", F.lead("event_at").over(order))
        .withColumn("_ends_position", F.lead("open_position").over(order))
        .withColumn("_runs", clock_runs)
        .where("event_type <> 'now'")
    )


def _elapsed(intervals: DataFrame) -> DataFrame:
    wall = wall_seconds(F.col("event_at"), F.col("_ends_at"))
    opened = F.col("_ends_position") - F.col("open_position")
    runs = F.col("_runs")
    # An interval counts towards the response only if it ended before the technician arrived.
    # The one that was running at that moment is cut in _milestones.
    before = F.col("_responded_at").isNull() | (F.col("_ends_at") <= F.col("_responded_at"))
    during = runs & (F.col("event_at") <= F.col("_responded_at")) & ~before
    return intervals.groupBy("work_order_id").agg(
        F.sum(F.when(runs, wall).otherwise(0)).alias("_restore_wall"),
        F.sum(F.when(runs, opened).otherwise(0)).alias("_restore_open"),
        F.sum(F.when(runs & before, wall).otherwise(0)).alias("_response_wall"),
        F.sum(F.when(runs & before, opened).otherwise(0)).alias("_response_open"),
        F.max(F.when(during, F.col("event_at"))).alias("_cut_from"),
        F.max(F.when(during, F.col("open_position"))).alias("_cut_from_position"),
        F.sum(F.when(~runs & (F.col("event_type") == "paused"), wall).otherwise(0)).alias(
            "_excused_wall"
        ),
        F.sum(F.when(~runs & (F.col("event_type") == "paused"), opened).otherwise(0)).alias(
            "_excused_open"
        ),
    )


def _milestones(timeline: DataFrame) -> DataFrame:
    real = F.col("event_type") != "now"
    state_change = real & (F.col("event_type") != "on_site")
    order = F.struct("event_at", "source_seq")
    visit = F.when(F.col("event_type").isin("on_site", "completed"), F.col("event_at"))
    return timeline.groupBy("work_order_id").agg(
        F.first("site_id").alias("site_id"),
        F.first("asset_type").alias("asset_type"),
        F.first("priority").alias("priority"),
        F.first("created_at").alias("created_at"),
        F.max(F.when(F.col("event_type") == "created", F.col("local_date"))).alias("created_date"),
        F.min(visit).alias("responded_at"),
        F.min_by("open_position", visit).alias("_responded_position"),
        F.max_by(F.when(state_change, F.col("event_type")), F.when(state_change, order)).alias(
            "_last_state"
        ),
        F.max(F.when(F.col("event_type") == "completed", F.col("event_at"))).alias("_done_at"),
        F.count_if(F.col("event_type") == "reopened").alias("reopen_count"),
    )


def _with_terms(
    rated: DataFrame, sites: DataFrame, sla_terms: DataFrame, rules: Rules
) -> DataFrame:
    rated = rated.join(F.broadcast(sites.select("site_id", "client_id")), "site_id")
    if not rules.terms_at_creation:
        # The old report looks up today's contract, even for last year's work.
        newest = Window.partitionBy("client_id", "priority").orderBy(F.desc("valid_from"))
        current = sla_terms.withColumn("_n", F.row_number().over(newest)).where("_n = 1")
        return rated.join(
            F.broadcast(without(current, "_n", "valid_from", "valid_to")),
            ["client_id", "priority"],
            "left",
        )
    in_force = (
        (F.col("w.client_id") == F.col("t.client_id"))
        & (F.col("w.priority") == F.col("t.priority"))
        & (F.col("w.created_date") >= F.col("t.valid_from"))
        & (F.col("w.created_date") <= F.coalesce(F.col("t.valid_to"), F.lit("9999-12-31")))
    )
    return (
        rated.alias("w")
        .join(F.broadcast(sla_terms.alias("t")), in_force, "left")
        .select("w.*", "t.clock", "t.response_hours", "t.restore_hours", "t.penalty_usd")
    )


def _outcome(df: DataFrame, rules: Rules) -> DataFrame:
    business = (F.col("clock") == "business") & F.lit(rules.business_clock)

    def on_clock(name: str) -> F.Column:
        return F.when(business, F.col(f"{name}_open")).otherwise(F.col(f"{name}_wall"))

    cut_open = F.col("_responded_position") - F.col("_cut_from_position")
    cut_wall = wall_seconds(F.col("_cut_from"), F.col("responded_at"))
    cut = F.coalesce(F.when(business, cut_open).otherwise(cut_wall), F.lit(0))
    status = (
        F.when(F.col("_last_state") == "completed", "completed")
        .when(F.col("_last_state") == "cancelled", "cancelled")
        .otherwise("open")
    )

    def rate(hours: str, target: str, finished: F.Column) -> F.Column:
        late = F.col(hours) > F.col(target)
        return (
            F.when(F.col("status") == "cancelled", "excluded")
            .when(F.col("clock").isNull(), "no_terms")
            .when(finished & late, "breached")
            .when(finished, "met")
            .when(late & F.lit(rules.count_open_breaches), "breached")
            .otherwise("pending")
        )

    return (
        df.withColumn("status", status)
        .withColumn("restored_at", F.when(F.col("status") == "completed", F.col("_done_at")))
        .withColumn("restore_hours_used", on_clock("_restore") / 3600)
        .withColumn("response_hours_used", (on_clock("_response") + cut) / 3600)
        .withColumn("excused_hours", on_clock("_excused") / 3600)
        .withColumn(
            "restore_outcome",
            rate("restore_hours_used", "restore_hours", F.col("status") == "completed"),
        )
        .withColumn(
            "response_outcome",
            rate("response_hours_used", "response_hours", F.col("responded_at").isNotNull()),
        )
        .withColumn(
            "penalty_owed_usd",
            F.when(F.col("restore_outcome") == "breached", F.col("penalty_usd"))
            .otherwise(0)
            .cast("decimal(12,2)"),
        )
        .select(
            "work_order_id",
            "client_id",
            "site_id",
            "asset_type",
            "priority",
            "status",
            "created_at",
            "created_date",
            "responded_at",
            "restored_at",
            F.col("clock").alias("sla_clock"),
            F.col("response_hours").alias("response_target_hours"),
            "response_hours_used",
            "response_outcome",
            F.col("restore_hours").alias("restore_target_hours"),
            "restore_hours_used",
            "restore_outcome",
            "excused_hours",
            F.col("reopen_count").cast("int").alias("reopen_count"),
            "penalty_owed_usd",
        )
    )
