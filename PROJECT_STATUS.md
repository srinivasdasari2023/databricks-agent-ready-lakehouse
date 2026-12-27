# Project status

Last updated: 27 December 2026, version 0.1.0.

| Area | State | Evidence |
|---|---|---|
| Contracts, pipeline and metrics | Working | 53 tests pass on Spark 4.3.0 and Delta 4.5.0 |
| End-to-end run on invented data | Working | [Recorded run](docs/demo-run.md). All 11 questions match the second calculation |
| Row and column rules | Logic tested with simulated groups | Not run in Unity Catalog |
| Metric view definitions | Formulas tested through a translation | Databricks syntax not run |
| Databricks bundles | Pass `bundle validate --strict` (CLI 1.33.0) against a local stub | Not deployed |
| Terraform | Passes `validate` (Terraform 1.17.3, azurerm 5.16.0, databricks 1.149.0) | Not applied |
| Genie Agent and search indexes | Generated | Not created. Answer quality not measured |
| Masking of unknown names with `ai_mask` | Written | Not run |
| Performance | One algorithm [measured](docs/decisions.md#the-contract-clock-is-a-running-total) on one machine | Not measured on Databricks |

## Known issues

See [Limitations](README.md#limitations).
