terraform {
  required_version = ">= 1.6"

  required_providers {
    unifi = {
      source  = "ubiquiti-community/unifi"
      version = "~> 0.70"
    }
    technitium = {
      source  = "bartei/technitium"
      version = "~> 1.0"
    }
  }
}
