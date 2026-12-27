"""Checks that data is fit to hand to an AI agent. CI fails when any check finds a problem.

An agent cannot ask a colleague what a column means. It takes the names, comments and synonyms
at face value, so gaps in them become wrong answers.
"""

from __future__ import annotations

import re
from collections import defaultdict

from facility_lakehouse import contracts, genie
from facility_lakehouse.semantics import METRIC_VIEWS, access, metric_view, products, questions

SHORTEST_DESCRIPTION = 10


def undocumented(tables: dict) -> list[str]:
    problems = [f"{t}: no owner" for t, spec in tables.items() if not spec.get("owner")]
    problems += [
        f"{t}: no description" for t, spec in tables.items() if not spec.get("description")
    ]
    return problems + [
        f"{table}.{name}: description missing or too short"
        for table, spec in tables.items()
        for name, column in spec["columns"].items()
        if len(column.get("description", "")) < SHORTEST_DESCRIPTION
    ]


def unprotected(tables: dict) -> list[str]:
    """Tables without a client scope, and personal data that lost its tag on the way to gold."""
    personal = {f.name for d in contracts.DATASETS for f in contracts.load(d).fields if f.pii}
    problems = []
    for table, spec in tables.items():
        tags = {name: column.get("tag") for name, column in spec["columns"].items()}
        if "client_scope" not in tags.values():
            problems.append(f"{table}: no client_scope column, so no row policy applies")
        problems += [
            f"{table}.{name}: personal data without the pii tag"
            for name in tags
            if name in personal and tags[name] != "pii"
        ]
    return problems


def ambiguous(views: dict[str, dict]) -> list[str]:
    """Words that could mean two measures, or two dimensions of the same view."""
    problems = []
    measures = defaultdict(set)
    for view_name, view in views.items():
        dimensions = defaultdict(set)
        for kind, words in (("measures", measures), ("dimensions", dimensions)):
            for column in view[kind]:
                labels = [column["name"], column["display_name"], *column["synonyms"]]
                for label in labels:
                    words[label.lower().replace("_", " ")].add(f"{view_name}.{column['name']}")
        problems += [f"'{w}' means {sorted(c)}" for w, c in dimensions.items() if len(c) > 1]
    return problems + [f"'{w}' means {sorted(c)}" for w, c in measures.items() if len(c) > 1]


def incomplete(views: dict[str, dict]) -> list[str]:
    return [
        f"{view_name}.{column['name']}: no {part}"
        for view_name, view in views.items()
        for column in view["dimensions"] + view["measures"]
        for part in ("comment", "display_name", "synonyms")
        if not column.get(part)
    ]


def untested(views: dict[str, dict], asked: list[dict]) -> list[str]:
    """Measures that no question covers, and questions that go around the metric views."""
    problems = []
    used = {m for q in asked for m in re.findall(r"MEASURE\((\w+)\)", q["sql"])}
    for view_name, view in views.items():
        problems += [
            f"{view_name}.{m['name']}: no checked question uses it"
            for m in view["measures"]
            if m["name"] not in used
        ]
    for question in asked:
        sources = re.findall(r"(?:FROM|JOIN)\s+\{catalog\}\.([\w.]+)", question["sql"])
        if not sources or any(not s.startswith("semantics.") for s in sources):
            problems.append(f"{question['id']}: does not use the metric views")
    return problems


def exposed(space: dict) -> list[str]:
    """Anything in the Genie Agent other than metric views."""
    sources = space["data_sources"]
    return [f"the agent can read {kind}" for kind in sources if kind != "metric_views"]


def unowned_clients(known: set[str]) -> list[str]:
    return [f"{c}: no access group" for c in sorted(known - set(access()["clients"]))]


def problems() -> dict[str, list[str]]:
    views = {name: metric_view(name) for name in METRIC_VIEWS}
    return {
        "Every table and column is described and owned": undocumented(products()),
        "Every table has a client scope, and personal data is tagged": unprotected(products()),
        "Every measure and dimension has a comment, label and synonyms": incomplete(views),
        "No word means two different measures": ambiguous(views),
        "Every measure has a checked question": untested(views, questions()),
        "The Genie Agent sees metric views only": exposed(genie.agent("catalog")),
    }
