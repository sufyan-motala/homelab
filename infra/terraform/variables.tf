variable "unifi_url" {
  description = "UniFi gateway URL"
  type        = string
  default     = "https://192.168.1.1"
}

variable "unifi_api_key" {
  description = "UniFi Network API key (set via TF_VAR_unifi_api_key)"
  type        = string
  sensitive   = true
}

variable "technitium_url" {
  description = "Technitium web/API URL. oracle is the network's only DNS server."
  type        = string
  default     = "http://192.168.1.2:5380"
}

variable "technitium_api_token" {
  description = "Technitium API token (set via TF_VAR_technitium_api_token)"
  type        = string
  sensitive   = true
}

variable "dns_zone" {
  description = "Primary zone that host names are created in (Terraform creates it)"
  type        = string
  default     = "home.arpa"
}

variable "hosts" {
  description = "Hosts that get a fixed IP and an A record"
  type = map(object({
    mac         = string # lives only in the gitignored terraform.tfvars
    ip          = string
    description = optional(string, "")
  }))
}
