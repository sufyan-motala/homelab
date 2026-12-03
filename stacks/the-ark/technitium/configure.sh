#!/usr/bin/env bash
# Applies Technitium DNS settings via its HTTP API. Safe to re-run.
# Technitium stores settings in its own data file (no declarative config), so this script
# is the source of truth. Run it after a fresh install, or against a new DNS server to make it identical.
#
# Usage: stacks/the-ark/technitium/configure.sh [host]   (default host: 192.168.1.201)
# Needs TECHNITIUM_ADMIN_PASSWORD in the repo-root .env.
#
# Goal: lowest latency, no ad blocking.
# Forwarders were picked by measured latency from this network (2026-12-03):
#   1.1.1.1 ~21ms, 8.8.8.8 ~23ms, Quad9 ~26-29ms, OpenDNS ~36ms.
set -euo pipefail

HOST="${1:-192.168.1.201}"
API="http://${HOST}:5380/api"
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
set -a; . "$ROOT/.env"; set +a
: "${TECHNITIUM_ADMIN_PASSWORD:?missing in .env}"

TOKEN=$(curl -fsS -X POST "$API/user/login" \
  --data-urlencode "user=admin" --data-urlencode "pass=$TECHNITIUM_ADMIN_PASSWORD" |
  python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["status"]=="ok", d; print(d["token"])')
trap 'curl -fsS -X POST "$API/user/logout" --data-urlencode "token=$TOKEN" >/dev/null' EXIT

settings=(
  # Forwarding: Cloudflare + Google over plain UDP, queried concurrently; fastest reply wins.
  "forwarders=1.1.1.1,8.8.8.8,1.0.0.1,8.8.4.4"
  "forwarderProtocol=Udp"
  "concurrentForwarding=true"
  "forwarderConcurrency=2"
  "forwarderTimeout=1000"
  "forwarderRetries=2"

  # No ad blocking.
  "enableBlocking=false"

  # Upstreams already validate DNSSEC; skipping local validation saves latency on cache misses.
  "dnssecValidation=false"

  # Cache: big, persisted across restarts, prefetch names queried in the last 30s before expiry.
  "cacheMaximumEntries=100000"
  "cacheMinimumRecordTtl=60"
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
