provider "unifi" {
  api_url        = var.unifi_url
  api_key        = var.unifi_api_key
  allow_insecure = true # UDM Pro uses a self-signed certificate
}

provider "technitium" {
  server_url = var.technitium_url
  api_token  = var.technitium_api_token
}
