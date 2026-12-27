resource "azurerm_storage_account" "lake" {
  name                            = "stfacility${var.environment}${substr(sha256(azurerm_resource_group.main.id), 0, 6)}"
  resource_group_name             = azurerm_resource_group.main.name
  location                        = azurerm_resource_group.main.location
  account_tier                    = "Standard"
  account_replication_type        = var.environment == "prod" ? "ZRS" : "LRS"
  is_hns_enabled                  = true
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  allow_nested_items_to_be_public = false
  default_to_oauth_authentication = true

  # Closed to every network. Two paths stay open: Unity Catalog, through the access connector
  # named here, and serverless compute, through the private endpoints below.
  network_rules {
    default_action = "Deny"
    bypass         = ["None"]
    private_link_access {
      endpoint_resource_id = azurerm_databricks_access_connector.lake.id
    }
  }
}

resource "azurerm_storage_data_lake_gen2_filesystem" "lake" {
  name               = "lakehouse"
  storage_account_id = azurerm_storage_account.lake.id
}

resource "azurerm_databricks_access_connector" "lake" {
  name                = "dbac-${local.name}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "lake" {
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_databricks_access_connector.lake.identity[0].principal_id
}

# Serverless compute runs in Databricks' own network and reaches the storage account through
# private endpoints that Databricks owns. Azure leaves them pending: approve both once, on the
# storage account's networking page, before the first run.
resource "databricks_mws_network_connectivity_config" "main" {
  provider = databricks.account
  name     = local.name
  region   = var.location
}

resource "databricks_mws_ncc_binding" "main" {
  provider                       = databricks.account
  network_connectivity_config_id = databricks_mws_network_connectivity_config.main.network_connectivity_config_id
  workspace_id                   = azurerm_databricks_workspace.main.workspace_id
}

resource "databricks_mws_ncc_private_endpoint_rule" "lake" {
  provider                       = databricks.account
  for_each                       = toset(["dfs", "blob"])
  network_connectivity_config_id = databricks_mws_network_connectivity_config.main.network_connectivity_config_id
  resource_id                    = azurerm_storage_account.lake.id
  group_id                       = each.value
}
