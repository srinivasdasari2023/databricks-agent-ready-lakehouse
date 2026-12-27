# Changelog

This project follows [Semantic Versioning](https://semver.org).

## 0.2.0 - 2026-12-27

First deployment, to Databricks Free Edition. See the [workspace run](docs/workspace-run.md).

- Serving target `free`, for a workspace that may have only one search endpoint.
- `scripts/workspace_demo.py` compares the answers of a workspace and of the Genie Agent with the
  plain-Python calculation.
- Fixed: development mode renamed the schemas, so the pipeline could not have found them.
- Fixed: the daily alert was not paused in the dev target.
- Fixed: every deployment of the serving bundle would have rebuilt the search indexes.

## 0.1.0 - 2026-12-27

First version.

- Seven data contracts with quarantine, quality counts and detection of breaking changes.
- Contract clock for opening hours, time zones, holidays and excused pauses.
- Spark Declarative Pipeline that runs on open-source Spark and is packaged for Databricks.
- Two metric views and 11 questions, checked against a separate plain-Python calculation.
- Bridge that explains the difference between the old report and the contract, rule by rule.
- Generated Unity Catalog policies, Genie Agent and search indexes, one index per client.
- Terraform for Azure and two Databricks bundles. Validated, not deployed.
