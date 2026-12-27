"""Writes the files that a maintenance contractor's systems would deliver. All data is invented."""

from __future__ import annotations

import json
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

START = date(2026, 9, 1)

CLIENTS = {
    # client: (name, site prefix, open, close, places, contacts)
    "alder": ("Alder Hospitals", "ALD", 7, 20, ["Hyderabad", "Bengaluru", "Hyderabad"]),
    "bluestone": ("Bluestone Offices", "BLU", 8, 18, ["London", "London", "Dubai"]),
    "cobalt": ("Cobalt Data Centres", "COB", 8, 18, ["Dubai", "London"]),
    "dune": ("Dune Retail", "DUN", 9, 21, ["Dubai", "Bengaluru", "Hyderabad", "London"]),
}
PLACES = {
    "Hyderabad": ("IN", "Asia/Kolkata"),
    "Bengaluru": ("IN", "Asia/Kolkata"),
    "Dubai": ("AE", "Asia/Dubai"),
    "London": ("GB", "Europe/London"),
}
BUILDINGS = ["North Block", "River House", "Market Hall", "Garden Court"]
CONTACTS = [
    "Asha Menon", "Tom Whitlock", "Leila Haddad", "Vikram Shetty", "Grace Okafor", "Omar Nasser",
    "Priya Raman", "Daniel Frost", "Noor Aziz", "Kiran Bhat", "Helen Marsh", "Samir Qureshi",
]  # fmt: skip
# People who are mentioned in notes but appear in no system, so no roster can catch them.
VISITORS = ["Marcus Bell", "Yusuf Karim", "Ingrid Solberg", "Neha Kulkarni"]
HOLIDAYS = [
    ("IN", date(2026, 10, 2), "Gandhi Jayanti"),
    ("IN", date(2026, 9, 14), "Regional holiday (sample)"),
    ("AE", date(2026, 9, 24), "Regional holiday (sample)"),
    ("GB", date(2026, 8, 31), "Summer bank holiday"),
]
# priority: (clock, response hours, restore hours, penalty)
TERMS = {
    "P1": ("24x7", 2, 8, 1500),
    "P2": ("24x7", 4, 24, 600),
    "P3": ("business", 8, 20, 250),
    "P4": ("business", 16, 40, 100),
}
ASSETS = {
    "chiller": (
        ["high head pressure alarm", "low refrigerant charge", "compressor trip"],
        [
            "cleaned the condenser coil",
            "repaired a leaking flare joint and recharged",
            "replaced the contactor",
        ],
    ),
    "air handling unit": (
        ["supply air too warm", "fan belt noise", "filter pressure alarm"],
        ["reset the chilled water valve", "replaced the drive belt", "changed the bag filters"],
    ),
    "lift": (
        ["doors reopening at level 3", "car stopped between floors", "levelling fault"],
        ["realigned the door sensor", "reset the safety gear and tested", "adjusted the brake"],
    ),
    "generator": (
        ["failed weekly start test", "low coolant warning", "battery charger fault"],
        [
            "replaced the starter batteries",
            "topped up coolant and fixed a hose clamp",
            "swapped the charger board",
        ],
    ),
    "fire panel": (
        ["zone 4 detector fault", "earth fault indication", "false alarm at night"],
        [
            "replaced a contaminated detector head",
            "isolated damaged cable and rejoined it",
            "cleaned the optical chamber",
        ],
    ),
}


