import json
from datetime import UTC, datetime

import pytest
from pyspark.sql import SparkSession

from facility_lakehouse import contracts
from facility_lakehouse.local import Workspace

SITE = {
    "site_id": "S1",
    "client_id": "alder",
    "client_name": "Alder Hospitals",
    "site_name": "Alder North",
    "city": "London",
    "country": "GB",
    "timezone": "Europe/London",
    "opens_at_hour": 8,
    "closes_at_hour": 18,
    "contact_name": "Asha Menon",
    "contact_phone": "+1 202 555 0101",
    "contact_email": "asha.menon@example.com",
}


@pytest.fixture(scope="session")
def spark(tmp_path_factory) -> SparkSession:
    workspace = Workspace(tmp_path_factory.mktemp("lakehouse"))
    workspace.configure()
    return workspace.session()


@pytest.fixture(scope="session")
def bronze(spark):
    def build(lines: list[str], delivered: str = "2026-09-01T00:00:00Z"):
        rows = [(line, datetime.fromisoformat(delivered).astimezone(UTC)) for line in lines]
        return spark.createDataFrame(rows, "_line STRING, _ingested_at TIMESTAMP")

    return build


@pytest.fixture(scope="session")
def silver(bronze):
    """Records as the pipeline would hold them after the contract check."""

    def build(dataset: str, records: list[dict]):
        lines = [json.dumps(r) for r in records]
        return contracts.accept(bronze(lines), contracts.load(dataset))

    return build
