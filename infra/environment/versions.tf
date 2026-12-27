terraform {
  required_version = ">= 1.9"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.149"
    }
  }
  # Set the storage account and container with: terraform init -backend-config=...
  backend "azurerm" {}
}

provider "azurerm" {
  subscription_id = var.subscription_id
  # Storage is reached with Entra ID. Account keys are switched off.
  storage_use_azuread = true
  features {}
}

provider "databricks" {
  host = azurerm_databricks_workspace.main.workspace_url
}

provider "databricks" {
  alias      = "account"
  host       = "https://accounts.azuredatabricks.net"
  account_id = var.databricks_account_id
}