@dataclass
class World:
    """Everything that really happened, before the delivery faults are added."""

    records: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    visitor_mentions: int = 0
    stuck_zone: str = ""
    dead_zone: str = ""


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Simulator:
    def __init__(self, days: int = 61, orders: int = 1500, seed: int = 7) -> None:
        self.days, self.orders = days, orders
        self.rng = random.Random(seed)
        self.world = World()
        self.end = datetime.combine(START, datetime.min.time(), UTC) + timedelta(days=days)
        self.holidays = {(country, day) for country, day, _ in HOLIDAYS}

    def run(self) -> World:
        self._reference_data()
        for number in range(1, self.orders + 1):
            self._work_order(number)
        self._zones()
        return self.world

    # Reference data -----------------------------------------------------------------------

    def _reference_data(self) -> None:
        records, contacts = self.world.records, iter(CONTACTS)
        for client, (name, prefix, opens, closes, cities) in CLIENTS.items():
            for number, city in enumerate(cities, 1):
                country, timezone = PLACES[city]
                contact = next(contacts)
                records["sites"].append(
                    {
                        "site_id": f"{prefix}-{number:02}",
                        "client_id": client,
                        "client_name": name,
                        "site_name": f"{name.split()[0]} {BUILDINGS[number - 1]}",
                        "city": city,
                        "country": country,
                        "timezone": timezone,
                        "opens_at_hour": opens,
                        "closes_at_hour": closes,
                        "contact_name": contact,
                        "contact_phone": self._phone(),
                        "contact_email": contact.lower().replace(" ", ".") + "@example.com",
                    }
                )
            for priority, (clock, response, restore, penalty) in TERMS.items():
                terms = {
                    "client_id": client,
                    "priority": priority,
                    "clock": clock,
                    "response_hours": response,
                    "restore_hours": restore,
                    "penalty_usd": penalty,
                    "valid_from": "2026-01-01",
                    "valid_to": None,
                }
                if client in ("alder", "dune"):  # renewed on 1 October with tighter targets
                    renewed = terms | {
                        "restore_hours": restore * 0.75,
                        "penalty_usd": penalty * 1.5,
                        "valid_from": "2026-10-01",
                    }
                    records["sla_terms"] += [terms | {"valid_to": "2026-09-30"}, renewed]
                else:
                    records["sla_terms"].append(terms)
        records["holidays"] = [
            {"country": c, "holiday_date": d.isoformat(), "holiday_name": n} for c, d, n in HOLIDAYS
        ]

    def _phone(self) -> str:
        # 555-01xx style numbers are reserved for fiction.
        return f"+1 202 555 01{self.rng.randrange(100):02}"

    # Work orders --------------------------------------------------------------------------

    def _work_order(self, number: int) -> None:
        rng = self.rng
        order = f"WO-{number:06}"
        site = rng.choice(self.world.records["sites"])
        asset = rng.choice(list(ASSETS))
        priority = rng.choices(list(TERMS), [1, 3, 4, 2])[0]
        clock, response, restore, _ = TERMS[priority]
        begin = datetime.combine(START, datetime.min.time(), UTC)
        created = begin + timedelta(seconds=rng.randrange(int((self.days - 0.5) * 86400)))
        events = [(created, "created", None)]

        def later(moment: datetime, hours: float) -> datetime:
            if clock == "business":
                return self._add_open_hours(site, moment, hours)
            return moment + timedelta(hours=hours)

        if rng.random() < 0.05:
            reason = rng.choice(["duplicate", "raised_in_error"])
            events.append((later(created, rng.uniform(0.2, 3)), "cancelled", reason))
            return self._emit(order, site, asset, priority, events)

        moment = later(created, response * rng.lognormvariate(-0.8, 0.6))
        if rng.random() < 0.15:  # nobody could let the technician in
            events.append((moment, "paused", "awaiting_client_access"))
            moment = later(moment, rng.uniform(2, 20))
            events.append((moment, "resumed", None))
            moment += timedelta(minutes=rng.randrange(5, 40))
        if rng.random() < 0.95:  # the rest are fixed remotely
            events.append((moment, "on_site", None))
        work = restore * rng.lognormvariate(-1.15, 0.65)
        if rng.random() < 0.2:
            moment = later(moment, work * 0.4)
            reason = rng.choice(["awaiting_client_approval", "awaiting_parts"])
            events.append((moment, "paused", reason))
            moment = later(moment, rng.uniform(0.3, 0.9) * restore)
            events.append((moment, "resumed", None))
        moment = later(moment, work * 0.6)
        events.append((moment, "completed", None))
        finished = [moment]
        if rng.random() < 0.08:
            moment += timedelta(hours=rng.uniform(5, 90))
            events.append((moment, "reopened", None))
            moment = later(moment, restore * rng.uniform(0.1, 0.5))
            events.append((moment, "completed", None))
            finished.append(moment)
        self._emit(order, site, asset, priority, events)
        for moment in finished:
            if moment < self.end:
                self._note(order, site, asset, moment)

    def _add_open_hours(self, site: dict, moment: datetime, hours: float) -> datetime:
        local = moment.astimezone(ZoneInfo(site["timezone"]))
        left = timedelta(hours=hours)
        while True:
            opens = local.replace(hour=site["opens_at_hour"], minute=0, second=0, microsecond=0)
            closes = local.replace(minute=0, second=0, microsecond=0, hour=site["closes_at_hour"])
            closed = local.weekday() > 4 or (site["country"], local.date()) in self.holidays
            if not closed and local < closes:
                local = max(local, opens)
                if local + left <= closes:
                    return (local + left).astimezone(UTC)
                left -= closes - local
            local = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    def _emit(self, order: str, site: dict, asset: str, priority: str, events: list) -> None:
        stored = self.world.records["work_order_events"]
        for number, (moment, kind, reason) in enumerate(events, 1):
            if moment >= self.end:
                break  # it has not happened yet
            record = {
                "event_id": f"{order}-{number:02}",
                "work_order_id": order,
                "event_type": kind,
                "event_at": _utc(moment),
                "source_seq": number,
            }
            if kind == "created":
                record |= {"site_id": site["site_id"], "asset_type": asset, "priority": priority}
            if reason:
                record["reason"] = reason
            stored.append(record)

    def _note(self, order: str, site: dict, asset: str, moment: datetime) -> None:
        rng = self.rng
        faults, fixes = ASSETS[asset]
        text = f"Attended for {rng.choice(faults)}. {rng.choice(fixes).capitalize()}."
        first = site["contact_name"].split()[0]
        text += rng.choice(
            [
                f" {site['contact_name']} signed the job sheet.",
                f" Spoke to {first} on {site['contact_phone']} before leaving.",
                f" Report sent to {site['contact_email']}.",
                " Unit left running normally.",
                f" {first.upper()} asked for a follow-up visit next month.",
            ]
        )
        if rng.random() < 0.05:
            text += f" {rng.choice(VISITORS)} let us in through the loading bay."
            self.world.visitor_mentions += 1
        notes = self.world.records["technician_notes"]
        notes.append(
            {
                "note_id": f"N-{len(notes) + 1:06}",
                "work_order_id": order,
                "written_at": _utc(moment),
                "note_text": text,
            }
        )

    # Building sensors ---------------------------------------------------------------------

    def _zones(self) -> None:
        records, rng = self.world.records, self.rng
        for site in records["sites"]:
            low, high = (19.0, 23.0) if site["client_id"] == "alder" else (20.0, 25.0)
            for number, name in enumerate(["Reception", "Level 1", "Plant corridor"], 1):
                records["zones"].append(
                    {
                        "zone_id": f"{site['site_id']}-Z{number}",
                        "site_id": site["site_id"],
                        "zone_name": name,
                        "min_c": low,
                        "max_c": high,
                    }
                )
        zones = records["zones"]
        self.world.stuck_zone, self.world.dead_zone = zones[4]["zone_id"], zones[13]["zone_id"]
        begin = datetime.combine(START, datetime.min.time(), UTC)
        for zone in zones:
            middle = (zone["min_c"] + zone["max_c"]) / 2 + rng.uniform(-0.8, 1.2)
            drift = 0.0
            for step in range(self.days * 96):
                moment = begin + timedelta(minutes=15 * step)
                day = step // 96
                drift = 0.97 * drift + rng.gauss(0, 0.22)
                value = round(middle + drift, 2)
                if zone["zone_id"] == self.world.stuck_zone and day >= self.days // 2:
                    value = round(middle, 2)
                if zone["zone_id"] == self.world.dead_zone and day >= self.days * 2 // 3:
                    continue
                if rng.random() < 0.01:
                    continue  # lost on the way
                records["zone_readings"].append(
                    {"zone_id": zone["zone_id"], "read_at": _utc(moment), "temperature_c": value}
                )


