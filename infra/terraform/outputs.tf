output "host_fqdns" {
  value = { for k, r in technitium_record.host : k => r.name }
}

output "host_ips" {
  value = { for k, v in var.hosts : k => v.ip }
}
