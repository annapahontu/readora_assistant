variable "subscription_id" {
  type        = string
  description = "Your Azure subscription id (az account show --query id -o tsv)"
}

variable "google_books_api_key" {
  type        = string
  sensitive   = true
  description = "Google Books key. Only in your terraform.tfvars, which git ignores"
}

variable "hardcover_token" {
  type        = string
  sensitive   = true
  description = "Hardcover token. Only in your terraform.tfvars, which git ignores"
}

variable "prefix" {
  type        = string
  default     = "readora"
  description = "Prefix for resource names (lowercase letters, numbers and hyphens)"
}

variable "location" {
  type        = string
  default     = "swedencentral"
  description = "Azure region. Must have Global Standard quota for the model"
}

variable "chat_model_name" {
  type    = string
  default = "gpt-4.1-mini"
}

variable "chat_model_version" {
  type    = string
  default = "2025-04-14"
}

variable "chat_capacity" {
  type        = number
  default     = 50
  description = "Thousands of tokens per minute for the deployment. Lower it if your quota is smaller"
}
