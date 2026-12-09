# One fixed-IP reservation and one A record per host, plus the zone the records live in.

resource "unifi_client" "host" {
  for_each = var.hosts

  mac              = each.value.mac
  name             = each.key
  note             = each.value.description
  fixed_ip         = each.value.ip
  allow_existing   = true # adopt the client if it has already been seen on the network
  local_dns_record = null
}

# The zone lives on oracle's Technitium (var.technitium_url). It cannot exist until oracle's
# Technitium is installed, so the very first apply is `-target=unifi_client.host` (see infra/README.md).
resource "technitium_zone" "lan" {
  name = var.dns_zone
  type = "Primary"
}

resource "technitium_record" "host" {
  for_each = var.hosts

  zone      = technitium_zone.lan.name
  name      = "${each.key}.${var.dns_zone}"
  type      = "A"
  value     = each.value.ip
  ttl       = 300
  overwrite = true
}
