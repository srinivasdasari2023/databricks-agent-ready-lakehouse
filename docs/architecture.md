# Architecture

## Data flow

| Layer | Tables | Rule |
|---|---|---|
| Bronze | One per source | Lines are stored exactly as delivered. Nothing is parsed, so nothing can be lost. |
| Silver | One per source | Only records that meet the data contract, one per key. The latest delivery wins. |
| Gold | `dim_site`, `fact_work_order`, `fact_zone_hour` | Contract rules applied. Columns and comments come from [products.yml](../src/facility_lakehouse/semantics/products.yml). |
| Semantics | `sla_performance`, `comfort_performance` | Metric views. The only thing that people and agents can query. |
| Retrieval | `notes_<client>` | Technician notes without personal data, one table and one search index for each client. |
| Ops | `data_quality`, `quarantine` | Counts for each source, and every rejected record with its reasons. |

[One job](../resources/facility.job.yml) runs every four hours: refresh the tables, then apply the
policies and update the search tables.

## The contract clock

The hard part of the business logic is counting time as a contract does. Each building has a
calendar with a running total of its open seconds. A moment has a position on that total, and the
time between two moments is a subtraction.

```text
Building open 08:00 to 18:00

Day          Mon      Tue      Wed
Open before  0 h      10 h     20 h

Raised    Mon 16:00  ->  position  8 h
Restored  Wed 09:00  ->  position 21 h
Elapsed                           13 h
```

An order's status changes cut its life into intervals. The clock runs in some and not in others.
[work_orders.py](../src/facility_lakehouse/transform/work_orders.py) adds up those that run.

"Now" is the time of the last event received. If the feed is late, open orders do not turn into
breaches just because the wall clock moved on.

## Security

### Storage and network

Set up by [Terraform](../infra/environment):

- The storage account denies all networks. Unity Catalog reaches it through a managed identity, and
  serverless compute reaches it through private endpoints. Account keys are switched off.
- The workspace has no public IP addresses on compute, and its own private endpoint.
- Each environment has its own workspace, storage and catalog. The catalog is bound to its
  workspace, so a wrong grant in dev cannot open prod.

### Access to data

```mermaid
flowchart TB
  person["Person or agent"] -- "SELECT" --> mv["Metric view"]
  mv --> policy{"Policies on gold,<br/>checked for the person"}
  policy -- "client_rows" --> rows["Only their clients"]
  policy -- "contact_details" --> mask["Contacts hidden"]
  person -- "SELECT" --> index["Their client's<br/>search index"]
```

- People get `SELECT` on the metric views and nothing on the tables underneath. Databricks checks
  row and column policies [against the person who asks](https://docs.databricks.com/aws/en/uc-semantics/metric-views/manage),
  not against the owner of the view.
- Policies find their columns by tag. An untagged column is therefore an unprotected column. The
  [govern step](../src/facility_lakehouse/governance.py) reads the tags back and stops before
  granting access if any is missing.
- The pipeline's identity is exempt from the policies. Otherwise a refresh would
  [store the masked values permanently](https://docs.databricks.com/aws/en/data-governance/unity-catalog/abac/requirements).
- A search index ignores the policies of its source table. That is why each client has its own.

[The SQL for prod](generated/unity_catalog_prod.sql) shows all of it in the order it runs.

## What an agent gets

The [Genie Agent](../serving/generated/prod/genie_agent.json) is generated, not written by hand:

- It sees two metric views and no tables, so it cannot rebuild a formula or read a raw column.
- Descriptions and synonyms come from the metric views, so there is one place to correct them.
- Some checked questions teach it and others test it. No question does both.
- It must report sensor coverage next to comfort, because a dead sensor raises no complaints.

Custom agents can use the same metric views, plus the search index of one client.

## Observability

- `ops.data_quality` counts what each source sent, and names fields that no contract mentions.
- An [alert](../resources/rejected_records.alert.yml) reports when more than 1% of a source is
  rejected.
- Changes to the definitions go through Git, and CI checks them before they can be deployed.
