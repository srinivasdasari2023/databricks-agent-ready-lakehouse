# Deployment

## Databricks Free Edition

These steps were carried out on 27 December 2026 with CLI 1.33.0. The
[workspace run](workspace-run.md) has the results. Terraform is not needed.

1. Sign in with `databricks auth login --profile <name>`, and add `--profile <name>` to the commands
   below.
2. Run `CREATE CATALOG facility_dev` in the SQL editor.
3. Create the six groups in [access.yml](../src/facility_lakehouse/semantics/access.yml) as account
   groups. A workspace admin can do this under Settings, Identity and access.
4. Create the governed tags `client_scope` and `pii`, without a list of allowed values.
5. Deploy, upload the demo data, run the job and check the figures:

```bash
uv run python scripts/workspace_demo.py files .facility/landing   # unless the demo made them
databricks bundle deploy --target dev --var warehouse_id=<id>
databricks fs cp -r .facility/landing dbfs:/Volumes/facility_dev/bronze/landing
databricks bundle run refresh --target dev --var warehouse_id=<id>
uv run python scripts/workspace_demo.py check --profile <name> --warehouse <id>
```

6. Deploy the Genie Agent and the search indexes. Free Edition allows one search endpoint, so name
   one that exists. The indexes took about 25 minutes, and the command waits for them.

```bash
cd serving
databricks bundle deploy --target free --var warehouse_id=<id> --var search_endpoint=<name>
```

A change of group membership took about five minutes to have an effect.

## Azure

> These steps have not been carried out. The code passes `terraform validate`, which checks syntax
> and not behaviour. The bundles are the ones that ran on Free Edition.

You need an Azure subscription, a Databricks account with a Unity Catalog metastore in the same
region, and account admin rights for the first step.

### 1. Account objects, once

```bash
terraform -chdir=infra/account init
terraform -chdir=infra/account apply
```

This creates the groups in [access.yml](../src/facility_lakehouse/semantics/access.yml) and the two
governed tags. Add members through your identity provider.

### 2. Environment

```bash
terraform -chdir=infra/environment init -backend-config=dev.backend.hcl
terraform -chdir=infra/environment apply -var-file=dev.tfvars
```

[variables.tf](../infra/environment/variables.tf) lists what `dev.tfvars` needs. Neither file belongs
in Git.

Then approve the two pending private endpoints on the storage account's networking page. Until that
is done, serverless compute cannot read the storage.

### 3. Tables and policies

```bash
databricks bundle deploy --target dev --var warehouse_id=<id>
databricks fs cp -r .facility/landing dbfs:/Volumes/facility_dev/bronze/landing
databricks bundle run refresh --target dev --var warehouse_id=<id>
```

The second line uploads the demo data, which `uv run facility demo` leaves in `.facility/landing`.
For real data, connect the source systems to the volume instead.

### 4. Genie Agent and search

```bash
cd serving
databricks bundle deploy --target dev --var warehouse_id=<id>
```

### 5. Check what Unity Catalog really does

The local tests cannot cover this. Do it in every new workspace, before anyone else gets access.

- [ ] As a member of one client group, `sla_performance` shows that client only.
- [ ] As a member of no group, it shows nothing.
- [ ] The same person cannot read `gold.fact_work_order` or another client's search index.
- [ ] After a second run of the job, `gold.dim_site` still holds real contact details.
- [ ] The figures match [the demo run](demo-run.md), if you uploaded the demo data.
- [ ] The benchmark questions of the Genie Agent pass. Record the score, whatever it is.
- [ ] A sample of notes contains no names. `ai_mask` uses a language model, so check it regularly.

### Production

Deploy as a service principal from CI, with workload identity federation instead of a stored secret.
Pass the same principal as `pipeline_principal`. That workflow is on the [roadmap](../ROADMAP.md).
