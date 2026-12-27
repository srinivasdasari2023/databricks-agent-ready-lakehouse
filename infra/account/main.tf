# Account-wide objects, applied once: the groups that hold access, and the tags that the access
# policies match on. Membership comes from the identity provider and is not managed here.

terraform {
  required_version = ">= 1.9"
  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.149"
    }
  }
}

variable "databricks_account_id" {
  type        = string
  description = "Databricks account ID, from the account console."
}

variable "workspace_url" {
  type        = string
  description = "Any workspace on the metastore. Tag policies are created through a workspace."
}

provider "databricks" {
  alias      = "account"
  host       = "https://accounts.azuredatabricks.net"
  account_id = var.databricks_account_id
}

provider "databricks" {
  host = var.workspace_url
}

locals {
  # The same file generates the policies and the search index grants.
  access = yamldecode(file("${path.module}/../../src/facility_lakehouse/semantics/access.yml"))
  groups = toset(concat(
    [local.access.operations_group, local.access.contact_readers_group],
    values(local.access.clients),
  ))
}

resource "databricks_group" "facility" {
  provider     = databricks.account
  for_each     = local.groups
  display_name = each.value
}

resource "databricks_tag_policy" "client_scope" {
  tag_key     = "client_scope"
  description = "The column that holds the client. The client_rows policy filters on it."
}

resource "databricks_tag_policy" "pii" {
  tag_key     = "pii"
  description = "Personal data. The contact_details policy masks it."
}
