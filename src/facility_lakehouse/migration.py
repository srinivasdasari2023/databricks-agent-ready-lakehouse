"""Explains, rule by rule, why the new SLA figure differs from the old report.

Replacing a report that people know fails when nobody can say why the numbers moved. This runs
the old definition, then adds one contract rule at a time until it is the governed definition.
"""

from __future__ import annotations

from dataclasses import replace

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from facility_lakehouse.transform.work_orders import LEGACY, rate_work_orders

STEPS = (
    ("Old report", None),
    ("Count open orders that are already late", "count_open_breaches"),
    ("Use the contract in force when the order was raised", "terms_at_creation"),
    ("Count opening hours only, where the contract says so", "business_clock"),
    ("Stop the clock while waiting for the client", "excuse_client_pauses"),
    ("Count until the fix holds, not until the first attempt", "count_reopened"),
)


def bridge(
    events: DataFrame, sites: DataFrame, holidays: DataFrame, terms: DataFrame
) -> list[dict]:
    rules, rows, previous = LEGACY, [], None
    for label, rule in STEPS:
        if rule:
            rules = replace(rules, **{rule: True})
        rated = rate_work_orders(events, sites, holidays, terms, rules)
        outcomes = {
            r["work_order_id"]: r
            for r in rated.select(
                "work_order_id", "restore_outcome", F.col("penalty_owed_usd").alias("penalty")
            ).collect()
        }
        results = [r["restore_outcome"] for r in outcomes.values()]
        met, breached = results.count("met"), results.count("breached")
        changed = sum(
            r["restore_outcome"] != previous[key]["restore_outcome"] for key, r in outcomes.items()
        ) if previous else 0  # fmt: skip
        rows.append(
            {
                "step": label,
                "rated": met + breached,
                "breached": breached,
                "sla": met / (met + breached),
                "penalties_usd": float(sum(r["penalty"] for r in outcomes.values())),
                "orders_changed": changed,
            }
        )
        previous = outcomes
    return rows
