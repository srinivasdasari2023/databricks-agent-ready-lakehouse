"""The Genie Agent as code, built from the metric views and the checked questions."""

from __future__ import annotations

import hashlib

from facility_lakehouse.semantics import METRIC_VIEWS, metric_view, questions

INSTRUCTIONS = [
    "Use only the measures of the metric views, through MEASURE(). Never rebuild a formula.",
    "SLA means the restore SLA unless the question is about response or arrival.",
    "Whenever you report comfort, report sensor coverage next to it, and warn when coverage is "
    "below 90%.",
    "The data ends at the last event received, which may be earlier than today. State the period.",
    "You cannot see individual technician notes. Say so when a question needs them.",
]
FILTER_DIMENSIONS = {"client", "site", "city", "asset_type", "priority", "zone"}


def _id(*parts: str) -> str:
    return hashlib.md5("/".join(parts).encode(), usedforsecurity=False).hexdigest()


def _columns(view: dict) -> list[dict]:
    columns = []
    for column in view["dimensions"] + view["measures"]:
        config = {
            "column_name": column["name"],
            "description": [column["comment"]],
            "synonyms": column["synonyms"],
        }
        if column["name"] in FILTER_DIMENSIONS:
            config |= {"enable_format_assistance": True, "enable_entity_matching": True}
        columns.append(config)
    return sorted(columns, key=lambda c: c["column_name"])


def agent(catalog: str) -> dict:
    def by_id(rows: list[dict]) -> list[dict]:
        return sorted(rows, key=lambda row: row["id"])

    def sql(question: dict) -> list[str]:
        return [question["sql"].replace("{catalog}", catalog)]

    examples = [q for q in questions() if q["use"] == "example"]
    benchmarks = [q for q in questions() if q["use"] == "benchmark"]
    return {
        "version": 2,
        "config": {
            "sample_questions": by_id(
                [{"id": _id("sample", q["id"]), "question": [q["question"]]} for q in examples]
            )
        },
        "data_sources": {
            "metric_views": [
                {
                    "identifier": f"{catalog}.semantics.{name}",
                    "description": [metric_view(name)["comment"]],
                    "column_configs": _columns(metric_view(name)),
                }
                for name in sorted(METRIC_VIEWS)
            ]
        },
        "instructions": {
            "text_instructions": [{"id": _id("instructions"), "content": INSTRUCTIONS}],
            "example_question_sqls": by_id(
                [
                    {"id": _id("example", q["id"]), "question": [q["question"]], "sql": sql(q)}
                    for q in examples
                ]
            ),
        },
        "benchmarks": {
            "questions": by_id(
                [
                    {
                        "id": _id("benchmark", q["id"]),
                        "question": [q["question"]],
                        "answer": [{"format": "SQL", "content": sql(q)}],
                    }
                    for q in benchmarks
                ]
            )
        },
    }
