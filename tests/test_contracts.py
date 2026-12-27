import json
from dataclasses import replace

import pytest

from facility_lakehouse import contracts

GOOD = {"zone_id": "Z1", "read_at": "2026-09-01T10:00:00Z", "temperature_c": 21.5}
READINGS = contracts.load("zone_readings")


@pytest.mark.parametrize(
    ("record", "reason"),
    [
        (GOOD | {"temperature_c": "ERR"}, "temperature_c: not a valid double"),
        (GOOD | {"temperature_c": None}, "temperature_c: missing"),
        (GOOD | {"read_at": "2026-09-31T10:00:00Z"}, "read_at: not a valid timestamp"),
        (GOOD | {"temperature_c": 850}, "plausible_temperature"),
    ],
)
def test_bad_record_is_rejected_with_its_reason(bronze, record, reason):
    lines = [json.dumps(GOOD), json.dumps(record)]
    assert contracts.accept(bronze(lines), READINGS).count() == 1
    (rejected,) = contracts.reject(bronze(lines), READINGS).collect()
    assert rejected["violations"] == [reason]
    assert rejected["line"] == json.dumps(record)


def test_cut_off_line_is_kept_in_quarantine(bronze):
    (rejected,) = contracts.reject(bronze(['{"zone_id": "Z1", "re']), READINGS).collect()
    assert rejected["line"] == '{"zone_id": "Z1", "re'


def test_latest_delivery_of_a_key_wins(bronze):
    old = bronze([json.dumps(GOOD)], "2026-09-01T00:00:00Z")
    new = bronze([json.dumps(GOOD | {"temperature_c": 22.0})], "2026-09-02T00:00:00Z")
    (row,) = contracts.accept(old.unionByName(new), READINGS).collect()
    assert row["temperature_c"] == 22.0


def test_quality_counts_add_up_and_name_new_fields(bronze):
    lines = [
        json.dumps(GOOD),
        json.dumps(GOOD),
        json.dumps(GOOD | {"zone_id": "Z2", "firmware": "2.0"}),
        json.dumps(GOOD | {"temperature_c": 850}),
    ]
    (row,) = contracts.quality(bronze(lines), READINGS).collect()
    assert (row["received"], row["accepted"], row["duplicates"], row["rejected"]) == (4, 2, 1, 1)
    assert row["unexpected_fields"] == ["firmware"]


def test_breaking_changes_are_found():
    fields = READINGS.fields
    assert contracts.breaking_changes(READINGS, READINGS) == []
    optional = replace(fields[0], name="unit", required=False)
    assert contracts.breaking_changes(READINGS, replace(READINGS, fields=(*fields, optional))) == []

    removed = replace(READINGS, fields=fields[:2])
    retyped = replace(READINGS, fields=(*fields[:2], replace(fields[2], type="string")))
    demanded = replace(READINGS, fields=(*fields, replace(optional, required=True)))
    assert contracts.breaking_changes(READINGS, removed) == ["temperature_c: removed"]
    assert contracts.breaking_changes(READINGS, retyped) == [
        "temperature_c: type changed from double to string"
    ]
    assert contracts.breaking_changes(READINGS, demanded) == ["unit: new required column"]
