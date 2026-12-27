"""Runs the whole lakehouse locally and writes what it found to a report."""

from __future__ import annotations

import time
from pathlib import Path

from facility_lakehouse import governance, migration, publish, search
from facility_lakehouse.local import Workspace
from facility_lakehouse.oracle import Oracle, same
from facility_lakehouse.semantics import access, create_local_views, questions
from facility_lakehouse.simulator import Simulator, deliver


def _table(headers: list[str], rows: list[list]) -> str:
    lines = [headers, ["---"] * len(headers), *rows]
    return "\n".join("| " + " | ".join(str(c) for c in line) + " |" for line in lines)


def _percent(value: float) -> str:
    return f"{100 * value:.1f}%"


def _cell(value: object) -> str:
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m")
    if isinstance(value, float):
        return _percent(value) if value <= 1 else f"{value:,.1f}"
    return str(value)


def run(workdir: Path, days: int, orders: int) -> tuple[str, bool]:
    """Returns the report, and whether every check passed."""
    workspace = Workspace(workdir)
    workspace.reset()
    world = Simulator(days, orders).run()
    faults = deliver(world, workspace.landing)
    workspace.stop(workspace.session())

    started = time.monotonic()
    workspace.run_pipeline()
    pipeline_seconds = time.monotonic() - started

    spark = workspace.session()
    oracle = Oracle(world.records)
    create_local_views(spark)
    quality = [r.asDict() for r in spark.table("ops.data_quality").collect()]
    rejected = spark.table("ops.quarantine").orderBy("dataset", "line").collect()

    def ask(sql: str) -> list[tuple]:
        return [tuple(r) for r in spark.sql(sql.replace("{catalog}.", "")).collect()]

    answers, naive = [], []
    for question in questions():
        actual, expected = ask(question["sql"]), oracle.answer(question["id"])
        answers.append((question, same(actual, expected)))
        if "naive" in question:
            wrong = dict(row[:2] for row in ask(question["naive"]["sql"]))
            naive.append((question, [(row[0], wrong[row[0]], row[1]) for row in actual]))

    silver = [
        spark.table(f"silver.{n}") for n in ("work_order_events", "sites", "holidays", "sla_terms")
    ]
    steps = migration.bridge(*silver)

    visible = []
    readers = [access()["operations_group"], *access()["clients"].values(), "someone-else"]
    for group in readers:
        create_local_views(spark, governance.read_as(spark, [group]))
        rows = ask(
            "SELECT client, MEASURE(work_orders) FROM {catalog}.semantics.sla_performance "
            "GROUP BY ALL ORDER BY client"
        )
        visible.append((group, rows))
    create_local_views(spark)

    first = publish.publish(spark, "retrieval", mask_people=False)
    second = publish.publish(spark, "retrieval", mask_people=False)
    notes = [r.asDict() for r in spark.table("retrieval.searchable_notes").collect()]
    text = "\n".join(n["content"] for n in notes).lower()
    known = {s[k].lower() for s in world.records["sites"]
             for k in ("contact_name", "contact_phone", "contact_email")}  # fmt: skip
    leaked = sum(value in text for value in known)
    designs = search.compare_designs(notes)
    workspace.stop(spark)

    passed = (
        all(ok for _, ok in answers)
        and leaked == 0
        and sum(q["rejected"] for q in quality) == faults["rejected"]
        and sum(q["duplicates"] for q in quality) == faults["repeated"]
        and not any(second.values())
    )
    sections = [
        "# Demo run",
        "Written by `facility demo`. All data is invented by the simulator. "
        f"{days} days, {orders:,} work orders, {len(world.records['zone_readings']):,} sensor "
        f"readings. The pipeline took {pipeline_seconds:.0f} seconds with open-source Spark on one "
        "machine.",
        "## Data contracts",
        f"The simulator repeated {faults['repeated']:,} records and damaged {faults['rejected']}.",
        _table(
            ["Source", "Received", "Accepted", "Repeated", "Rejected", "Fields not in contract"],
            [
                [
                    q["dataset"],
                    f"{q['received']:,}",
                    f"{q['accepted']:,}",
                    f"{q['duplicates']:,}",
                    q["rejected"],
                    ", ".join(q["unexpected_fields"]),
                ]
                for q in quality
            ],
        ),
        "Rejected records are kept with their reasons:",
        _table(
            ["Source", "Reason"],
            [
                [r["dataset"], r["violations"][0] + (", ..." if len(r["violations"]) > 1 else "")]
                for r in rejected
            ],
        ),
        "## From the old report to the contract",
        "Each row adds one contract rule to the rules above it.",
        _table(
            ["Rule added", "Orders rated", "Breached", "SLA", "Penalties (USD)", "Orders changed"],
            [
                [
                    s["step"],
                    f"{s['rated']:,}",
                    s["breached"],
                    _percent(s["sla"]),
                    f"{s['penalties_usd']:,.0f}",
                    s["orders_changed"] or "",
                ]
                for s in steps
            ],
        ),
        "## Business questions",
        "Each question runs against the metric views. The answer is compared with a separate "
        "calculation in plain Python.",
        _table(
            ["Question", "Matches"],
            [[q["question"], "yes" if ok else "**NO**"] for q, ok in answers],
        ),
        "### What a definition is worth",
        "The first column is SQL that looks reasonable but skips a business rule. It was written "
        "by hand to show the risk, and is not the output of any model.",
    ]
    for question, rows in naive:
        sections += [
            f"**{question['question']}** {question['naive']['mistake']}",
            _table(["", "Plausible SQL", "Metric view"], [[_cell(c) for c in row] for row in rows]),
        ]
    sections += [
        "## Who sees what",
        "The policy functions run here with a simulated group membership. Unity Catalog itself is "
        "not part of this test.",
        _table(
            ["Member of", "Work orders visible"],
            [
                [f"`{group}`", ", ".join(f"{c}: {n}" for c, n in rows) or "none"]
                for group, rows in visible
            ],
        ),
        "## Notes for search",
        f"{len(notes):,} notes were prepared. Of {len(known)} contact names, phone numbers and "
        f"email addresses in the client register, {leaked} remain in the text. The notes also "
        f"mention visitors who are in no register {world.visitor_mentions} times. The local run "
        "cannot catch those. On Databricks, `ai_mask` handles them.",
        f"Publishing wrote {sum(first.values()):,} rows the first time and "
        f"{sum(second.values())} when nothing had changed.",
        "Average number of results for a top-10 search, over five queries. A shared index that is "
        "filtered afterwards loses most of them:",
        _table(
            ["Client", "Shared index, filtered afterwards", "Fewest", "Index per client"],
            [
                [
                    d["client"],
                    f"{d['shared_then_filtered']:.1f}",
                    d["fewest"],
                    f"{d['own_index']:.1f}",
                ]
                for d in designs
            ],
        ),
    ]
    return "\n\n".join(sections) + "\n", passed
