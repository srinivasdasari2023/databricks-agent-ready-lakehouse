# Project status

Last updated: 27 December 2026, version 0.2.0.

| Area | State | Evidence |
|---|---|---|
| Contracts, pipeline and metrics | Working | 53 tests pass on Spark 4.3.0 and Delta 4.5.0 |
| End-to-end run on invented data | Working | [Recorded run](docs/demo-run.md). All 11 questions match the second calculation |
| Pipeline and job on Databricks | Working on Free Edition | [Two runs](docs/workspace-run.md), 11 of 11 answers match |
| Row rule and grants | Working in Unity Catalog | Tested with a separate identity in each of six groups |
| Contact mask | In place, and hides contacts from people outside the group | Nobody can read the table yet, so showing contacts is tested only locally |
| Metric views | Working on Databricks | Same 11 answers |
| Databricks bundles | Targets `dev` and `free` deployed with CLI 1.33.0 | Target `prod` only passes `bundle validate --strict` |
| Terraform | Passes `validate` (Terraform 1.17.3, azurerm 5.16.0, databricks 1.149.0) | Not applied |
| Genie Agent | Working | 6 of 7 benchmark questions correct in one run |
| Search indexes | Working | One for each client. Relevance looked at for one query only |
| Masking of unknown names with `ai_mask` | Working on invented notes | 0 of 4 such names left. Not tried on real notes |
| Performance | One algorithm [measured](docs/decisions.md#the-contract-clock-is-a-running-total) on one machine | Not compared on Databricks |

## Known issues

See [Limitations](README.md#limitations).
