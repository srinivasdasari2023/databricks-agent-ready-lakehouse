# Design decisions

Each entry gives the choice, the alternative and what the choice costs.

## Agents see metric views, not tables

**Alternative:** give the agent the gold tables, with instructions on how to calculate.

Written instructions are advice, and a metric view is the only calculation available. On the demo
data, plausible SQL over the gold table reports an SLA of 41% where the contract gives 85%.

**Cost:** the agent cannot answer questions that no measure covers. It has to say so, and someone has
to add the measure.

## Policies by tag, not filters on each table

**Alternative:** `ALTER TABLE ... SET ROW FILTER` on every table.

Two policies cover the whole schema, table owners cannot remove them, and a new table is covered once
its columns are tagged.

**Cost:** a forgotten tag means no protection and no error. Three things guard against that: a CI
check on the definitions, a check on the live tags before any grant, and no direct grants on gold.

## One search index per client

**Alternative:** one shared index, with results filtered by client afterwards.

An index does not apply the row policies of its source. Filtering afterwards would work as a security
measure if a trusted function did it, but it loses results: the search returns the best ten for
everybody, and most belong to someone else. In the demo a client got between 1 and 4.6 of its 10
results on average, and at least one query returned none.

**Cost:** more indexes. This suits a contractor with tens of clients, not thousands. With thousands,
use a trusted service that filters inside the search, and test it as a security boundary.

## Search tables are merged, not recalculated

**Alternative:** point the indexes at the pipeline's own table.

The pipeline may rewrite the whole table, and every rewritten note would be masked and embedded
again. A hash finds the notes that changed, and only those are touched. When nothing has changed, no
row is written.

**Cost:** one more job step, and tables outside the pipeline.

## The contract clock is a running total

**Alternative:** expand each interval into days and add up the opening hours.

Measured with [benchmarks/clock.py](../benchmarks/clock.py) on 400,000 intervals. Median of 3 runs in
seconds, open-source Spark 4.3 on 4 cores:

| Intervals up to | Expand | Running total |
|---|---|---|
| 4 days | 0.79 | 1.07 |
| 60 days | 2.15 | 0.84 |
| 360 days | 9.00 | 0.93 |

The time stays flat because the number of rows does not grow. For very short intervals, expanding is
slightly faster. Maintenance orders wait for parts and approvals, so long intervals are normal.

**Cost:** the calendar must cover the whole period, and the idea needs a diagram to explain.

## Contracts are enforced in our own code

**Alternative:** pipeline expectations, which Databricks shows in its interface.

Expectations drop or count bad rows, but do not keep the reasons next to the record. They also do not
exist in open-source Spark, so they could not be tested on a laptop.

**Cost:** the Databricks pipeline screen does not show these results. `ops.data_quality` does.

## Bronze keeps raw lines

**Alternative:** let the reader infer or evolve the schema.

A line that cannot be parsed today can be parsed after a fix, without asking the source to send it
again. A new field appears in the quality table and changes nothing else.

**Cost:** every silver refresh parses JSON again.

## Two bundles

**Alternative:** one bundle for everything.

A search index and a Genie Agent need tables that exist, and the tables appear only after the first
run. Two bundles make that order explicit.

**Cost:** two deployments.

## Serverless compute

**Alternative:** job clusters in the workspace network.

There is no cluster to size, patch or leave running, and a job that runs six times a day does not
justify one.

**Cost:** serverless runs outside our network, so storage needs private endpoints that Databricks
owns and that someone has to approve once.
