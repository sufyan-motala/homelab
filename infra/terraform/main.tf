# One fixed-IP reservation and one A record per host.

resource "unifi_client" "host" {
  for_each = var.hosts

  mac              = each.value.mac
  name             = each.key
  note             = each.value.description
  fixed_ip         = each.value.ip
  allow_existing   = true # adopt the client if it has already been seen on the network
  local_dns_record = null
}

resource "technitium_record" "host" {
  for_each = var.hosts

  zone      = var.dns_zone
  name      = "${each.key}.${var.dns_zone}"
  type      = "A"
  value     = each.value.ip
  ttl       = 300
  overwrite = true
}
