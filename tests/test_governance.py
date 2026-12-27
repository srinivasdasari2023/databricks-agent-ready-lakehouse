import re

import pytest
from conftest import SITE

from facility_lakehouse import governance, render
from facility_lakehouse.semantics import METRIC_VIEWS, access, product_schema, tagged_columns

SCRIPT = governance.statements("cat", "pipeline-sp")


def _position(start: str) -> list[int]:
    return [n for n, s in enumerate(SCRIPT) if s.startswith(start)]


def test_nobody_gets_access_before_the_policies_exist():
    protection = _position("SET TAG") + _position("CREATE OR REPLACE POLICY")
    assert max(protection) < min(_position("GRANT"))


def test_the_pipeline_is_exempt_from_every_policy():
    # Otherwise its next refresh would store the masked values for good.
    policies = [SCRIPT[n] for n in _position("CREATE OR REPLACE POLICY")]
    assert len(policies) == 2
    assert all("EXCEPT `pipeline-sp`" in p for p in policies)


def test_consumers_are_granted_metric_views_only():
    selects = [s for s in SCRIPT if s.startswith("GRANT") and "SELECT" in s]
    assert {re.search(r"ON SCHEMA (\S+)", s)[1] for s in selects} == {"cat.semantics"}


def test_existing_tags_are_not_set_again():
    table, column = tagged_columns("pii")[0]
    done = frozenset({(*table.split("."), column, "pii")})
    before, after = (governance.tag_statements("cat", tags) for tags in (frozenset(), done))
    assert len(before) - len(after) == 1


def test_access_stops_when_a_tag_did_not_stick():
    class Spark:
        ran = []

        def sql(self, statement):
            self.ran.append(statement)
            return self

        def collect(self):
            return []  # information_schema never shows a tag

    with pytest.raises(RuntimeError, match="Tags are missing"):
        governance.apply(Spark(), "cat", "pipeline-sp")
    assert not [s for s in Spark.ran if s.startswith("GRANT")]


def test_readers_see_their_own_client_and_no_contact_details(spark, silver):
    sites = [SITE, SITE | {"site_id": "S2", "client_id": "dune"}]
    columns = ["site_id", "client_id", "client_name", "site_name", "city"]
    contact = ["contact_name", "contact_phone", "contact_email"]
    silver("sites", sites).select(*columns, *contact).write.format("delta").mode(
        "overwrite"
    ).saveAsTable("gold.dim_site")
    for table in ("fact_work_order", "fact_zone_hour"):
        spark.createDataFrame([], product_schema(f"gold.{table}")).write.format("delta").mode(
            "overwrite"
        ).saveAsTable(f"gold.{table}")

    def seen_by(*groups: str) -> list[tuple]:
        view = governance.read_as(spark, list(groups))["gold.dim_site"]
        rows = spark.sql(f"SELECT client_id, contact_email FROM {view} ORDER BY 1").collect()
        return [tuple(row) for row in rows]

    groups = access()
    assert seen_by(groups["clients"]["dune"]) == [("dune", "[hidden]")]
    assert seen_by(groups["operations_group"]) == [("alder", "[hidden]"), ("dune", "[hidden]")]
    assert seen_by("strangers") == []
    assert seen_by(groups["clients"]["dune"], groups["contact_readers_group"]) == [
        ("dune", SITE["contact_email"])
    ]


def test_generated_files_are_up_to_date(pytestconfig):
    assert render.stale(pytestconfig.rootpath) == []


def test_each_client_index_is_granted_to_that_client_only():
    indexes = render._indexes()["resources"]["vector_search_indexes"]
    for client, group in access()["clients"].items():
        granted = {g["principal"] for g in indexes[f"notes_{client}"]["grants"]}
        assert granted == {group, access()["operations_group"]}
    assert len(indexes) == len(access()["clients"])


def test_every_metric_view_is_deployed():
    assert len(_position("CREATE OR REPLACE VIEW")) == len(METRIC_VIEWS)
