# Deployment

> These steps have not been carried out yet. The code passes `terraform validate` and
> `databricks bundle validate --strict`, which check syntax and not behaviour.

You need an Azure subscription, a Databricks account with a Unity Catalog metastore in the same
region, and account admin rights for the first step.

## 1. Account objects, once

```bash
terraform -chdir=infra/account init
terraform -chdir=infra/account apply
```

This creates the groups in [access.yml](../src/facility_lakehouse/semantics/access.yml) and the two
governed tags. Add members through your identity provider.

## 2. Environment

```bash
terraform -chdir=infra/environment init -backend-config=dev.backend.hcl
terraform -chdir=infra/environment apply -var-file=dev.tfvars
```

[variables.tf](../infra/environment/variables.tf) lists what `dev.tfvars` needs. Neither file belongs
in Git.

Then approve the two pending private endpoints on the storage account's networking page. Until that
is done, serverless compute cannot read the storage.

## 3. Tables and policies

```bash
databricks bundle deploy --target dev --var warehouse_id=<id>
databricks fs cp -r .facility/landing dbfs:/Volumes/facility_dev/bronze/landing
databricks bundle run refresh --target dev --var warehouse_id=<id>
```

The second line uploads the demo data, which `uv run facility demo` leaves in `.facility/landing`.
For real data, connect the source systems to the volume instead.

## 4. Genie Agent and search

```bash
cd serving
databricks bundle deploy --target dev --var warehouse_id=<id>
```

## 5. Check what Unity Catalog really does

The local tests cannot cover this. Do it before anyone else gets access.

- [ ] As a member of one client group, `sla_performance` shows that client only.
- [ ] As a member of no group, it shows nothing.
- [ ] The same person cannot read `gold.fact_work_order` or another client's search index.
- [ ] After a second run of the job, `gold.dim_site` still holds real contact details.
- [ ] The figures match [the demo run](demo-run.md), if you uploaded the demo data.
- [ ] The benchmark questions of the Genie Agent pass. Record the score, whatever it is.
- [ ] A sample of notes contains no names. `ai_mask` uses a language model, so check it regularly.

## Production

Deploy as a service principal from CI, with workload identity federation instead of a stored secret.
Pass the same principal as `pipeline_principal`. That workflow is on the [roadmap](../ROADMAP.md).
