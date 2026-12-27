from datetime import UTC, datetime, timedelta

import pytest
from conftest import SITE

from facility_lakehouse.transform.comfort import zone_hours

START = datetime(2026, 9, 7, tzinfo=UTC)  # a Monday


def _zone(name: str) -> dict:
    return {"zone_id": name, "site_id": "S1", "zone_name": name, "min_c": 20, "max_c": 24}


@pytest.mark.parametrize("timezone", ["Europe/London", "Asia/Kolkata"])
def test_bad_sensors_lower_coverage_and_not_comfort(silver, timezone):
    readings = []
    for step in range(96):
        at = (START + timedelta(minutes=15 * step)).strftime("%Y-%m-%dT%H:%M:%SZ")
        varied = 21 + (step % 7) / 10
        readings.append({"zone_id": "healthy", "read_at": at, "temperature_c": varied})
        readings.append({"zone_id": "stuck", "read_at": at, "temperature_c": 22.0})
        hot = 30 + step / 100
        readings.append({"zone_id": "hot", "read_at": at, "temperature_c": hot})
    rows = zone_hours(
        silver("zone_readings", readings),
        silver("zones", [_zone(n) for n in ("healthy", "stuck", "hot", "silent")]),
        silver("sites", [SITE | {"timezone": timezone}]),
        silver("holidays", []),
    ).collect()

    def total(zone: str, column: str) -> int:
        return sum(row[column] for row in rows if row["zone_id"] == zone)

    # Ten opening hours with four readings each, for every zone, including the silent one.
    assert {total(z, "expected_readings") for z in ("healthy", "stuck", "hot", "silent")} == {40}
    assert total("healthy", "comfortable_readings") == total("healthy", "usable_readings") == 40
    assert (total("hot", "usable_readings"), total("hot", "comfortable_readings")) == (40, 0)
    assert (total("stuck", "usable_readings"), total("stuck", "stuck_readings")) == (0, 40)
    assert total("silent", "usable_readings") == 0
