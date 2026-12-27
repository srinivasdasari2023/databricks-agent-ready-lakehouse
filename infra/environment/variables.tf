variable "subscription_id" {
  type        = string
  description = "Azure subscription."
}

variable "databricks_account_id" {
  type        = string
  description = "Databricks account ID, from the account console."
}

variable "environment" {
  type        = string
  description = "dev or prod."
  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "Use dev or prod."
  }
}

variable "location" {
  type        = string
  description = "Azure region. The metastore must be in the same one."
  default     = "uksouth"
}

variable "address_space" {
  type        = string
  description = "A /22 that does not overlap other networks. Dev and prod need different ones."
}

variable "allow_public_workspace_access" {
  type        = bool
  description = "Whether people reach the workspace over the internet. If false, they need the private endpoint."
  default     = true
}

variable "deployer" {
  type        = string
  description = "Application ID of the service principal that deploys the bundles."
}
