# AGENTS.md

Guidance for AI agents (Claude Code, Codex, etc.) working in this repo.

## What this repo is

Infrastructure-as-code for a single-server homelab. Docker Compose stacks in `stacks/<name>/` are deployed to **the-ark** (Unraid, 192.168.1.201) by **Komodo**, which clones this repo from GitHub. The network is a **UniFi UDM Pro** (192.168.1.1). `README.md` is the full description of the current setup. Read it first.

## Keep the docs current (required)

**`README.md` and `AGENTS.md` must always reflect reality.** Whenever you change a stack, service, port, path, network, share, or deployment process, or discover that the live setup differs from the docs, update `README.md` (and this file if agent guidance changes) in the same change. Update the "Last verified" date in `README.md` when you re-check it against the server.

## This repo is PUBLIC

Never commit secrets, tokens, passwords, API keys, WAN IP addresses, MAC addresses, client/device lists, or Wi-Fi names/passwords. Secrets go in Komodo (server side) or the gitignored local `.env`. When adding a secret variable to a compose file, add a placeholder to that stack's `.env.example`.

## Access

| Target | How |
| --- | --- |
| the-ark shell | `ssh the-ark` (root, key auth; alias in `~/.ssh/config`) |
| Unraid web UI | <http://192.168.1.201>. GraphQL API at `/graphql`, key in local `.env` as `UNRAID_API_KEY` (Viewer role, header `x-api-key`) |
| Komodo | <http://192.168.1.201:9120>. API key/secret in local `.env` as `KOMODO_API_KEY` / `KOMODO_API_SECRET` (service user) |
| UDM Pro | UniFi Network Integration API, key in local `.env` as `UNIFI_API_KEY` |
| Home Assistant | <http://192.168.1.201:8123>. REST API, `Authorization: Bearer $HASS_TOKEN` |
| Plex | <http://192.168.1.201:32400>, `?X-Plex-Token=$PLEX_TOKEN` |
| Technitium DNS | <http://192.168.1.201:5380>, user `admin`, password `TECHNITIUM_ADMIN_PASSWORD` in local `.env` |

All keys live in the gitignored `.env` at the repo root. `.env.example` lists them and where each is created. Keep it in sync when adding a key. Load them without printing: `set -a; . ./.env; set +a`. Never echo, log, or commit their values.

UDM Pro API:

```sh
curl -sk -H "X-API-KEY: $UNIFI_API_KEY" https://192.168.1.1/proxy/network/integration/v1/sites
# then /sites/<siteId>/devices | /clients | /networks | /wifi/broadcasts
```

Komodo API (v2). `POST /read`, `/execute`, or `/write` with a `{"type": ..., "params": ...}` body:

```sh
k() { curl -s -X POST "http://192.168.1.201:9120/$1" -H 'Content-Type: application/json' \
  -H "X-Api-Key: $KOMODO_API_KEY" -H "X-Api-Secret: $KOMODO_API_SECRET" -d "$2"; }
k read '{"type":"ListStacks","params":{}}'     # state, deployed_hash vs latest_hash
k read '{"type":"GetStack","params":{"stack":"the-ark"}}'
k read '{"type":"ListUpdates","params":{}}'    # deploy/procedure history
```

⚠️ `GetStack` returns `config.environment` containing **real secret values**. Strip it (or print only the variable names) before showing output. Read calls are fine. `execute`/`write` calls (deploy, restart, edit config) need the user's approval.

## How deployment works

1. Edit `stacks/<stack>/compose.yaml` (or its config files) locally.
2. Commit and push to `main`.
3. **That's it. Pushing deploys.** Komodo polls every minute (`DeployStackIfChanged`). A `compose.yaml` change triggers a full redeploy of that stack. A change to a file in the stack's Komodo `config_files` restarts only that service. Other files deploy nothing. See the table in `README.md`.

**A push to `main` is a production deploy.** Only push when the user has asked you to. Validate first (`docker compose -f stacks/<stack>/compose.yaml config -q` with dummy env vars if needed). After pushing, confirm with `ListStacks` that the stack is `running` and its `deployed_hash` matches, or check `docker ps` on the-ark.

Side effects to keep in mind:

- A full redeploy (any `compose.yaml` change) runs `docker compose pull`, so it can update and restart **every** `:latest` container in that stack (Plex included). Mention this to the user before pushing.
- When you add a new config file that a container mounts (e.g. a new file in `homepage/`), add it to that stack's `config_files` in Komodo (`UpdateStack`; the list is replaced as a whole, so read it first and append), with `services` and `requires: Restart`. Then update the table in `README.md`. Otherwise changes to that file never deploy.
- Komodo updates its server checkout with `git pull --rebase`, which **fails if an untracked file sits where a newly tracked file is added**. Homepage generates missing config files (e.g. `custom.css`, `proxmox.yaml`) inside the mounted `homepage/` dir in that checkout. Before committing a new file there, check `ssh the-ark 'git -C /etc/komodo/stacks/the-ark status --short'`. If it shows a clash, add the path to that checkout's `.git/info/exclude` (git silently overwrites ignored files) with the user's approval.

New secret variables must be added to the stack's Environment in Komodo **before** pushing the compose change that uses them. Ask the user to do this, or get their approval to do it via the API. Keep `.env.example` in sync.

Do **not** run `docker compose up` by hand on the-ark. Doing so creates a second compose project and conflicts with Komodo-managed containers. Do not edit files under `/etc/komodo/stacks/` on the server, because Komodo overwrites them on the next pull. Use `ListStacks` / `GetStack` to see what is deployed. `deployed_hash` can lag `latest_hash` when a commit didn't touch that stack's files, and that is normal.

## Conventions

- Container config: `/mnt/user/appdata/<service>:/config`. Media and downloads: `/mnt/user/data` (single mount, for hardlinks).
- `PUID=99`, `PGID=100`, `TZ=America/Toronto`. Reuse the `x-common-env` anchor in `the-ark` stack.
- Shared network: `the-ark_homelab_net`, created by the `the-ark` stack. Other stacks join it as `external: true`.
- GPU services use `deploy.resources.reservations.devices` with `driver: nvidia`.
- Set `container_name` explicitly. Homepage widgets and inter-service URLs (e.g. `http://sonarr:8989`) depend on it.
- When adding a service, also add it to `stacks/the-ark/homepage/services.yaml` and the `README.md` tables.
- Technitium DNS settings live only in its data file. Change them by editing and re-running `stacks/the-ark/technitium/configure.sh`, not in the web UI, so the repo stays the source of truth. Use the same script for any future DNS server so all of them match.
- Public exposure is via the Cloudflare Tunnel (routes configured in the Cloudflare dashboard), not via UDM port forwards.

## Safety rules on the-ark

Read-only inspection (`docker ps`, `docker logs`, `cat`, `df`, `nvidia-smi`, Komodo `read` calls) is fine. **Ask the user before** anything that changes state: restarting or removing containers, deploying, editing files, or changing Unraid or UDM settings.

⚠️ Technitium on the-ark is the **only DNS server for the whole network**. Anything that restarts Docker, the `technitium` container, or the-ark takes DNS down for every device. Warn the user before any such action.

Never touch:

- `/boot` (Unraid flash, OS config). Reading is fine.
- `/mnt/disk*`, `/mnt/cache` directly, the array, parity, or the mover. Use `/mnt/user/...` paths.
- Array start/stop, disk formatting, `mdcmd`, or `docker system prune` / volume removal.
- Komodo's own stack (`/mnt/user/appdata/komodo`) or the `mongo` container.
