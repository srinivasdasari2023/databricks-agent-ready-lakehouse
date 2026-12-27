"""Command line entry point."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def _demo(args: argparse.Namespace) -> int:
    from facility_lakehouse import demo

    report, passed = demo.run(args.workdir, args.days, args.orders)
    if args.report:
        args.report.write_text(report, "utf-8")
    print(report)
    print("Every check passed." if passed else "SOME CHECKS FAILED.")
    return 0 if passed else 1


def _render(args: argparse.Namespace) -> int:
    from facility_lakehouse import render

    if not args.check:
        render.render(Path.cwd())
        return 0
    old = render.stale(Path.cwd())
    for name in old:
        print(f"Out of date: {name}. Run `facility render`.")
    return 1 if old else 0


def _ready(args: argparse.Namespace) -> int:
    from facility_lakehouse.readiness import problems

    results = problems()
    for check, found in results.items():
        print(f"{'FAIL' if found else 'ok':5} {check}")
        for problem in found:
            print(f"        {problem}")
    return 1 if any(results.values()) else 0


def _compat(args: argparse.Namespace) -> int:
    """Compare the contracts with those of another Git revision."""
    from facility_lakehouse import contracts

    folder = "src/facility_lakehouse/contracts"
    failed = False
    for dataset in contracts.DATASETS:
        shown = subprocess.run(  # noqa: S603
            ["git", "show", f"{args.base}:{folder}/{dataset}.yml"],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        )
        if shown.returncode:
            print(f"{dataset}: new contract")
            continue
        old, new = contracts.parse(shown.stdout), contracts.load(dataset)
        changes = contracts.breaking_changes(old, new)
        major = int(new.version.split(".")[0]) > int(old.version.split(".")[0])
        for change in changes:
            print(f"{dataset}: {change}")
        if changes and not major:
            print(f"{dataset}: a breaking change needs a new major version, not {new.version}")
            failed = True
    return 1 if failed else 0


def _govern(args: argparse.Namespace) -> int:
    from pyspark.sql import SparkSession

    from facility_lakehouse import governance

    governance.apply(SparkSession.builder.getOrCreate(), args.catalog, args.pipeline_principal)
    return 0


def _publish(args: argparse.Namespace) -> int:
    from databricks.sdk import WorkspaceClient
    from pyspark.sql import SparkSession

    from facility_lakehouse import publish

    spark = SparkSession.builder.getOrCreate()
    changes = publish.publish(spark, f"{args.catalog}.retrieval", mask_people=True)
    print(f"Rows changed: {changes}")
    print(f"Indexes synced: {publish.sync_indexes(WorkspaceClient(), args.catalog, changes)}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="facility", description=__doc__)
    commands = parser.add_subparsers(required=True)

    demo = commands.add_parser("demo", help="run everything locally on invented data")
    demo.add_argument("--workdir", type=Path, default=Path(".facility"))
    demo.add_argument("--days", type=int, default=61)
    demo.add_argument("--orders", type=int, default=1500)
    demo.add_argument("--report", type=Path, help="also write the report to this file")
    demo.set_defaults(run=_demo)

    render = commands.add_parser("render", help="write the generated deployment files")
    render.add_argument("--check", action="store_true", help="fail if they are out of date")
    render.set_defaults(run=_render)

    ready = commands.add_parser("ready", help="check that the data is fit for an AI agent")
    ready.set_defaults(run=_ready)

    compat = commands.add_parser("compat", help="find breaking changes in the data contracts")
    compat.add_argument("--base", default="origin/main", help="Git revision to compare with")
    compat.set_defaults(run=_compat)

    govern = commands.add_parser("govern", help="on Databricks: apply tags, policies and grants")
    govern.add_argument("--catalog", required=True)
    govern.add_argument("--pipeline-principal", required=True)
    govern.set_defaults(run=_govern)

    publish = commands.add_parser("publish", help="on Databricks: update the search tables")
    publish.add_argument("--catalog", required=True)
    publish.set_defaults(run=_publish)

    args = parser.parse_args()
    # Databricks treats any SystemExit as a failed task, so exit only on failure.
    if code := args.run(args):
        sys.exit(code)
