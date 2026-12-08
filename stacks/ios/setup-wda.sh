#!/usr/bin/env bash
# One-time (then yearly) WebDriverAgent signing + install, run inside the container; no Mac needed.
#   docker exec -it ios-agent /setup-wda.sh
# Needs, in /config (mounted from /mnt/user/appdata/ios-agent/config): an App Store Connect API key
# (AuthKey_<KEYID>.p8) created under Users and Access > Integrations, plus IOS_ASC_KEY_ID / IOS_ASC_ISSUER_ID.
set -euo pipefail
: "${WDA_BUNDLE_ID:?}" "${IOS_ASC_KEY_ID:?}" "${IOS_ASC_ISSUER_ID:?}"
P8="/config/AuthKey_${IOS_ASC_KEY_ID}.p8"
[ -f "$P8" ] || { echo "missing $P8"; exit 1; }
PW="$(head -c 18 /dev/urandom | base64)"
ios sign provision appstoreconnect --bundleid="$WDA_BUNDLE_ID" \
  --asc-key-id="$IOS_ASC_KEY_ID" --asc-issuer-id="$IOS_ASC_ISSUER_ID" --asc-private-key="$P8" \
  --p12-output=/config/wda.p12 --profile-output=/config/wda.mobileprovision --p12password="$PW"
ios ui install wda --p12file=/config/wda.p12 --p12password="$PW" --profile=/config/wda.mobileprovision \
  --bundleid="$WDA_BUNDLE_ID"
echo "WDA installed. Trust the developer profile on the phone: Settings > General > VPN & Device Management."
