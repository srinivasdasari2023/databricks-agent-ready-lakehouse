# Demo run

Written by `facility demo`. All data is invented by the simulator. 61 days, 1,500 work orders, 206,702 sensor readings. The pipeline took 70 seconds with open-source Spark on one machine.

## Data contracts

The simulator repeated 2,137 records and damaged 6.

| Source | Received | Accepted | Repeated | Rejected | Fields not in contract |
| --- | --- | --- | --- | --- | --- |
| sites | 12 | 12 | 0 | 0 |  |
| holidays | 4 | 4 | 0 | 0 |  |
| sla_terms | 24 | 24 | 0 | 0 |  |
| work_order_events | 5,602 | 5,544 | 55 | 3 | mobile_app_version |
| technician_notes | 1,529 | 1,514 | 15 | 0 |  |
| zones | 36 | 36 | 0 | 0 |  |
| zone_readings | 208,772 | 206,702 | 2,067 | 3 |  |

Rejected records are kept with their reasons:

| Source | Reason |
| --- | --- |
| work_order_events | known_event_type |
| work_order_events | created_has_details |
| work_order_events | event_id: missing, ... |
| zone_readings | plausible_temperature |
| zone_readings | temperature_c: not a valid double |
| zone_readings | read_at: not a valid timestamp |

## From the old report to the contract

Each row adds one contract rule to the rules above it.

| Rule added | Orders rated | Breached | SLA | Penalties (USD) | Orders changed |
| --- | --- | --- | --- | --- | --- |
| Old report | 1,403 | 774 | 44.8% | 326,975 |  |
| Count open orders that are already late | 1,429 | 800 | 44.0% | 334,800 | 26 |
| Use the contract in force when the order was raised | 1,429 | 746 | 47.8% | 276,675 | 54 |
| Count opening hours only, where the contract says so | 1,411 | 333 | 76.4% | 184,400 | 413 |
| Stop the clock while waiting for the client | 1,405 | 148 | 89.5% | 70,125 | 185 |
| Count until the fix holds, not until the first attempt | 1,401 | 168 | 88.0% | 80,700 | 24 |

## Business questions

Each question runs against the metric views. The answer is compared with a separate calculation in plain Python.

| Question | Matches |
| --- | --- |
| What is the SLA for each client? | yes |
| How much do we owe in penalties for each month? | yes |
| How many jobs missed their target at each priority? | yes |
| What is our total penalty exposure? | yes |
| Which clients have overdue work that is still open? | yes |
| What is the MTTR for each type of equipment? | yes |
| How often do we get a technician on site in time for each client? | yes |
| What is the first-time fix rate by equipment type? | yes |
| How many tickets did each client raise, and how long did we wait for them? | yes |
| How comfortable are the buildings of each client? | yes |
| Which five rooms are the least comfortable? | yes |

### What a definition is worth

The first column is SQL that looks reasonable but skips a business rule. It was written by hand to show the risk, and is not the output of any model.

**What is the SLA for each client?** Counts wall-clock hours and ignores opening hours, client pauses and open orders.

|  | Plausible SQL | Metric view |
| --- | --- | --- |
| Alder Hospitals | 41.3% | 84.7% |
| Bluestone Offices | 40.1% | 87.3% |
| Cobalt Data Centres | 51.7% | 92.4% |
| Dune Retail | 47.1% | 88.7% |

**What is the MTTR for each type of equipment?** Averages wall-clock hours, so nights, weekends and waiting for the client count as repair time.

|  | Plausible SQL | Metric view |
| --- | --- | --- |
| air handling unit | 44.1 | 12.4 |
| chiller | 40.1 | 12.1 |
| fire panel | 44.4 | 13.0 |
| generator | 43.6 | 12.7 |
| lift | 46.8 | 13.2 |

## Who sees what

The policy functions run here with a simulated group membership. Unity Catalog itself is not part of this test.

| Member of | Work orders visible |
| --- | --- |
| `facility-operations` | Alder Hospitals: 373, Bluestone Offices: 363, Cobalt Data Centres: 255, Dune Retail: 509 |
| `facility-client-alder` | Alder Hospitals: 373 |
| `facility-client-bluestone` | Bluestone Offices: 363 |
| `facility-client-cobalt` | Cobalt Data Centres: 255 |
| `facility-client-dune` | Dune Retail: 509 |
| `someone-else` | none |

## Notes for search

1,514 notes were prepared. Of 36 contact names, phone numbers and email addresses in the client register, 0 remain in the text. The notes also mention visitors who are in no register 74 times. The local run cannot catch those. On Databricks, `ai_mask` handles them.

Publishing wrote 1,514 rows the first time and 0 when nothing had changed.

Average number of results for a top-10 search, over five queries. A shared index that is filtered afterwards loses most of them:

| Client | Shared index, filtered afterwards | Fewest | Index per client |
| --- | --- | --- | --- |
| alder | 2.2 | 1 | 10.0 |
| bluestone | 2.2 | 1 | 10.0 |
| cobalt | 1.0 | 0 | 10.0 |
| dune | 4.6 | 3 | 10.0 |
