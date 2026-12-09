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
  description = "Technitium web/API URL. Point at the-ark now; switch to oracle once it is primary DNS."
  type        = string
  default     = "http://192.168.1.201:5380"
}

variable "technitium_api_token" {
  description = "Technitium API token (set via TF_VAR_technitium_api_token)"
  type        = string
  sensitive   = true
}

variable "dns_zone" {
  description = "Existing Technitium primary zone that host names are created in"
  type        = string
}

variable "hosts" {
  description = "Hosts that get a fixed IP and an A record. Add oracle here when its hardware exists."
  type = map(object({
    mac         = string # lives only in the gitignored terraform.tfvars
    ip          = string
    description = optional(string, "")
  }))
}
