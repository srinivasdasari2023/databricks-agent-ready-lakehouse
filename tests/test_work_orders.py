"""Contract rules, one hand-calculated case each, then random orders against the oracle."""

import pytest
from conftest import SITE

from facility_lakehouse.migration import bridge
from facility_lakehouse.oracle import Oracle
from facility_lakehouse.simulator import Simulator
from facility_lakehouse.transform.work_orders import rate_work_orders

TERMS = {
    "client_id": "alder",
    "priority": "P3",
    "clock": "business",
    "response_hours": 4,
    "restore_hours": 10,
    "penalty_usd": 250,
    "valid_from": "2026-01-01",
    "valid_to": "2026-09-30",
}
RENEWED = TERMS | {
    "restore_hours": 5,
    "penalty_usd": 400,
    "valid_from": "2026-10-01",
    "valid_to": None,
}
AROUND_THE_CLOCK = TERMS | {"priority": "P1", "clock": "24x7"}

# London is one hour ahead of UTC in September, so the site is open from 07:00 to 17:00 UTC.
# 7 September 2026 is a Monday.
CASES = {
    "nights do not count": (
        "P3",
        [("created", "09-07T15:00"), ("on_site", "09-08T08:00"), ("completed", "09-08T10:00")],
        {"response_hours_used": 3, "restore_hours_used": 5, "restore_outcome": "met"},
    ),
    "weekends do not count": (
        "P3",
        [("created", "09-11T16:00"), ("completed", "09-14T08:00")],
        {"response_hours_used": 2, "restore_hours_used": 2, "restore_outcome": "met"},
    ),
    "a 24x7 clock counts nights": (
        "P1",
        [("created", "09-07T15:00"), ("on_site", "09-07T16:00"), ("completed", "09-08T10:00")],
        {"response_hours_used": 1, "restore_hours_used": 19, "restore_outcome": "breached"},
    ),
    "waiting for the client stops the clock": (
        "P3",
        [
            ("created", "09-07T07:00"),
            ("paused", "09-07T09:00", "awaiting_client_access"),
            ("resumed", "09-08T09:00"),
            ("on_site", "09-08T10:00"),
            ("completed", "09-08T12:00"),
        ],
        {"response_hours_used": 3, "restore_hours_used": 5, "excused_hours": 10},
    ),
    "waiting for parts does not": (
        "P3",
        [
            ("created", "09-07T07:00"),
            ("on_site", "09-07T08:00"),
            ("paused", "09-07T09:00", "awaiting_parts"),
            ("resumed", "09-08T09:00"),
            ("completed", "09-08T10:00"),
        ],
        {"restore_hours_used": 13, "excused_hours": 0, "restore_outcome": "breached"},
    ),
    "a reopened order counts until the fix holds": (
        "P3",
        [
            ("created", "09-07T07:00"),
            ("completed", "09-07T14:00"),
            ("reopened", "09-09T07:00"),
            ("completed", "09-09T11:00"),
        ],
        {"restore_hours_used": 11, "reopen_count": 1, "restore_outcome": "breached"},
    ),
    "a cancelled order is not rated": (
        "P3",
        [("created", "09-07T07:00"), ("cancelled", "09-09T07:00", "duplicate")],
        {"restore_outcome": "excluded", "response_outcome": "excluded", "penalty_owed_usd": 0},
    ),
    "an open order past its target is already a breach": (
        "P3",
        [("created", "10-26T08:00")],
        {"status": "open", "restore_outcome": "breached", "penalty_owed_usd": 400},
    ),
    "an open order still in time is pending": (
        "P3",
        [("created", "10-30T17:00")],
        {"status": "open", "restore_hours_used": 1, "restore_outcome": "pending"},
    ),
    # 23:30 UTC on 30 September is already 1 October in London.
    "the contract follows the local date": (
        "P3",
        [("created", "09-30T23:30"), ("completed", "10-01T13:00")],
        {"restore_target_hours": 5, "restore_hours_used": 6, "penalty_owed_usd": 400},
    ),
    "no contract for the priority": (
        "P4",
        [("created", "09-07T07:00"), ("completed", "09-07T08:00")],
        {"restore_outcome": "no_terms", "response_outcome": "no_terms", "penalty_owed_usd": 0},
    ),
}


def _events(number: int, priority: str, steps: list[tuple]) -> list[dict]:
    events = []
    for sequence, (kind, at, *reason) in enumerate(steps, 1):
        event = {
            "event_id": f"{number}-{sequence}",
            "work_order_id": f"WO-{number}",
            "event_type": kind,
            "event_at": f"2026-{at}:00Z",
            "source_seq": sequence,
        }
        if kind == "created":
            event |= {"site_id": "S1", "asset_type": "lift", "priority": priority}
        if reason:
            event["reason"] = reason[0]
        events.append(event)
    return events


@pytest.fixture(scope="module")
def rated(silver):
    events = [
        event
        for number, (priority, steps, _) in enumerate(CASES.values())
        for event in _events(number, priority, steps)
    ]
    # The last event sets "now": Friday 30 October, 18:00 in London (GMT).
    events += _events(99, "P3", [("created", "10-30T18:00")])
    result = rate_work_orders(
        silver("work_order_events", events[::-1]),  # delivered in the wrong order
        silver("sites", [SITE]),
        silver("holidays", []),
        silver("sla_terms", [TERMS, RENEWED, AROUND_THE_CLOCK]),
    )
    return {row["work_order_id"]: row.asDict() for row in result.collect()}


@pytest.mark.parametrize("name", CASES)
def test_contract_rule(rated, name):
    expected = CASES[name][2]
    row = rated[f"WO-{list(CASES).index(name)}"]
    assert {key: row[key] for key in expected} == expected


@pytest.mark.parametrize("seed", [1, 2])
def test_random_orders_match_the_oracle(silver, seed):
    records = Simulator(days=45, orders=250, seed=seed).run().records
    names = ("work_order_events", "sites", "holidays", "sla_terms")
    rows = rate_work_orders(*(silver(name, records[name]) for name in names)).collect()
    expected = {o["order"]: o for o in Oracle(records).orders}
    assert len(rows) == len(expected) == 250
    for row in rows:
        order = expected[row["work_order_id"]]
        assert row["restore_outcome"] == order["restore"], order
        assert row["response_outcome"] == order["response"], order
        assert row["restore_hours_used"] == pytest.approx(order["used"], abs=1e-6), order
        assert row["excused_hours"] == pytest.approx(order["excused"], abs=1e-6), order
        assert float(row["penalty_owed_usd"]) == order["penalty"], order


def test_migration_bridge_ends_at_the_governed_figure(silver):
    records = Simulator(days=45, orders=250, seed=4).run().records
    names = ("work_order_events", "sites", "holidays", "sla_terms")
    steps = bridge(*(silver(name, records[name]) for name in names))
    orders = Oracle(records).orders
    assert steps[-1]["breached"] == sum(o["restore"] == "breached" for o in orders)
    assert steps[-1]["penalties_usd"] == sum(o["penalty"] for o in orders)
