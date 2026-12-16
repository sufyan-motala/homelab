# Pinned: node 22.24.0 (bookworm-slim) by manifest-list digest, checked on Docker Hub 2026-12-16.
FROM node:22.24.0-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070

RUN apt-get update && apt-get install -y --no-install-recommends \
      usbmuxd libimobiledevice-utils curl ca-certificates tini procps iptables \
    && rm -rf /var/lib/apt/lists/*

# go-ios (tunnel, WDA signing/launch, port forward) and mobile-mcp (MCP tools, Streamable HTTP).
# Link the go-ios binary ourselves: npm may skip its postinstall script, which is what normally puts `ios` on PATH.
# Pinned to npm latest on 2026-12-16. mobile-mcp must stay >= 0.0.51 (bearer auth / GHSA-7fcv-4hr6-54fw fix).
RUN npm install -g go-ios@1.3.2 @mobilenext/mobile-mcp@1.0.22 \
 && arch="$(dpkg --print-architecture)" \
 && ln -sf "$(find "$(npm root -g)/go-ios/dist" -type f -name ios -path "*linux-${arch}*" | head -1)" /usr/local/bin/ios \
 && ios version && command -v mcp-server-mobile

COPY entrypoint.sh setup-wda.sh /
RUN chmod +x /entrypoint.sh /setup-wda.sh
ENTRYPOINT ["/usr/bin/tini", "--", "/entrypoint.sh"]
