# Agent-ready lakehouse on Databricks

[![ci](https://github.com/srinivasdasari2023/databricks-agent-ready-lakehouse/actions/workflows/ci.yml/badge.svg)](https://github.com/srinivasdasari2023/databricks-agent-ready-lakehouse/actions/workflows/ci.yml)

A governed Databricks lakehouse for a building maintenance contractor. It turns contract clauses
into metrics that dashboards and AI agents can use without getting them wrong.

> **Status:** deployed to Databricks Free Edition (AWS, serverless) with invented data on
> 27 December 2026. The [recorded results](docs/workspace-run.md) include what went wrong. The Azure
> Terraform passes validation, but it has **never been applied**. Built with AI assistance.

## The problem

A contractor maintains chillers, lifts and generators for many clients. Each contract sets target
times and a penalty for missing them. Someone asks an AI assistant: *"What is our SLA for each
client?"*

The obvious query compares two timestamps. On this project's data it answers 41% for a client whose
contractual figure is 85%, because it does not know that:

- some contracts count opening hours only, in the building's time zone and without local holidays;
- the clock stops while the contractor waits for the client, but not while it waits for parts;
- an order counts against the contract in force when it was raised, not today's;
- a repair that fails again was not finished the first time;
- an open order can already be late.

The assistant also has to keep one client's data away from another, and keep people's phone numbers
out of its answers.

## What this project does about it

```mermaid
flowchart LR
  src["Work orders, contracts,<br/>sensors, notes"] --> bronze["Bronze<br/>raw lines"]
  bronze -- "data contracts" --> silver["Silver<br/>typed, one per key"]
  bronze -.-> q["Quarantine<br/>with reasons"]
  silver -- "contract rules" --> gold["Gold<br/>rated orders,<br/>zone comfort"]
  gold --> mv["Metric views"]
  silver --> notes["Notes without<br/>personal data"]
  mv --> genie["Genie Agent<br/>and dashboards"]
  notes --> idx["One search index<br/>per client"]
```

| Question an architect gets | Answer here |
|---|---|
| What happens to bad data? | Seven [data contracts](src/facility_lakehouse/contracts) decide. Rejected records are kept with their reasons. CI blocks breaking changes. |
| Who defines "SLA"? | Two [Unity Catalog metric views](src/facility_lakehouse/semantics). Each formula exists once, with synonyms for people and agents. |
| How do you know the numbers are right? | A [second calculation](src/facility_lakehouse/oracle.py) in plain Python, without Spark, must give the same answers. |
| Who can see what? | [Tag-based row and column policies](src/facility_lakehouse/governance.py), and access that is granted only after they exist. |
| Is the data fit for an agent? | [Six checks](src/facility_lakehouse/readiness.py) in CI, such as "no word means two different measures". |
| How do you replace the old report? | A [rule-by-rule bridge](src/facility_lakehouse/migration.py) from the old figure to the new one. |

## Results on Databricks

| Check | Result |
|---|---|
| Business questions on a SQL warehouse, compared with the second calculation | 11 of 11 match |
| Clients that a member of one client group can see | Its own only, in the metric views and in search |
| Genie Agent on 7 benchmark questions, one run, no tuning | 6 correct |
| Notes with a known contact's full name, before and after masking | 300 and 0, of 1,514 |
| Second run of the job | No search rows rewritten, no figure changed |

[How each was measured, and the wrong answer](docs/workspace-run.md).

## Results on the demo data

All 11 business questions match the second calculation. The most useful output is the bridge from
the old report to the contract. Each row adds one rule:

| Rule added | SLA | Penalties (USD) |
|---|---|---|
| Old report | 44.8% | 326,975 |
| Count open orders that are already late | 44.0% | 334,800 |
| Use the contract in force when the order was raised | 47.8% | 276,675 |
| Count opening hours only, where the contract says so | 76.4% | 184,400 |
| Stop the clock while waiting for the client | 89.5% | 70,125 |
| Count until the fix holds, not until the first attempt | 88.0% | 80,700 |

The data comes from a simulator, so the size of each step says nothing about a real contractor. The
method does: every difference has a name and a list of orders behind it. See the
[full demo run](docs/demo-run.md).

## Run it

You need [uv](https://docs.astral.sh/uv/) and Java 17 or 21. The first run downloads Spark and Delta.
It was tested on Linux. On Windows, use WSL.

```bash
uv sync
uv run facility demo    # invent data, run the pipeline, check every answer (about 3 minutes)
uv run facility ready   # check that the definitions are fit for an AI agent
uv run pytest           # 53 tests
```

The demo runs [the same pipeline file](pipeline/facility.py) that the Databricks bundle deploys.
Only the file reader differs.

## Repository

| Path | Content |
|---|---|
| [`src/facility_lakehouse/contracts`](src/facility_lakehouse/contracts) | Data contracts and the code that enforces them |
| [`src/facility_lakehouse/transform`](src/facility_lakehouse/transform) | Contract clock, order rating, comfort and note preparation |
| [`src/facility_lakehouse/semantics`](src/facility_lakehouse/semantics) | Tables, metric views, checked questions and access list |
| [`pipeline`](pipeline) | Spark Declarative Pipeline |
| [`databricks.yml`](databricks.yml), [`resources`](resources) | Bundle for the schemas, pipeline, job and alert |
| [`serving`](serving) | Bundle for the Genie Agent and search indexes |
| [`infra`](infra) | Terraform for Azure networking, storage, workspace and Unity Catalog |
| [`docs/generated`](docs/generated) | The Unity Catalog SQL that the job applies, for review |

## Documentation

- [Architecture](docs/architecture.md): how the parts fit, and the security model
- [Design decisions](docs/decisions.md): what was chosen, what was not, and what it costs
- [Deployment](docs/deployment.md): the steps for Databricks Free Edition and for Azure
- [Workspace run](docs/workspace-run.md): results on Databricks, including the failures
- [Proof of concept guide](docs/poc-guide.md): how to use this with a client's data
- [Project status](PROJECT_STATUS.md), [roadmap](ROADMAP.md) and [changelog](CHANGELOG.md)

## Limitations

- It ran in one small Databricks workspace, on 1,500 work orders. Cost and larger volumes are not
  measured, and the Azure network and storage code was never applied.
- Genie was tested with the owner's login only, not as a client user.
- No group can read the table with contact details yet, so the effect of the contact mask on it has
  been tested only on open-source Spark.
- Open-source Spark reads an older metric view format. For tests, the
  [definitions are translated](src/facility_lakehouse/semantics/__init__.py). CI therefore tests their
  formulas, but not their Databricks syntax.
- Orders for an unknown building, and notes for an unknown order, are left out without a warning.
- Removing personal data locally covers known contacts, phone numbers and email addresses. Other
  names need `ai_mask`.
- Every table except bronze is recalculated on each run, unless Databricks can refresh it
  incrementally.

## Licence

[MIT](LICENSE)
