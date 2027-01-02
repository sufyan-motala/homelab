# AGENTS.md

Guidance for AI agents (Claude Code, Codex, etc.) working in this repo.

## What this repo is

Infrastructure-as-code for a personal homelab: the-ark (Unraid, all services) plus **oracle** (Debian, 192.168.1.2: the network's DNS + NUT) and **argus** (192.168.1.203: the screen on the rack, a thin client showing Grafana from the-ark), the latter two built with Ansible in `infra/`. Docker Compose stacks in `stacks/<name>/` are deployed to **the-ark** (Unraid, 192.168.1.201) by **Komodo**, which clones this repo from GitHub. The network is a **UniFi UDM Pro** (192.168.1.1). `README.md` describes the current setup in full. Read it first.

**Keep `README.md` and `AGENTS.md` true.** When you change a stack, service, port, path, network, share, secret or deployment process, or find the live setup differs from the docs, update them in the same change. Update "Last verified" in `README.md` when you re-check it against the server.

**This repo is PUBLIC.** Never commit secrets, tokens, passwords, API keys, WAN IPs, MAC addresses, client/device lists, or Wi-Fi names/passwords.

## Access

| Target | How |
| --- | --- |
| the-ark shell | `ssh the-ark` (root, key auth; alias in `~/.ssh/config`) |
| oracle shell | `ssh oracle` (user `oracle`, passwordless sudo, key auth; alias in `~/.ssh/config`). Debian 13, bare metal, 192.168.1.2; built by Ansible (`infra/`) |
| argus shell | `ssh argus` (user `argus`, passwordless sudo, key auth). Debian 13, 192.168.1.203, thin client for the rack screen; built by Ansible (`infra/`). `sudo kiosk-screenshot` = what the screen shows |
| Prometheus / Grafana | <http://192.168.1.201:9090> (every metric in the lab: hosts, containers, GPU, UniFi, Technitium, probes) / <http://192.168.1.201:3030>; `ops` stack |
| Unraid | <http://192.168.1.201>. GraphQL at `/graphql`, header `x-api-key: $UNRAID_API_KEY` (Viewer role) |
| Komodo | <http://192.168.1.201:9120>. `KOMODO_API_KEY` / `KOMODO_API_SECRET` belong to `ai_agent`, a Komodo **admin** |
| UDM Pro | UniFi Network Integration API, header `X-API-KEY: $UNIFI_API_KEY` |
| Home Assistant | <http://192.168.1.201:8123>. REST API, `Authorization: Bearer $HASS_TOKEN` |
| Plex | <http://192.168.1.201:32400>, `?X-Plex-Token=$PLEX_TOKEN` |
| Technitium DNS (on oracle) | <http://192.168.1.2:5380>, user `admin`, password `$TECHNITIUM_ADMIN_PASSWORD` |
| Sonarr / Radarr | `:8989/api/v3` / `:7878/api/v3`, header `X-Api-Key` (`SONARR_API_KEY` / `RADARR_API_KEY`) |
| Prowlarr | `:9696/api/v1`, header `X-Api-Key` (`PROWLARR_API_KEY`) |
| Bazarr | `:6767/api`, header `X-API-KEY` (`BAZARR_API_KEY`). DB (read-only): `sqlite3 -readonly /mnt/user/appdata/bazarr/db/bazarr.db` on the-ark |
| SABnzbd | `:8081/api?mode=...&output=json&apikey=$SABNZBD_API_KEY` |
| Tautulli | `:8181/api/v2?cmd=...&apikey=$TAUTULLI_API_KEY` |
| Seerr | `:5055/api/v1`, header `X-Api-Key` (`SEERR_API_KEY`) |
| labsky | <http://192.168.1.201:9123> (`/healthz`, `/api/snapshot`); `POST /api/events` with `Authorization: Bearer $LABSKY_EVENT_TOKEN`. App source is its own repo |

Keys are in the gitignored repo-root `.env`, generated from Komodo by `scripts/sync-env.sh` (see [Secrets in README.md](README.md#secrets)). Load without printing: `set -a; . ./.env; set +a`. Never echo, log or commit values, and keep them out of command labels and error messages (e.g. don't interpolate a key into a string that a failing script would print).

```sh
# UDM Pro: GET https://192.168.1.1/proxy/network/integration/v1/sites (self-signed TLS), header X-API-KEY
# from UNIFI_API_KEY; then /sites/<siteId>/devices | /clients | /networks | /wifi/broadcasts

# Komodo API v2: POST /read, /execute or /write with {"type": ..., "params": ...}
k() { curl -s -X POST "http://192.168.1.201:9120/$1" -H 'Content-Type: application/json' \
  -H "X-Api-Key: $KOMODO_API_KEY" -H "X-Api-Secret: $KOMODO_API_SECRET" -d "$2"; }
k read '{"type":"ListStacks","params":{}}'     # state, deployed_hash vs latest_hash
k read '{"type":"ListUpdates","params":{}}'    # deploy/procedure history
```

⚠️ `GetStack` returns `config.environment` with **real secret values**. Print only variable names. `execute` calls return an Update; poll `GetUpdate` until `status` is `Complete` and check `success`.

## Deploying

**A push to `main` is a production deploy.** Komodo polls every minute: a `compose.yaml` change redeploys that whole stack, a change to a file in its `config_files` restarts only that service, and anything else deploys nothing (table in `README.md`). Only push when the user asks.

Before pushing:

- Validate: `docker compose -f stacks/<stack>/compose.yaml config -q` (with dummy values for `${VAR}`s).
- A full redeploy runs `docker compose pull`, so **every `:latest` container in that stack updates and restarts** (Plex included). Tell the user. Any `network` redeploy drops the **Cloudflare Tunnel and WireGuard** for a few seconds (DNS is on oracle, not in this stack).
- New secret: add it to the Environment in Komodo of **each stack whose compose reads it**, first. Add it to the `ai` stack only if Hermes or its scripts actually read it (that stack is Hermes's key set, not a master copy; extra keys there are extra access). Then add a row to the README Secrets table. Remove a key from every stack that no longer reads it.
- New mounted config file: add it to the stack's `config_files` in Komodo (`UpdateStack`; the list is replaced whole, so read it and append), with `services` and `requires: Restart`, and to the README table.
- New file under `ops/homepage/`: Homepage generates missing files (e.g. `custom.css`) in the server checkout, and Komodo's `git pull --rebase` fails if an untracked file sits where a tracked one is added. Check `ssh the-ark 'git -C /etc/komodo/stacks/ops status --short'`. On a clash, add the path to that checkout's `.git/info/exclude` (with approval).

After pushing, confirm with `ListStacks` that the stack is `running` with `deployed_hash` = `latest_hash` (it lags for commits that don't touch the stack, which is normal).

If Homepage shows the stock "My First Group" sample, its directory bind mount went stale after a Komodo run-dir change. A redeploy or restart won't fix it; recreate just that service (`DestroyStack` then `DeployStack` with `services: [homepage]`). See the README Komodo section.

Never run `docker compose up` by hand on the-ark (it creates a second compose project), and don't edit files under `/etc/komodo/stacks/` (Komodo overwrites them).

## Conventions

- Stacks are grouped by how often they change and what a restart breaks: `network` (tunnel, WireGuard), `media`, `media-automation`, `home`, `ops`, `mediacms`, `ai` (Hermes only: a redeploy restarts it), `ai-services` (everything Hermes uses: memory, search; put new self-hosted helpers here), `apps` (the owner's own projects, published as images by their repos). Keep frequently changed services out of `network`. A new stack needs a Komodo Stack (same repo and git account, run directory `stacks/<name>`, env file `.env`), its `config_files`, and a `poll-<name>-stack` procedure (`DeployStackIfChanged`, every minute).
- Shared network `homelab`, created by `network`; other stacks join it with `name: homelab`, `external: true`. Set `container_name` explicitly: Homepage widgets and inter-service URLs (e.g. `http://sonarr:8989`) depend on it.
- Config: `/mnt/user/appdata/<service>:/config`. Media and downloads: `/mnt/user/data` (single mount, for hardlinks).
- `PUID=99`, `PGID=100`, `TZ=America/Toronto` (the `x-common-env` anchor in `media`). GPU: `deploy.resources.reservations.devices` with `driver: nvidia`.
- Use `:latest` (or the rolling equivalent). Don't pin or suggest pinning; the owner wants updates on redeploy. Exceptions: major-version tags that need manual migration (`postgres:15-alpine`, `wg-easy:15`), `ollama` (pinned on request: private-data LLM), `docker-socket-proxy` (security boundary). `changedetection-browser` is built locally from a commit-pinned upstream source so its Chrome is current (CVE-2026-155242); see its compose comment. Existing version pins in compose (`recyclarr:9`, Langfuse `:4` and its Postgres, ClickHouse and Redis, `pgvector:pg15`, `python:3.13-alpine`) stay as they are.
- Adding a service: also add it to `stacks/ops/homepage/services.yaml` and the README tables.
- Technitium settings: edit and re-run `infra/technitium/configure.sh`, never the web UI. It targets oracle (`192.168.1.2`) by default; pass another host as the first argument.
- Public exposure only via the Cloudflare Tunnel (routes in the Cloudflare dashboard, pointing at host ports; `transactions-demo` has none and is routed by container name), never UDM port forwards.

## Safety rules on the-ark

Read-only inspection (`docker ps`, `docker logs`, `cat`, `df`, `nvidia-smi`, Komodo `read`) is fine. Changing state (deploying, restarting containers, Komodo `execute`/`write`, editing files, Unraid/UDM settings) is allowed when you are confident it is safe and reversible: act, verify, then tell the user what you did and how to undo it. **Ask first only** for irreversible or off-limits work: deleting data/media, array/disk operations, secrets, money.

⚠️ Technitium on **oracle** is the **only DNS server for the whole network**. Rebooting oracle or restarting its `dns` service takes DNS down for every device; the-ark's own stacks no longer affect DNS. Do DNS-affecting work at a quiet hour, verify recovery, and tell the user afterwards.

Never touch:

- `/boot` (Unraid flash, OS config). Reading is fine.
- `/mnt/disk*`, `/mnt/cache` directly, the array, parity, or the mover. Use `/mnt/user/...`.
- Array start/stop, disk formatting, `mdcmd`, `docker system prune`, or volume removal. Image cleanup is automated (Komodo `docker-cleanup` procedure).
- Komodo's own stack (`/mnt/user/appdata/komodo`) or its `mongo` container.

## Projects
Hermes's `coder` profile maintains three app repos that this lab runs or will run: `labsky` (hosted in `ops`), `transactions` (hosted in `apps`) and `tablewatch` (not hosted). Their code is not here; this repo holds only the compose service and its config. See "Projects hosted from this lab" in `README.md`.

## Repo pushes by routines
Routines commit to `jarvis/*` branches. `/opt/data/scripts/gated-push.sh` (no_agent cron, every 10 min) validates (rebase onto main, YAML parse, secret scan, protected paths, size) and fast-forwards `main`, then reports with a revert line. No PRs.

