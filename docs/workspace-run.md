# Run on Databricks

27 December 2026, Databricks Free Edition on AWS (us-east-2), serverless compute, one 2X-Small SQL
warehouse, CLI 1.33.0. The data is the invented demo data: 1,500 work orders and 208,772 sensor
readings. The commands are in [deployment](deployment.md#databricks-free-edition).

## The job

| | First run | Second run, no new data |
|---|---|---|
| Whole job | 11 min 2 s | 7 min 56 s |
| Pipeline | 3 min 43 s | 3 min 32 s |
| Tags, policies, metric views and grants | 56 s | 51 s |
| Notes for search | 4 min 43 s | 58 s |
| Notes written | 1,514 | 0 |

The tasks add up to less than the job, because serverless compute also needs time to start.

- **Figures:** all 11 answers match the plain-Python calculation, after both runs.
- **Data quality:** 2,137 repeated and 6 damaged records were found, as many as the simulator put in.
- **Contacts:** the site table still held the real values after the second run. If the policies applied
  to the pipeline, they would have been replaced by `[hidden]`.

## Who sees what

A temporary service principal was put in one group at a time and asked the same questions. It was
deleted afterwards.

| Group | Work orders | Comfort | Search indexes |
|---|---|---|---|
| none | refused | refused | none |
| `facility-client-alder` | Alder, 373 | Alder | Alder |
| `facility-client-bluestone` | Bluestone, 363 | Bluestone | Bluestone |
| `facility-client-cobalt` | Cobalt, 255 | Cobalt | Cobalt |
| `facility-client-dune` | Dune, 509 | Dune | Dune |
| `facility-operations` | all four, 1,500 | all four | all four |
| `facility-contacts` | refused | refused | none |

`gold.fact_work_order`, `gold.dim_site` and `silver.sites` were refused to every group.

Joining a group took about five minutes to have an effect. Leaving one was only measured together
with joining the next, and both had taken effect within about five minutes.

## Genie Agent

Seven benchmark questions, asked once each, with no tuning before or after: **6 correct**.

The wrong one was *"Which five rooms are the least comfortable?"* The agent also grouped by month, so
it ranked rooms in single months. One room appeared twice, and one that belongs in the list was
missing. The answer looked plausible, which is why the benchmark compares figures.

Seven questions are too few for a reliable score. They show the method.

## Search and masking

- Each index holds exactly the notes of its client: 372, 371, 261 and 510.
- For "chiller high head pressure alarm", the first three results of every index were notes about that
  alarm. That is one query, not a measurement of relevance.

| Of 1,514 notes, those that contain | Before | After |
|---|---|---|
| The full name of a known contact | 300 | 0 |
| The first name of a known contact | 1,211 | 0 |
| A person who is in no register (left to `ai_mask`) | 74 | 0 |
| An email address | 296 | 0 |
| A phone number | 308 | 0 |

The invented notes use a few sentence patterns. Real notes will be harder.

## What went wrong

| Problem | Why local checks missed it | Now |
|---|---|---|
| Development mode puts a personal prefix on schema names, even with an empty `name_prefix`. The pipeline would not have found its tables. | `bundle validate` accepts it | Mode removed. CI [checks the resolved names](../scripts/validate_bundles.py) |
| The daily alert would have run in the dev target. | It is valid | Paused, and checked in CI |
| The deployment of the search indexes stopped at a time limit of 7 minutes, before the read grants. They were then applied by hand, as the bundle defines them. | Nothing was deployed | The time is in the instructions. The command itself has not been seen to finish |
| The next deployment planned to rebuild all indexes, because the API does not return `columns_to_sync`. | Validation does not compare with a workspace | Setting removed. The next plan showed no changes |

## Not tested

- Genie as a member of a client group.
- The contact mask on the table. The function hides a contact from someone outside the group, but no
  group may read that table yet, and the owner is exempt.
- Larger volumes, and cost.
- Anything on Azure.
