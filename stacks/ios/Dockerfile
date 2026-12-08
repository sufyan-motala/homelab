FROM node:22-bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      usbmuxd libimobiledevice-utils curl ca-certificates tini procps \
    && rm -rf /var/lib/apt/lists/*

# go-ios (tunnel, WDA signing/launch, port forward) and mobile-mcp (MCP tools, Streamable HTTP).
# Link the go-ios binary ourselves: npm may skip its postinstall script, which is what normally puts `ios` on PATH.
RUN npm install -g go-ios @mobilenext/mobile-mcp \
 && ln -sf "$(find "$(npm root -g)/go-ios/dist" -path '*linux-$(dpkg --print-architecture)*' -name ios -type f 2>/dev/null | head -1)" /usr/local/bin/ios || true
RUN command -v ios >/dev/null || ln -sf "$(find "$(npm root -g)/go-ios/dist" -name ios -type f | grep -E "linux-($(dpkg --print-architecture))" | head -1)" /usr/local/bin/ios
RUN ios version && command -v mcp-server-mobile

COPY entrypoint.sh setup-wda.sh /
RUN chmod +x /entrypoint.sh /setup-wda.sh
ENTRYPOINT ["/usr/bin/tini", "--", "/entrypoint.sh"]
