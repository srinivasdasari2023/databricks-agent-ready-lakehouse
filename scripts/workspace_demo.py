"""Demo data for a real workspace, and a check of the figures there. Needs no Spark.

    uv run python scripts/workspace_demo.py files .facility/landing
    uv run python scripts/workspace_demo.py check --profile <name> --warehouse <id>

``check`` asks every question of semantics/questions.yml on a SQL warehouse, and compares the
answers with the plain-Python calculation of the same records. It only reads.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from facility_lakehouse.oracle import Oracle, same
from facility_lakehouse.semantics import questions
from facility_lakehouse.simulator import Simulator, deliver

NUMBERS = {"BYTE", "SHORT", "INT", "LONG", "FLOAT", "DOUBLE", "DECIMAL"}


def _api(profile: str, method: str, path: str, body: dict | None = None) -> dict:
    command = ["databricks", "api", method, path, "--profile", profile]
    with tempfile.TemporaryDirectory() as folder:
        if body is not None:
            file = Path(folder, "body.json")
            file.write_text(json.dumps(body), "utf-8")
            command += ["--json", f"@{file}"]
        done = subprocess.run(  # noqa: S603
            command, capture_output=True, encoding="utf-8", check=False
        )
    if done.returncode:
        raise RuntimeError(done.stderr.strip())
    return json.loads(done.stdout)


def value(text: str | None, kind: str) -> object:
    """The API returns every value as text."""
    if text is None:
        return None
    if kind in NUMBERS:
        return float(text)
    if kind in ("DATE", "TIMESTAMP"):
        return datetime.fromisoformat(text).date()
    return text


def ask(profile: str, warehouse: str, sql: str) -> list[tuple]:
    path = "/api/2.0/sql/statements"
    body = {"warehouse_id": warehouse, "statement": sql, "wait_timeout": "50s"}
    result = _api(profile, "post", path, body)
    while result["status"]["state"] in ("PENDING", "RUNNING"):
        time.sleep(3)
        result = _api(profile, "get", f"{path}/{result['statement_id']}")
    if result["status"]["state"] != "SUCCEEDED":
        raise RuntimeError(result["status"].get("error", {}).get("message", "failed"))
    kinds = [c["type_name"] for c in result["manifest"]["schema"]["columns"]]
    return [
        tuple(value(cell, kind) for cell, kind in zip(row, kinds, strict=True))
        for row in result["result"].get("data_array", [])
    ]


def check(profile: str, warehouse: str, catalog: str) -> int:
    oracle = Oracle(Simulator().run().records)
    failed = 0
    for question in questions():
        expected = oracle.answer(question["id"])
        try:
            actual = ask(profile, warehouse, question["sql"].replace("{catalog}", catalog))
        except RuntimeError as error:
            failed += 1
            print(f"ERROR  {question['id']}: {error}")
            continue
        right = same(actual, expected)
        failed += not right
        print(f"{'ok    ' if right else 'WRONG '} {question['id']}")
        if not right:
            print(f"       workspace: {actual}\n       expected:  {expected}")
    print(f"{len(questions()) - failed} of {len(questions())} answers match")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(required=True, dest="command")
    files = commands.add_parser("files", help="write the files of the source systems")
    files.add_argument("folder", type=Path)
    checked = commands.add_parser("check", help="compare the answers of a workspace")
    checked.add_argument("--profile", required=True)
    checked.add_argument("--warehouse", required=True)
    checked.add_argument("--catalog", default="facility_dev")
    args = parser.parse_args()
    if args.command == "check":
        return check(args.profile, args.warehouse, args.catalog)
    if args.folder.exists():
        print(f"{args.folder} exists already. Choose a new folder.")
        return 1
    print(deliver(Simulator().run(), args.folder))
    return 0


if __name__ == "__main__":
    sys.exit(main())
