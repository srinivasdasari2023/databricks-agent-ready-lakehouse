"""Answers the questions again in plain Python, from the simulator's own records.

It shares no code with the Spark pipeline, so an error would have to be made twice, in two
different ways, to go unnoticed.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from itertools import groupby
from statistics import fmean
from zoneinfo import ZoneInfo


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text)


class Oracle:
    def __init__(self, records: dict[str, list[dict]]) -> None:
        self.records = records
        self.sites = {s["site_id"]: s for s in records["sites"]}
        self.closed = {(h["country"], h["holiday_date"]) for h in records["holidays"]}
        self.now = max(_utc(e["event_at"]) for e in records["work_order_events"])
        self.orders = self._orders()
        self.zones = self._zones()

    # Contract time ------------------------------------------------------------------------

    def _open_window(self, site: dict, day: date) -> tuple[datetime, datetime] | None:
        if day.weekday() >= 5 or (site["country"], day.isoformat()) in self.closed:
            return None
        zone = ZoneInfo(site["timezone"])
        start = datetime.combine(day, time(site["opens_at_hour"]), zone)
        end = datetime.combine(day, time(site["closes_at_hour"]), zone)
        return start.astimezone(UTC), end.astimezone(UTC)

    def _hours(self, site: dict, clock: str, start: datetime, end: datetime) -> float:
        if clock == "24x7":
            return (end - start).total_seconds() / 3600
        total, day = 0.0, start.date() - timedelta(days=1)
        while day <= end.date() + timedelta(days=1):
            window = self._open_window(site, day)
            if window:
                overlap = min(end, window[1]) - max(start, window[0])
                total += max(0.0, overlap.total_seconds())
            day += timedelta(days=1)
        return total / 3600

    # Work orders --------------------------------------------------------------------------

    def _orders(self) -> list[dict]:
        by_order = defaultdict(list)
        for event in self.records["work_order_events"]:
            by_order[event["work_order_id"]].append(event)
        return [
            self._order(sorted(e, key=lambda x: (x["event_at"], x["source_seq"])))
            for e in by_order.values()
        ]

    def _order(self, events: list[dict]) -> dict:
        created = events[0]
        site = self.sites[created["site_id"]]
        raised = _utc(created["event_at"])
        raised_on = raised.astimezone(ZoneInfo(site["timezone"])).date()
        terms = next(
            t
            for t in self.records["sla_terms"]
            if t["client_id"] == site["client_id"]
            and t["priority"] == created["priority"]
            and t["valid_from"] <= raised_on.isoformat() <= (t["valid_to"] or "9999")
        )
        used = excused = 0.0
        running, since, paused_for_client = True, raised, False
        response_used, state = None, "open"

        def tick(until: datetime) -> None:
            nonlocal used, excused, since
            hours = self._hours(site, terms["clock"], since, until)
            used += hours if running else 0
            excused += hours if paused_for_client else 0
            since = until

        for event in events[1:]:
            kind = event["event_type"]
            tick(_utc(event["event_at"]))
            if kind in ("on_site", "completed") and response_used is None:
                response_used = used
            if kind == "paused":
                paused_for_client = event["reason"].startswith("awaiting_client")
                running = not paused_for_client
            elif kind in ("resumed", "reopened"):
                running, paused_for_client, state = True, False, "open"
            elif kind in ("completed", "cancelled"):
                running, paused_for_client, state = False, False, kind
        if state == "open":
            tick(self.now)

        def outcome(hours: float, target: float, finished: bool) -> str:
            if state == "cancelled":
                return "excluded"
            if hours > target:
                return "breached"
            return "met" if finished else "pending"

        restore = outcome(used, terms["restore_hours"], state == "completed")
        return {
            "order": created["work_order_id"],
            "client": site["client_name"],
            "asset": created["asset_type"],
            "priority": created["priority"],
            "month": raised_on.replace(day=1),
            "state": state,
            "restore": restore,
            "response": outcome(
                used if response_used is None else response_used,
                terms["response_hours"],
                response_used is not None,
            ),
            "used": used,
            "excused": excused,
            "reopened": sum(e["event_type"] == "reopened" for e in events),
            "penalty": terms["penalty_usd"] if restore == "breached" else 0,
        }

    # Zones --------------------------------------------------------------------------------

    def _zones(self) -> list[dict]:
        by_zone = defaultdict(list)
        for r in self.records["zone_readings"]:
            by_zone[r["zone_id"]].append((_utc(r["read_at"]), r["temperature_c"]))
        moments = [m for rows in by_zone.values() for m, _ in rows]
        first, last = min(moments), max(moments)
        result = []
        for zone in self.records["zones"]:
            site = self.sites[zone["site_id"]]
            windows = []
            day = first.date() - timedelta(days=1)
            while day <= last.date() + timedelta(days=1):
                window = self._open_window(site, day)
                hour = window[0] if window else None
                while window and hour < window[1]:
                    if hour >= first and hour + timedelta(minutes=45) <= last:
                        windows.append(hour)
                    hour += timedelta(hours=1)
                day += timedelta(days=1)
            open_hours = set(windows)
            offset = timedelta(minutes=windows[0].minute)
            usable = comfortable = 0
            for _, run in groupby(sorted(by_zone[zone["zone_id"]]), key=lambda r: r[1]):
                run = list(run)
                if len(run) >= 12:
                    continue
                for moment, value in run:
                    start = (moment - offset).replace(minute=0, second=0) + offset
                    if start in open_hours:
                        usable += 1
                        comfortable += zone["min_c"] <= value <= zone["max_c"]
            result.append(
                {
                    "client": site["client_name"],
                    "site": site["site_name"],
                    "zone": zone["zone_name"],
                    "expected": 4 * len(windows),
                    "usable": usable,
                    "comfortable": comfortable,
                }
            )
        return result

    # Questions ----------------------------------------------------------------------------

    def _by(self, key: str, measure, rows: list[dict] | None = None) -> list[tuple]:
        groups = defaultdict(list)
        for row in self.orders if rows is None else rows:
            groups[row[key]].append(row)
        return [(name, *measure(groups[name])) for name in sorted(groups)]

    def answer(self, question: str) -> list[tuple]:
        def share(field: str):
            def measure(rows: list[dict]) -> tuple[float]:
                rated = [r[field] for r in rows if r[field] in ("met", "breached")]
                return (rated.count("met") / len(rated),)

            return measure

        def count(field: str, value: str):
            return lambda rows: sum(r[field] == value for r in rows)

        def comfort(rows: list[dict]) -> tuple[float, float]:
            usable = sum(r["usable"] for r in rows)
            return (
                sum(r["comfortable"] for r in rows) / usable,
                usable / sum(r["expected"] for r in rows),
            )

        done = [r for r in self.orders if r["state"] == "completed"]
        breached, met = count("restore", "breached"), count("restore", "met")
        overdue = [r for r in self.orders if r["state"] == "open" and r["restore"] == "breached"]
        worst = sorted(
            (z["comfortable"] / z["usable"], z["site"], z["zone"])
            for z in self.zones
            if z["usable"]
        )
        answers = {
            "sla_by_client": lambda: self._by("client", share("restore")),
            "penalties_by_month": lambda: self._by(
                "month", lambda rows: (sum(r["penalty"] for r in rows),)
            ),
            "breaches_by_priority": lambda: self._by(
                "priority", lambda rows: (breached(rows), breached(rows) + met(rows))
            ),
            "total_penalties": lambda: [(sum(r["penalty"] for r in self.orders),)],
            "open_breaches_by_client": lambda: self._by("client", lambda r: (len(r),), overdue),
            "mttr_by_asset": lambda: self._by(
                "asset", lambda rows: (fmean(r["used"] for r in rows),), done
            ),
            "response_by_client": lambda: self._by("client", share("response")),
            "first_time_fix_by_asset": lambda: self._by(
                "asset", lambda rows: (sum(r["reopened"] == 0 for r in rows) / len(rows),), done
            ),
            "volume_and_waiting": lambda: self._by(
                "client", lambda rows: (len(rows), sum(r["excused"] for r in rows))
            ),
            "comfort_by_client": lambda: self._by("client", comfort, self.zones),
            "worst_zones": lambda: [(site, zone, share) for share, site, zone in worst[:5]],
        }
        return answers[question]()


def same(actual: list[tuple], expected: list[tuple]) -> bool:
    """Equal row by row, allowing for floating-point rounding."""

    def close(a: object, b: object) -> bool:
        if hasattr(a, "date"):  # DATE_TRUNC returns a timestamp
            a = a.date()
        if isinstance(b, (int, float)) and a is not None:
            return abs(float(a) - b) < 1e-6
        return a == b

    return len(actual) == len(expected) and all(
        len(x) == len(y) and all(map(close, x, y)) for x, y in zip(actual, expected, strict=True)
    )
