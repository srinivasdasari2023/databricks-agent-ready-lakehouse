"""Each check must pass on the real definitions and fail on a planted defect."""

import copy

from facility_lakehouse import genie, readiness
from facility_lakehouse.semantics import METRIC_VIEWS, metric_view, products, questions


def _views() -> dict:
    return copy.deepcopy({name: metric_view(name) for name in METRIC_VIEWS})


def test_the_real_definitions_are_ready():
    assert not any(readiness.problems().values())


def test_missing_description_is_found():
    tables = copy.deepcopy(products())
    tables["gold.dim_site"]["columns"]["city"]["description"] = ""
    assert readiness.undocumented(tables) == [
        "gold.dim_site.city: description missing or too short"
    ]


def test_unprotected_columns_are_found():
    tables = copy.deepcopy(products())
    del tables["gold.dim_site"]["columns"]["contact_phone"]["tag"]
    del tables["gold.fact_zone_hour"]["columns"]["client_id"]["tag"]
    assert readiness.unprotected(tables) == [
        "gold.dim_site.contact_phone: personal data without the pii tag",
        "gold.fact_zone_hour: no client_scope column, so no row policy applies",
    ]


def test_a_word_with_two_meanings_is_found():
    views = _views()
    response = next(
        m for m in views["sla_performance"]["measures"] if m["name"] == "response_sla_pct"
    )
    response["synonyms"].append("SLA")
    (problem,) = readiness.ambiguous(views)
    assert problem.startswith("'sla' means")


def test_missing_synonyms_are_found():
    views = _views()
    views["comfort_performance"]["measures"][0]["synonyms"] = []
    assert readiness.incomplete(views) == ["comfort_performance.comfort_pct: no synonyms"]


def test_measures_without_a_question_are_found():
    asked = [q for q in questions() if "excused_hours" not in q["sql"]]
    assert readiness.untested(_views(), asked) != []


def test_a_question_that_skips_the_metric_view_is_found():
    raw = {"id": "raw", "sql": "SELECT MEASURE(x) FROM {catalog}.gold.fact_work_order"}
    assert "raw: does not use the metric views" in readiness.untested(_views(), [*questions(), raw])


def test_a_raw_table_in_the_agent_is_found():
    space = genie.agent("cat")
    space["data_sources"]["tables"] = [{"identifier": "cat.gold.dim_site"}]
    assert readiness.exposed(space) == ["the agent can read tables"]


def test_agent_ids_are_unique_and_sorted():
    space = genie.agent("cat")
    asked = space["config"]["sample_questions"] + space["benchmarks"]["questions"]
    taught = space["instructions"]["example_question_sqls"]
    for rows in (asked, taught):
        ids = [row["id"] for row in rows]
        assert len(set(ids)) == len(ids)
        assert all(len(i) == 32 for i in ids)
    assert [r["id"] for r in taught] == sorted(r["id"] for r in taught)
