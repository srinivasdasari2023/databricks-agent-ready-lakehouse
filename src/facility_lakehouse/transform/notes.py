"""Prepares technician notes for retrieval: personal data out, business context in."""

from __future__ import annotations

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
# Ten digits or more, so dates and work order numbers survive.
PHONE = r"(?:\+\d{1,3}[ -]?)?(?:\d[ -]?){9,11}\d"


def redact(text: Column, names_pattern: Column) -> Column:
    text = F.regexp_replace(text, EMAIL, "[email]")
    text = F.regexp_replace(text, PHONE, "[phone]")
    return F.regexp_replace(text, names_pattern, F.lit("[name]"))


def client_names(sites: DataFrame) -> DataFrame:
    """For each client, one pattern that matches its site contacts by full, first or last name."""
    parts = F.concat(F.array("contact_name"), F.split("contact_name", r"\s+"))
    longest_first = "(a, b) -> length(b) - length(a)"
    return (
        sites.where("contact_name IS NOT NULL")
        .select("client_id", F.explode(parts).alias("part"))
        .where(F.length("part") > 2)
        .groupBy("client_id")
        .agg(F.collect_set("part").alias("parts"))
        .select(
            "client_id",
            F.concat(
                F.lit(r"(?i)\b(?:"),
                F.expr(f"array_join(array_sort(parts, {longest_first}), '|')"),
                F.lit(r")\b"),
            ).alias("names_pattern"),
        )
    )


def searchable_notes(notes: DataFrame, work_orders: DataFrame, sites: DataFrame) -> DataFrame:
    """One searchable document per note. Notes are short, so none is split into chunks."""
    context = work_orders.select(
        "work_order_id", "client_id", "site_id", "asset_type", "priority", "restore_outcome"
    )
    header = F.concat_ws(
        " | ",
        "asset_type",
        "priority",
        "site_name",
        "city",
        F.date_format("written_at", "yyyy-MM-dd"),
    )
    no_match = F.lit("$^")
    body = redact(F.col("note_text"), F.coalesce("names_pattern", no_match))
    return (
        notes.join(context, "work_order_id")
        .join(F.broadcast(sites.select("site_id", "site_name", "city")), "site_id")
        .join(F.broadcast(client_names(sites)), "client_id", "left")
        .withColumn("content", F.concat(header, F.lit("\n"), body))
        .select(
            "note_id",
            "client_id",
            "work_order_id",
            "site_id",
            "asset_type",
            "priority",
            "restore_outcome",
            F.to_date("written_at").alias("written_date"),
            "content",
            F.sha2("content", 256).alias("content_hash"),
        )
    )
