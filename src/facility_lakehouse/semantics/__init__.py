"""Business definitions: governed tables, metric views and questions with known answers."""

from __future__ import annotations

import copy
import re
from functools import cache
from importlib import resources

import yaml

METRIC_VIEWS = ("sla_performance", "comfort_performance")


def _read(name: str) -> str:
    return resources.files(__package__).joinpath(f"{name}.yml").read_text("utf-8")


@cache
def products() -> dict:
    return yaml.safe_load(_read("products"))


@cache
def questions() -> list[dict]:
    return yaml.safe_load(_read("questions"))


@cache
def metric_view(name: str) -> dict:
    return yaml.safe_load(_read(name))


def product_schema(table: str) -> str:
    """The table's columns as DDL, with comments that Unity Catalog shows to people and agents."""
    columns = products()[table]["columns"]
    return ", ".join(
        f"`{name}` {c['type']} COMMENT '{c['description'].replace(chr(39), chr(92) + chr(39))}'"
        for name, c in columns.items()
    )


def tagged_columns(tag: str) -> list[tuple[str, str]]:
    return [
        (table, name)
        for table, spec in products().items()
        for name, column in spec["columns"].items()
        if column.get("tag") == tag
    ]


def create_statement(name: str, catalog: str) -> str:
    """The Databricks DDL for a metric view."""
    body = _read(name).replace("{catalog}", catalog).rstrip()
    return (
        f"CREATE OR REPLACE VIEW {catalog}.semantics.{name}\n"
        f"WITH METRICS LANGUAGE YAML AS $$\n{body}\n$$"
    )


def open_source_statement(name: str, source_overrides: dict[str, str] | None = None) -> str:
    """The same metric view in the smaller dialect of open-source Spark, for local tests.

    Spark 4.3 reads version 0.1 of the format: no joins, no metadata and no MEASURE() inside a
    measure. Joins become the source query and MEASURE() references are written out. Every
    formula still comes from the Databricks definition.
    """
    view = copy.deepcopy(metric_view(name))
    overrides = source_overrides or {}

    def table(reference: str) -> str:
        local = reference.replace("{catalog}.", "")
        return overrides.get(local, local)

    select, joined = ["source.*"], ""
    for join in view.get("joins", []):
        select.append(f"struct({join['name']}.*) AS {join['name']}")
        joined += f" LEFT JOIN {table(join['source'])} AS {join['name']} ON {join['on']}"
    source = f"SELECT {', '.join(select)} FROM {table(view['source'])} AS source{joined}"

    formulas = {m["name"]: m["expr"] for m in view["measures"]}

    def expand(expr: str) -> str:
        expanded = re.sub(r"MEASURE\((\w+)\)", lambda m: f"({expand(formulas[m[1]])})", expr)
        return re.sub(r"\bsource\.", "", expanded)

    lowered = {
        "version": "0.1",
        "source": source,
        **{
            kind: [{"name": c["name"], "expr": expand(c["expr"])} for c in view[kind]]
            for kind in ("dimensions", "measures")
        },
    }
    body = yaml.safe_dump(lowered, sort_keys=False, width=10_000)
    return f"CREATE VIEW semantics.{name}\nWITH METRICS LANGUAGE YAML AS $$\n{body}$$"


@cache
def access() -> dict:
    return yaml.safe_load(_read("access"))


def create_local_views(spark, source_overrides: dict[str, str] | None = None) -> None:
    for name in METRIC_VIEWS:
        # Spark's Hive catalog cannot replace a metric view in place.
        spark.sql(f"DROP VIEW IF EXISTS semantics.{name}")
        spark.sql(open_source_statement(name, source_overrides))