def deliver(world: World, landing: Path, seed: int = 11) -> dict[str, int]:
    """Write landing files with the faults real feeds have. Returns how many faults were added."""
    rng = random.Random(seed)
    faults: dict[str, int] = defaultdict(int)
    for dataset, records in world.records.items():
        lines = [json.dumps(r) for r in records]
        if dataset in ("work_order_events", "zone_readings", "technician_notes"):
            repeated = rng.sample(lines, len(lines) // 100)
            faults["repeated"] += len(repeated)
            lines += repeated
            rng.shuffle(lines)
        if dataset == "zone_readings":
            zone = records[0]["zone_id"]
            bad = [
                {"zone_id": zone, "read_at": "2026-09-03T25:61:00Z", "temperature_c": 21.0},
                {"zone_id": zone, "read_at": "2026-09-03T10:07:00Z", "temperature_c": 850.0},
                {"zone_id": zone, "read_at": "2026-09-03T10:08:00Z", "temperature_c": "ERR"},
            ]
            lines += [json.dumps(b) for b in bad]
            faults["rejected"] += len(bad)
        if dataset == "work_order_events":
            bad = [
                {"event_id": "X-1", "work_order_id": "WO-999001", "event_type": "teleported",
                 "event_at": "2026-09-05T10:00:00Z", "source_seq": 1},
                {"event_id": "X-2", "work_order_id": "WO-999002", "event_type": "created",
                 "event_at": "2026-09-05T10:00:00Z", "source_seq": 1},
            ]  # fmt: skip
            lines += [json.dumps(b) for b in bad] + ['{"event_id": "X-3", "work_ord']
            faults["rejected"] += len(bad) + 1
            # The source team added a field without telling anyone.
            extra = json.loads(lines[0]) | {"mobile_app_version": "8.1"}
            lines[0] = json.dumps(extra)
        folder = landing / dataset
        folder.mkdir(parents=True, exist_ok=True)
        size = max(1, len(lines) // 4 + 1)
        for part in range(0, len(lines), size):
            text = "\n".join(lines[part : part + size]) + "\n"
            (folder / f"part-{part // size}.json").write_text(text, "utf-8")
    return dict(faults)
