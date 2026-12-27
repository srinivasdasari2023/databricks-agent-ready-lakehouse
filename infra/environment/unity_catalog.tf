locals {
  catalog = "facility_${var.environment}"
}

resource "databricks_storage_credential" "lake" {
  name           = "facility-${var.environment}"
  comment        = "Managed identity. There is no secret to store or rotate."
  isolation_mode = "ISOLATION_MODE_ISOLATED"
  azure_managed_identity {
    access_connector_id = azurerm_databricks_access_connector.lake.id
  }
  depends_on = [azurerm_role_assignment.lake]
}

resource "databricks_external_location" "lake" {
  name            = "facility-${var.environment}"
  credential_name = databricks_storage_credential.lake.name
  isolation_mode  = "ISOLATION_MODE_ISOLATED"
  url = format(
    "abfss://%s@%s.dfs.core.windows.net/",
    azurerm_storage_data_lake_gen2_filesystem.lake.name,
    azurerm_storage_account.lake.name,
  )
}

# Isolated: only this environment's workspace can open the catalog, whatever the grants say.
resource "databricks_catalog" "facility" {
  name           = local.catalog
  comment        = "Service levels and comfort in client buildings (${var.environment})"
  storage_root   = "${databricks_external_location.lake.url}managed"
  isolation_mode = "ISOLATED"
}

# The deployer owns what it creates. Access for people is granted by the job, after the policies
# that protect the data are in place.
resource "databricks_grants" "facility" {
  catalog = databricks_catalog.facility.name
  grant {
    principal = var.deployer
    privileges = [
      "USE_CATALOG", "CREATE_SCHEMA", "APPLY_TAG", "MANAGE",
    ]
  }
}
