"""Unity Catalog policies, tags and grants, generated from the product and access definitions."""

from __future__ import annotations

import re

from pyspark.sql import SparkSession

from facility_lakehouse.semantics import (
    METRIC_VIEWS,
    access,
    create_statement,
    products,
    tagged_columns,
)

TAGS = ("client_scope", "pii")


def filter_body(access_table: str) -> str:
    """Condition that a row's client must meet. ``client`` is the function's argument."""
    operations = access()["operations_group"]
    return (
        f"is_account_group_member('{operations}') OR EXISTS ("
        f"SELECT 1 FROM {access_table} AS a "
        "WHERE a.client_id = client AND is_account_group_member(a.group_name))"
    )


def mask_body() -> str:
    readers = access()["contact_readers_group"]
    return f"CASE WHEN is_account_group_member('{readers}') THEN contact ELSE '[hidden]' END"


def policy_statements(catalog: str, pipeline_principal: str) -> list[str]:
    schema = f"{catalog}.governance"
    entitlements = ", ".join(
        f"('{client}', '{group}')" for client, group in access()["clients"].items()
    )
    # The pipeline refreshes the tables as this principal. If the policies applied to it, the
    # tables would permanently lose rows and store masked values.
    audience = f"TO `account users` EXCEPT `{pipeline_principal}`\nFOR TABLES"
    return [
        f"CREATE TABLE IF NOT EXISTS {schema}.client_access (\n"
        "  client_id STRING NOT NULL COMMENT 'Client whose rows the group may read.',\n"
        "  group_name STRING NOT NULL COMMENT 'Databricks account group.'\n"
        ") COMMENT 'Which account groups may read which client.'",
        f"INSERT OVERWRITE {schema}.client_access VALUES {entitlements}",
        f"CREATE OR REPLACE FUNCTION {schema}.can_see_client(client STRING) RETURNS BOOLEAN\n"
        f"RETURN {filter_body(f'{schema}.client_access')}",
        f"CREATE OR REPLACE FUNCTION {schema}.mask_contact(contact STRING) RETURNS STRING\n"
        f"RETURN {mask_body()}",
        f"CREATE OR REPLACE POLICY client_rows ON SCHEMA {catalog}.gold\n"
        "COMMENT 'People see only the clients they are entitled to.'\n"
        f"ROW FILTER {schema}.can_see_client\n{audience}\n"
        "MATCH COLUMNS has_tag('client_scope') AS client\nUSING COLUMNS (client)",
        f"CREATE OR REPLACE POLICY contact_details ON SCHEMA {catalog}.gold\n"
        "COMMENT 'Contact details are hidden from most people.'\n"
        f"COLUMN MASK {schema}.mask_contact\n{audience}\n"
        "MATCH COLUMNS has_tag('pii') AS contact\nON COLUMN contact",
    ]


def tag_statements(catalog: str, existing: frozenset = frozenset()) -> list[str]:
    """SET TAG fails on a tag that is already there, so those are skipped."""
    return [
        f"SET TAG ON COLUMN {catalog}.{table}.{column} {tag}"
        for tag in TAGS
        for table, column in tagged_columns(tag)
        if (*table.split("."), column, tag) not in existing
    ]


def grant_statements(catalog: str) -> list[str]:
    """Consumers read metric views and their search index, never the tables underneath."""
    groups = [access()["operations_group"], *access()["clients"].values()]
    return [
        statement
        for group in groups
        for statement in (
            f"GRANT USE CATALOG ON CATALOG {catalog} TO `{group}`",
            f"GRANT USE SCHEMA, SELECT ON SCHEMA {catalog}.semantics TO `{group}`",
            # Each search index is granted separately, in the serving bundle.
            f"GRANT USE SCHEMA ON SCHEMA {catalog}.retrieval TO `{group}`",
        )
    ]


def statements(
    catalog: str, pipeline_principal: str, existing_tags: frozenset = frozenset()
) -> list[str]:
    """Everything in a safe order: nobody is granted access before the policies protect it."""
    return [
        *tag_statements(catalog, existing_tags),
        *policy_statements(catalog, pipeline_principal),
        *(create_statement(name, catalog) for name in METRIC_VIEWS),
        *grant_statements(catalog),
    ]


def apply(spark: SparkSession, catalog: str, pipeline_principal: str) -> None:
    """Run on Databricks after each pipeline update."""

    def tags() -> frozenset:
        rows = spark.sql(
            "SELECT schema_name, table_name, column_name, tag_name "
            f"FROM {catalog}.information_schema.column_tags"
        ).collect()
        return frozenset(tuple(row) for row in rows)

    for statement in tag_statements(catalog, tags()):
        spark.sql(statement)
    # A policy matches columns by tag, so a column without its tag is not protected at all.
    if missing := tag_statements(catalog, tags()):
        raise RuntimeError(f"Stopped before granting access. Tags are missing: {missing}")
    for statement in statements(catalog, pipeline_principal, tags()):
        spark.sql(statement)


def read_as(spark: SparkSession, groups: list[str]) -> dict[str, str]:
    """Local stand-in for the policies: views that show gold as a member of ``groups`` sees it.

    Open-source Spark has no policies and no account groups. This runs the same function bodies
    with the group check answered from ``groups``. It tests the rules, not Unity Catalog itself.
    """
    members = f"array_contains(array({', '.join(repr(g) for g in groups)}), \\1)"

    def as_member(body: str) -> str:
        return re.sub(r"is_account_group_member\(([^)]+)\)", members, body)

    entitlements = ", ".join(f"('{c}', '{g}')" for c, g in access()["clients"].items())
    spark.sql(
        "CREATE OR REPLACE VIEW governance.client_access AS "
        f"SELECT * FROM VALUES {entitlements} AS t(client_id, group_name)"
    )
    scoped, personal = tagged_columns("client_scope"), tagged_columns("pii")
    views = {}
    for table, client in scoped:
        masked = [column for t, column in personal if t == table]
        columns = [
            as_member(mask_body()).replace(" contact ", f" {c} ") + f" AS {c}" if c in masked else c
            for c in products()[table]["columns"]
        ]
        visible = as_member(filter_body("governance.client_access")).replace(
            "= client ", f"= g.{client} "
        )
        views[table] = f"governance.{table.split('.')[1]}_as_reader"
        spark.sql(
            f"CREATE OR REPLACE VIEW {views[table]} AS "
            f"SELECT {', '.join(columns)} FROM {table} AS g WHERE {visible}"
        )
    return views
