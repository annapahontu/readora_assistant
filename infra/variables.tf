variable "subscription_id" {
  type        = string
  description = "Id de tu suscripción de Azure (az account show --query id -o tsv)"
}

variable "google_books_api_key" {
  type        = string
  sensitive   = true
  description = "Clave de Google Books. Solo en tu terraform.tfvars, que git ignora"
}

variable "hardcover_token" {
  type        = string
  sensitive   = true
  description = "Token de Hardcover. Solo en tu terraform.tfvars, que git ignora"
}

variable "prefix" {
  type        = string
  default     = "readora"
  description = "Prefijo de los nombres de los recursos (minúsculas, números y guiones)"
}

variable "location" {
  type        = string
  default     = "swedencentral"
  description = "Región de Azure. Debe tener cuota de Global Standard para el modelo"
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
  description = "Miles de tokens por minuto del despliegue. Bájalo si tu cuota es menor"
}
