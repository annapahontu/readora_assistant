terraform {
  required_version = ">= 1.5"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "azurerm" {
  features {}
  subscription_id = var.subscription_id
}

resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}

resource "random_password" "storage_secret" {
  length  = 32
  special = false
}

locals {
  name = "${var.prefix}-${random_string.suffix.result}"
}

resource "azurerm_resource_group" "main" {
  name     = "rg-${local.name}"
  location = var.location
}

resource "azurerm_cognitive_account" "foundry" {
  name                  = "${local.name}-foundry"
  location              = azurerm_resource_group.main.location
  resource_group_name   = azurerm_resource_group.main.name
  kind                  = "AIServices"
  sku_name              = "S0"
  custom_subdomain_name = "${local.name}-foundry"
}

resource "azurerm_cognitive_deployment" "chat" {
  name                 = var.chat_model_name
  cognitive_account_id = azurerm_cognitive_account.foundry.id

  model {
    format  = "OpenAI"
    name    = var.chat_model_name
    version = var.chat_model_version
  }

  sku {
    name     = "GlobalStandard"
    capacity = var.chat_capacity
  }
}

resource "azurerm_service_plan" "main" {
  name                = "asp-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  os_type             = "Linux"
  sku_name            = "F1"
}

resource "azurerm_linux_web_app" "readora" {
  name                = local.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  service_plan_id     = azurerm_service_plan.main.id
  https_only          = true

  site_config {
    always_on          = false
    websockets_enabled = true
    ftps_state         = "FtpsOnly"
    app_command_line   = "gunicorn -w 1 -k uvicorn.workers.UvicornWorker --timeout 120 app.main:app"

    application_stack {
      python_version = "3.12"
    }
  }

  app_settings = {
    FOUNDRY_ENDPOINT               = "https://${azurerm_cognitive_account.foundry.custom_subdomain_name}.openai.azure.com/openai/v1"
    FOUNDRY_KEY                    = azurerm_cognitive_account.foundry.primary_access_key
    FOUNDRY_CHAT_DEPLOYMENT        = azurerm_cognitive_deployment.chat.name
    GOOGLE_BOOKS_API_KEY           = var.google_books_api_key
    HARDCOVER_TOKEN                = var.hardcover_token
    STORAGE_SECRET                 = random_password.storage_secret.result
    SCM_DO_BUILD_DURING_DEPLOYMENT = "true"
  }
}
