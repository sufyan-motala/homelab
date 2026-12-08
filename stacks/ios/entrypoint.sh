#!/usr/bin/env bash
# Keeps the iPhone bridge up: usbmuxd -> iOS 17+ tunnel -> WebDriverAgent -> port 8100 -> mobile-mcp on :3000/mcp.
# Resilient to the phone being unplugged or rebooted: the loop waits for it and relaunches WDA.
set -u
: "${WDA_BUNDLE_ID:?set WDA_BUNDLE_ID (bundle id of the signed WebDriverAgentRunner)}"
: "${MOBILEMCP_AUTH:?set MOBILEMCP_AUTH (bearer token for the MCP endpoint)}"

usbmuxd -f &
sleep 2
ios tunnel start --userspace &
sleep 3

# mobile-mcp talks to WDA on localhost:8100 (the forward below), so it must share this container.
MOBILEMCP_AUTH="$MOBILEMCP_AUTH" mcp-server-mobile --listen 0.0.0.0:3000 &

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
