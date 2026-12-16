#!/usr/bin/env bash
# Keeps the iPhone bridge up: usbmuxd -> iOS 17+ tunnel -> WebDriverAgent -> port 8100 -> mobile-mcp on :3000/mcp.
# Resilient to the phone being unplugged or rebooted: the WDA loop waits for it and relaunches WDA.
# Supervision: if usbmuxd, the tunnel, mobile-mcp or the WDA loop dies, the container exits non-zero
# so `restart: unless-stopped` brings everything back clean.
set -uo pipefail
: "${WDA_BUNDLE_ID:?set WDA_BUNDLE_ID (bundle id of the signed WebDriverAgentRunner)}"
: "${MOBILEMCP_AUTH:?set MOBILEMCP_AUTH (bearer token for the MCP endpoint)}"

# WDA (:8100) is unauthenticated phone control, and `ios forward` may listen on all interfaces.
# Only loopback (mobile-mcp, same container) may reach it; the homelab network gets :3000 only.
# Fail closed: no firewall rule, no start.
for ipt in iptables ip6tables; do
  "$ipt" -C INPUT -p tcp --dport 8100 ! -i lo -j DROP 2>/dev/null \
    || "$ipt" -I INPUT -p tcp --dport 8100 ! -i lo -j DROP \
    || { echo "FATAL: cannot install $ipt rule protecting :8100 (needs NET_ADMIN)"; exit 1; }
done

rm -f /var/run/usbmuxd   # stale socket after an unclean stop makes `usbmuxd -f` fail

usbmuxd -f & PIDS=($!)
for _ in $(seq 20); do [ -S /var/run/usbmuxd ] && break; sleep 1; done
[ -S /var/run/usbmuxd ] || { echo "FATAL: usbmuxd socket never appeared"; exit 1; }

ios tunnel start --userspace & PIDS+=($!)
sleep 3

# mobile-mcp talks to WDA on localhost:8100 (the forward below), so it must share this container.
# The token reaches only this process (env prefix), not usbmuxd/ios.
env -u WDA_BUNDLE_ID MOBILEMCP_AUTH="$MOBILEMCP_AUTH" mcp-server-mobile --listen 0.0.0.0:3000 & PIDS+=($!)

wda_loop() {
  while true; do
    if ! ios list 2>/dev/null | grep -q '[0-9a-fA-F-]\{20,\}'; then
      echo "waiting for iPhone (plugged in, unlocked, trusted)..."; sleep 10; continue
    fi
    if curl -fs -m 3 http://localhost:8100/status >/dev/null; then sleep 15; continue; fi
    echo "WDA not responding; (re)launching"
    pkill -f "ios runwda" 2>/dev/null; pkill -f "ios forward" 2>/dev/null
    ios runwda --bundleid="$WDA_BUNDLE_ID" --testrunnerbundleid="$WDA_BUNDLE_ID" \
               --xctestconfig=WebDriverAgentRunner.xctest &
    sleep 8
    ios forward 8100 8100 &
    sleep 5
  done
}
wda_loop & PIDS+=($!)

trap 'kill "${PIDS[@]}" 2>/dev/null; exit 143' TERM INT
wait -n "${PIDS[@]}"
rc=$?
echo "FATAL: a supervised process exited (rc=$rc); exiting so the container restarts"
kill "${PIDS[@]}" 2>/dev/null
exit $(( rc == 0 ? 1 : rc ))
