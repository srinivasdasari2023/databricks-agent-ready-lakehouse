# Proof of concept guide

How to use this repository with a client's own data. The durations are planning assumptions, not
records of past projects.

## What to prove

Agree on one sentence before starting. For example: *"The operations director can ask for the SLA of
any client in plain English, and finance agrees with the answer."*

That gives three tests, each with an owner on the client's side:

| Test | Passes when | Owner |
|---|---|---|
| The number is right | Finance recalculates 20 orders by hand and agrees with all of them | Finance |
| The difference is explained | Every order that changed since the old report has a rule behind it | Operations |
| The data stays separate | A test user of one client sees nothing of another | Security |

Do not promise an accuracy figure for the assistant. Measure it on the agreed questions and report
it.

## Plan for three weeks

| Days | Work | What changes in this repository |
|---|---|---|
| 1 to 2 | Workshop: read three real contracts together and write down every rule about time | Nothing |
| 3 to 5 | Receive two sources, orders and contracts, and write their data contracts | `contracts/*.yml` |
| 6 to 9 | Encode the rules, with one hand-calculated case for each | `work_orders.py`, `test_work_orders.py` |
| 10 to 11 | Build the bridge from the current report | `migration.py` |
| 12 | Metric view, synonyms and the ten questions people ask most | `semantics/*.yml` |
| 13 to 14 | Deploy, set up two test users, and tune the Genie Agent | `access.yml` |
| 15 | Review the three tests with their owners | |

It assumes one architect, one data engineer, a client expert for half a day each week, and a
workspace that exists on day one. Waiting for access to source data is the most common risk, so ask
for a file export and not a live connection.

Left out on purpose: sensors, notes, search, private networking and history before the current year.

## Demo in ten minutes

1. Ask the client what they think their SLA is. Write it down.
2. Show the plausible query and its answer.
3. Show the [bridge](demo-run.md#from-the-old-report-to-the-contract), one rule at a time. Stop at the
   rule that surprises them.
4. Ask the same question in Genie, and open the SQL it wrote.
5. Sign in as a user of one client and ask again.

## Questions to expect

**Why not put the rules in Power BI?** The figure would then exist in one tool. An agent, a finance
export and a second dashboard would each need their own copy.

**Why not let the assistant learn the rules from documents?** A penalty needs one answer that can be
audited. A retrieved clause still has to be interpreted each time.

**What does it cost to run?** Nobody knows before the first real run. Measure one week in dev with
`system.billing.usage`, then extrapolate from the client's volume.

**What if a contract has a rule you do not support?** It is a code change with a test. Contracts
usually differ in values, such as hours and penalties, and those are data.

## For the delivery team

A change is ready to review when:

- each new rule has a case that someone calculated by hand;
- `facility ready` passes, so an agent can use what you added;
- a breaking contract change has a new major version, and its consumers know;
- the documents say what was tested and what was not.
