output "web_app_name" {
  value = azurerm_linux_web_app.readora.name
}

output "resource_group_name" {
  value = azurerm_resource_group.main.name
}

output "chat_ui_url" {
  value = "https://${azurerm_linux_web_app.readora.default_hostname}/chat-ui/"
}

output "docs_url" {
  value = "https://${azurerm_linux_web_app.readora.default_hostname}/docs"
}
