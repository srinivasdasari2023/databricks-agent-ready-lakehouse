import pytest
from conftest import SITE

from facility_lakehouse.publish import publish, sync_indexes
from facility_lakehouse.search import compare_designs
from facility_lakehouse.transform.notes import searchable_notes

ORDER = ("WO-1", "alder", "S1", "lift", "P2", "met")
ORDERS_SCHEMA = (
    "work_order_id STRING, client_id STRING, site_id STRING, asset_type STRING, "
    "priority STRING, restore_outcome STRING"
)


@pytest.fixture
def prepare(spark, silver):
    def run(*texts: str, order: tuple = ORDER):
        notes = [
            {
                "note_id": f"N{n}",
                "work_order_id": "WO-1",
                "written_at": "2026-09-07T10:00:00Z",
                "note_text": text,
            }
            for n, text in enumerate(texts)
        ]
        orders = spark.createDataFrame([order], ORDERS_SCHEMA)
        return searchable_notes(silver("technician_notes", notes), orders, silver("sites", [SITE]))

    return run


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("Asha Menon signed.", "[name] signed."),
        ("ASHA asked for a visit.", "[name] asked for a visit."),
        ("Call +1 202 555 0101 first.", "Call [phone] first."),
        ("Call 020 7946 0018 first.", "Call [phone] first."),
        ("Sent to asha.menon@example.com.", "Sent to [email]."),
        (
            "WO-000123 done 2026-09-07, 415 V at 50 Hz.",
            "WO-000123 done 2026-09-07, 415 V at 50 Hz.",
        ),
        ("Mentioned the menonite sample.", "Mentioned the menonite sample."),
    ],
)
def test_personal_data_goes_and_facts_stay(prepare, typed, stored):
    (row,) = prepare(typed).collect()
    assert row["content"] == f"lift | P2 | Alder North | London | 2026-09-07\n{stored}"


def test_publishing_touches_only_what_changed(spark, prepare):
    def stage(frame):
        frame.write.format("delta").mode("overwrite").saveAsTable("retrieval.searchable_notes")
        return publish(spark, "retrieval", mask_people=False)["alder"]

    assert stage(prepare("First.", "Second.", "Third.")) == 3
    assert stage(prepare("First.", "Second.", "Third.")) == 0
    assert stage(prepare("First.", "Second, corrected.")) == 2  # one edit and one deletion
    assert stage(prepare("First.", "Second, corrected.", order=(*ORDER[:5], "breached"))) == 2
    stored = spark.table("retrieval.notes_alder")
    assert {row["restore_outcome"] for row in stored.collect()} == {"breached"}
    assert spark.table("retrieval.notes_dune").count() == 0


def test_only_existing_indexes_with_changes_are_synced():
    class Named:
        def __init__(self, name):
            self.name = name

    class Client:
        def __init__(self):
            self.vector_search_endpoints = self.vector_search_indexes = self
            self.synced = []

        def list_endpoints(self):
            return [Named("notes")]

        def list_indexes(self, _endpoint):
            return [Named(f"c.retrieval.notes_{x}_index") for x in ("alder", "dune")]

        def sync_index(self, name):
            self.synced.append(name)

    client = Client()
    sync_indexes(client, "c", {"alder": 3, "dune": 0, "cobalt": 5})
    assert client.synced == ["c.retrieval.notes_alder_index"]


def test_filtering_a_shared_index_loses_results():
    notes = [
        {"note_id": f"{client}{n:03}", "client_id": client, "content": "chiller pressure alarm"}
        for client, count in (("big", 50), ("small", 12))
        for n in range(count)
    ]
    big, small = compare_designs(notes)
    assert (small["shared_then_filtered"], small["own_index"]) == (0, big["own_index"])
