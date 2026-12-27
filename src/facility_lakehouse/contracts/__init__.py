"""Data contracts: what each source must deliver, and what happens to records that do not comply."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from importlib import resources

import yaml
from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from facility_lakehouse.frames import without

DATASETS = (
    "sites",
    "holidays",
    "sla_terms",
    "work_order_events",
    "technician_notes",
    "zones",
    "zone_readings",
)


@dataclass(frozen=True)
class Field:
    name: str
    type: str
    required: bool
    description: str
    pii: str | None = None


@dataclass(frozen=True)
class Rule:
    name: str
    check: str


@dataclass(frozen=True)
class Contract:
    dataset: str
    version: str
    owner: str
    source: str
    description: str
    key: tuple[str, ...]
    fields: tuple[Field, ...]
    rules: tuple[Rule, ...] = field(default=())

    @property
    def names(self) -> list[str]:
        return [f.name for f in self.fields]


def parse(text: str) -> Contract:
    raw = yaml.safe_load(text)
    return Contract(
        dataset=raw["dataset"],
        version=raw["version"],
        owner=raw["owner"],
        source=raw["source"],
        description=raw["description"],
        key=tuple(raw["key"]),
        fields=tuple(Field(name=name, **spec) for name, spec in raw["columns"].items()),
        rules=tuple(Rule(**rule) for rule in raw["rules"]),
    )


@cache
def load(dataset: str) -> Contract:
    return parse(resources.files(__package__).joinpath(f"{dataset}.yml").read_text("utf-8"))


def check(bronze: DataFrame, contract: Contract) -> DataFrame:
    """Parse raw JSON lines and list every way each record breaks its contract.

    The result has the typed contract columns plus ``_line``, ``_ingested_at``, ``_violations``
    and ``_unexpected`` (fields the source sent that the contract does not know).
    """
    text_schema = ", ".join(f"`{name}` STRING" for name in contract.names)
    parsed = bronze.select(
        "_line",
        "_ingested_at",
        F.from_json("_line", text_schema).alias("raw"),
        F.array_except(
            F.coalesce(F.json_object_keys("_line"), F.array().cast("array<string>")),
            F.lit(contract.names),
        ).alias("_unexpected"),
    )
    typed = parsed.select(
        "*", *(F.col(f"raw.{f.name}").try_cast(f.type).alias(f.name) for f in contract.fields)
    )

    violations: list[Column] = []
    for f in contract.fields:
        sent, value = F.col(f"raw.{f.name}"), F.col(f.name)
        violations.append(
            F.when(sent.isNotNull() & value.isNull(), F.lit(f"{f.name}: not a valid {f.type}"))
        )
        if f.required:
            violations.append(F.when(sent.isNull(), F.lit(f"{f.name}: missing")))
    # Like a SQL CHECK constraint, a rule fails only when it is false, not when it is unknown.
    violations += [F.when(~F.expr(r.check), F.lit(r.name)) for r in contract.rules]

    checked = typed.withColumn("_violations", F.array_compact(F.array(*violations)))
    return without(checked, "raw")


def accept(bronze: DataFrame, contract: Contract) -> DataFrame:
    """Records that meet the contract, one per key. The latest delivery wins."""
    latest = Window.partitionBy(*contract.key).orderBy(F.desc("_ingested_at"), F.desc("_line"))
    return (
        check(bronze, contract)
        .where(F.size("_violations") == 0)
        .withColumn("_rank", F.row_number().over(latest))
        .where("_rank = 1")
        .select(*contract.names)
    )


def reject(bronze: DataFrame, contract: Contract) -> DataFrame:
    """Records that break the contract, with the reasons and the original line."""
    return (
        check(bronze, contract)
        .where(F.size("_violations") > 0)
        .select(
            F.lit(contract.dataset).alias("dataset"),
            F.lit(contract.version).alias("contract_version"),
            F.col("_violations").alias("violations"),
            F.col("_line").alias("line"),
            F.col("_ingested_at").alias("ingested_at"),
        )
    )


def quality(bronze: DataFrame, contract: Contract) -> DataFrame:
    """One row of counts for the dataset."""
    good = F.size("_violations") == 0
    key = F.struct(*contract.key)
    counted = check(bronze, contract).agg(
        F.count("*").alias("received"),
        F.count_if(~good).alias("rejected"),
        F.count_distinct(F.when(good, key)).alias("accepted"),
        F.array_sort(F.array_distinct(F.flatten(F.collect_set("_unexpected")))).alias(
            "unexpected_fields"
        ),
    )
    return counted.select(
        F.lit(contract.dataset).alias("dataset"),
        "received",
        "accepted",
        (F.col("received") - F.col("rejected") - F.col("accepted")).alias("duplicates"),
        "rejected",
        "unexpected_fields",
    )


def breaking_changes(old: Contract, new: Contract) -> list[str]:
    """Changes that would break a consumer or a producer who still follows ``old``."""
    problems = []
    before, after = {f.name: f for f in old.fields}, {f.name: f for f in new.fields}
    for name, f in before.items():
        if name not in after:
            problems.append(f"{name}: removed")
        elif after[name].type != f.type:
            problems.append(f"{name}: type changed from {f.type} to {after[name].type}")
        elif after[name].required and not f.required:
            problems.append(f"{name}: now required")
    problems += [
        f"{n}: new required column" for n, f in after.items() if f.required and n not in before
    ]
    if old.key != new.key:
        problems.append(f"key changed from {list(old.key)} to {list(new.key)}")
    known = set(old.rules)
    problems += [f"rule {r.name}: added or changed" for r in new.rules if r not in known]
    return problems
