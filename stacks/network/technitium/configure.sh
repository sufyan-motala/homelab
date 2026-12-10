#!/usr/bin/env bash
# Applies Technitium DNS settings via its HTTP API. Safe to re-run.
# Technitium stores settings in its own data file (no declarative config), so this script
# is the source of truth. Run it after a fresh install, or against a new DNS server to make it identical.
#
# Usage: stacks/network/technitium/configure.sh [host]   (default host: 192.168.1.201)
# Needs TECHNITIUM_ADMIN_PASSWORD, from the environment or the repo-root .env.
# oracle (192.168.1.2) gets it from Ansible (infra/ansible/roles/technitium).
#
# Goal: lowest latency, no ad blocking. Also owns the local zone home.arpa (bottom of the file).
# Forwarders were picked by measured latency from this network (2026-12-03):
#   1.1.1.1 ~21ms, 8.8.8.8 ~23ms, Quad9 ~26-29ms, OpenDNS ~36ms.
# Re-measured from the-ark 2026-12-07 (p50/p90 ms): Cloudflare 16/20, Google 17/24-36 (spikes to 76),
# Quad9 22/25, OpenDNS 16/38, AdGuard 61/68. Cached answers 0ms; a miss costs only the upstream RTT.
set -euo pipefail

HOST="${1:-192.168.1.201}"
API="http://${HOST}:5380/api"
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
if [ -z "${TECHNITIUM_ADMIN_PASSWORD:-}" ] && [ -f "$ROOT/.env" ]; then
  set -a; . "$ROOT/.env"; set +a
fi
: "${TECHNITIUM_ADMIN_PASSWORD:?not set (environment or repo-root .env)}"

TOKEN=$(curl -fsS -X POST "$API/user/login" \
  --data-urlencode "user=admin" --data-urlencode "pass=$TECHNITIUM_ADMIN_PASSWORD" |
  python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["status"]=="ok", d; print(d["token"])')
trap 'curl -fsS -X POST "$API/user/logout" --data-urlencode "token=$TOKEN" >/dev/null' EXIT

settings=(
  # Forwarding: Cloudflare + Google over plain UDP. All four are raced on every cache miss and the
  # fastest reply wins, so one slow upstream (Google has occasional 40-80ms spikes) never shows up.
  "forwarders=1.1.1.1,8.8.8.8,1.0.0.1,8.8.4.4"
  "forwarderProtocol=Udp"
  "concurrentForwarding=true"
  "forwarderConcurrency=4"
  "forwarderTimeout=1000"
  "forwarderRetries=2"

  # No ad blocking.
  "enableBlocking=false"

  # Upstreams already validate DNSSEC; skipping local validation saves latency on cache misses.
  "dnssecValidation=false"

  # Cache: big, persisted across restarts, prefetch names queried in the last 30s before expiry.
  # Min TTL 300 also makes clients cache answers longer, saving LAN/Wi-Fi round trips for short-TTL
  # names (Discord, VS Code, Microsoft). Tradeoff: DNS-based failover can take up to 5 min to be seen.
  "cacheMaximumEntries=100000"
  "cacheMinimumRecordTtl=300"
  "saveCache=true"
  "enableCachePrefetch=true"
  "cachePrefetchTrigger=30"

  # Serve stale: always answer expired entries instantly from cache (up to 3 days old) and refresh
  # in the background. The first answer after expiry may be the previous IP.
  "serveStale=true"
  "serveStaleMaxWaitTime=0"

  # Don't rate-limit the LAN (the UDM may proxy all clients through one IP).
  "qpmLimitBypassList=192.168.1.0/24"
)

args=(--data-urlencode "token=$TOKEN")
for s in "${settings[@]}"; do args+=(--data-urlencode "$s"); done
curl -fsS -X POST "$API/settings/set" "${args[@]}" |
  python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["status"]=="ok", d; print("settings applied")'

# Local names: zone home.arpa (the reserved name for home networks) with one A record per server.
# Adding a server = one line here. Records are overwritten in place, so re-running is safe.
ZONE="home.arpa"
records=(
  "oracle=192.168.1.2"
  "the-ark=192.168.1.201"
  "argus=192.168.1.203"
)

api() { # api <path> [key=value ...]: POST, fail unless status is ok
  local path="$1"; shift
  local a=(--data-urlencode "token=$TOKEN")
  for kv in "$@"; do a+=(--data-urlencode "$kv"); done
  curl -fsS -X POST "$API/$path" "${a[@]}" |
    python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["status"]=="ok", d'
}

if ! curl -fsS -X POST "$API/zones/list" --data-urlencode "token=$TOKEN" |
  python3 -c 'import sys,json; z=sys.argv[1]; d=json.load(sys.stdin); sys.exit(0 if any(x["name"]==z for x in d["response"]["zones"]) else 1)' "$ZONE"; then
  api zones/create "zone=$ZONE" "type=Primary"
  echo "zone $ZONE created"
fi
for r in "${records[@]}"; do
  api zones/records/add "zone=$ZONE" "domain=${r%%=*}.$ZONE" "type=A" "ipAddress=${r#*=}" "ttl=300" "overwrite=true"
done
echo "records applied: ${records[*]}"
