resource "azurerm_databricks_workspace" "main" {
  name                          = "dbw-${local.name}"
  resource_group_name           = azurerm_resource_group.main.name
  location                      = azurerm_resource_group.main.location
  sku                           = "premium"
  managed_resource_group_name   = "rg-${local.name}-managed"
  public_network_access_enabled = var.allow_public_workspace_access

  custom_parameters {
    no_public_ip                                         = true
    virtual_network_id                                   = azurerm_virtual_network.main.id
    public_subnet_name                                   = azurerm_subnet.databricks["host"].name
    private_subnet_name                                  = azurerm_subnet.databricks["container"].name
    public_subnet_network_security_group_association_id  = azurerm_subnet_network_security_group_association.databricks["host"].id
    private_subnet_network_security_group_association_id = azurerm_subnet_network_security_group_association.databricks["container"].id
  }
}

resource "databricks_sql_endpoint" "main" {
  name                      = "facility"
  cluster_size              = "2X-Small"
  max_num_clusters          = 1
  auto_stop_mins            = 5
  warehouse_type            = "PRO"
  enable_serverless_compute = true
}

output "workspace_url" {
  value = azurerm_databricks_workspace.main.workspace_url
}

output "warehouse_id" {
  value = databricks_sql_endpoint.main.id
}
