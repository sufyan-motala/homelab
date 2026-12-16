# homelab

Infrastructure-as-code for my homelab. This repo holds the Docker Compose stacks running on **the-ark**, deployed by [Komodo](https://komo.do).

> Last verified against the live server: 2026-12-13

## Overview

```text
Internet
   │
   ├── Cloudflare Tunnel (cloudflared container) ──► requests.sufyan.ca, videos.sufyan.ca
   ├── WireGuard (wg-easy, UDP 51820, UDM port forward) ──► sufyan.ddns.net
   │
UDM Pro (192.168.1.1) ── gateway, UniFi Network 11.1
   │   Network: "Default" 192.168.1.0/24, VLAN 1 (no other VLANs), IPv6 disabled
   │   DHCP: .11–.200 (infra devices use static IPs outside it: .2 oracle, .3/.4 APs, .5 switch, .201 the-ark, .203 argus), DNS handed out = 192.168.1.2 (oracle's Technitium) only
   │   Wi-Fi: main SSID + IoT SSID, both on Default
   │
   ├── USW-24-G2  (192.168.1.5) ── 24-port switch, static IP (uplink on port 24)
   ├── UAP-nanoHD (192.168.1.3)
   ├── UAP-AC-LR  (192.168.1.4)
   ├── oracle     (192.168.1.2) ── Debian 13, bare metal: the network's DNS (Technitium, native) + NUT
   ├── argus      (192.168.1.203) ── Debian 13, mini PC + monitor on the rack: shows Grafana (thin client)
   └── the-ark    (192.168.1.201) ── Unraid, all services
```

## DNS

| Component | Setting |
| --- | --- |
| Clients | Get **`192.168.1.2` (Technitium on oracle) as their only DNS server** via UDM DHCP |
| Technitium (oracle) | Forwards over UDP to Cloudflare + Google (all four addresses raced on every miss), big cache (min TTL 300s) with prefetch and instant serve-stale, no blocking, no local DNSSEC. All settings in `infra/technitium/configure.sh` |
| UDM Pro | Upstream (WAN) DNS `1.1.1.1` / `8.8.8.8`. Only used by the UDM itself |
| the-ark host | Uses `192.168.1.2` (oracle) only (static, in Unraid network settings). No fallback, same as the rest of the LAN |
| IPv6 | Disabled on the Default network, so clients can't bypass Technitium via the UDM's IPv6 DNS |

⚠️ **There is deliberately no fallback DNS server.** If **oracle** is down (reboot, power loss, Technitium restart), **the whole network loses DNS** until it's back. Emergency fix: in UniFi, set **Settings → Networks → Default → DHCP → DNS Server** to a public resolver (e.g. `1.1.1.1`) or Auto. The-ark also uses oracle only, so it loses DNS too (to restore it, set Unraid → Settings → Network Settings → DNS server to `192.168.1.1` or `1.1.1.1`). Oracle is built with Ansible; bring-up steps in [infra/README.md](infra/README.md#bring-up-oracle). Local names (`<host>.home.arpa`) are the `records` list in `configure.sh`. Technitium used to run on the-ark; it was removed on 2026-12-11 after the LAN moved to oracle.

## the-ark

| Item | Value |
| --- | --- |
| OS | Unraid 7.4.1 (hostname `the-ark`, SMB `\\the-ark`, mDNS `the-ark.local`) |
| CPU | Intel Xeon E5-2697 v4 (18c/36t) |
| RAM | 16 GB |
| GPU | NVIDIA RTX 3060 Ti (driver 620.x via `nvidia-driver` plugin). Shared by Plex, Scrypted, and subgen |
| Access | Web UI `http://192.168.1.201`, SSH `ssh the-ark` (root, key auth) |

### Storage

| Device | Role | Size | FS |
| --- | --- | --- | --- |
| sdc | Parity | 4 TB | — |
| sdb | disk1 (array data) | 4 TB | xfs |
| nvme0n1 | `cache` pool | 1 TB | xfs |
| sda | Unraid boot flash | 32 GB | vfat |

Shares:

| Share | Cache setting | Purpose |
| --- | --- | --- |
| `appdata` | cache only | Container config (`/mnt/user/appdata/<service>`) |
| `system` | cache only | Docker image, libvirt |
| `data` | cache → array (mover) | Media + downloads (TRaSH-style layout) |
| `jobs` | default | Hermes `career` profile output: tailored resumes + cover letters per job (`/mnt/jobs` in the hermes container; created once and chowned 99:100 on the host; the former `jobs-init` one-shot was removed because Komodo flags exited containers as unhealthy). SMB: private, Sufyan R/W |

`/mnt/user/data` layout:

```text
data/
├── usenet/          # SABnzbd downloads
└── media/
    ├── movies/      # Radarr
    ├── tv/          # Sonarr
    └── mediacms/    # MediaCMS uploads
```

Unraid plugins: Community Applications, Compose Manager, Fix Common Problems, Nvidia Driver. No VMs.

## Deployment (Komodo)

Komodo (v2.3.4, <http://192.168.1.201:9120>) runs on the-ark and is the only way stacks get deployed.

- Komodo itself (core + periphery + mongo) is **not** in this repo. Its compose file is at `/mnt/user/appdata/komodo/mongo.compose.yaml` with secrets in `compose.env` alongside it. Periphery's run directory `/etc/komodo` (stack checkouts, backups) is a **symlink to `/mnt/user/appdata/komodo/run`**, created by a line near the top of `/boot/config/go` (Unraid's `/etc` is RAM). This makes single-file bind mounts survive reboots: Docker autostart no longer finds an empty `/etc/komodo` and creates directories where files should be. The symlink dangles until the array starts, which is before Docker does. **The go line must never create anything under `/mnt/user`** (no `mkdir -p`): `/mnt/user` is the mount point for the user shares, and if it isn't empty when the array starts, Unraid doesn't mount the shares. Docker then makes a new empty `docker.img` in RAM, so no containers show up (this happened on 2026-12-13). **Gotcha:** if the run directory is ever moved, re-cloned or its symlink changed, containers that bind-mount a *directory* from a checkout (homepage's `./homepage`) keep the old mount and see an empty folder, so Homepage regenerates its stock sample config. A plain redeploy or restart doesn't fix it; recreate the container (Komodo `DestroyStack` then `DeployStack` with `services: [homepage]`).
- One Komodo server (`Local`) and eight Stacks: `network`, `media`, `home`, `ops`, `mediacms`, `ai`, `ai-services`, `apps` (see [Stacks](#stacks)). Each tracks `sufyan-motala/homelab@main` over HTTPS (GitHub account token stored in Komodo), with run directory `stacks/<stack>` and env file `.env`. Secrets: see [Secrets](#secrets).
- Users: `admin` (owner) and `ai_agent`, an **admin** service user whose API key is used by AI agents, Homepage's Komodo widget and `sync-env.sh`.

### Pushing to `main` deploys automatically

A `poll-<stack>-stack` procedure per stack runs `DeployStackIfChanged` **every minute** (stack webhooks are also on), so a push to `main` is a production deploy:

| Change | Result |
| --- | --- |
| `compose.yaml` | Full redeploy: `git pull`, `docker compose pull`, `up -d`. Because of the `pull`, **every `:latest` image in the stack is updated** and those containers are recreated |
| A file in the stack's Komodo `config_files` list (below) | Only the listed service is restarted. No image pull |
| Any other file (docs, new unlisted files) | Nothing deploys |

Komodo `config_files` (set in each Stack's config in Komodo, not in this repo):

| Stack | File | Restarts |
| --- | --- | --- |
| ops | `homepage/bookmarks.yaml`, `docker.yaml`, `services.yaml`, `settings.yaml`, `widgets.yaml` | homepage |
| ops | `monitoring/prometheus.yml`, `monitoring/blackbox.yml`, `monitoring/snmp.yml` | prometheus, blackbox, snmp-exporter |
| ops | `labsky/queries.json` | labsky |
| ops | `monitoring/grafana/provisioning/datasources/datasource.yml`, `monitoring/grafana/provisioning/dashboards/provider.yml` | grafana |
| media | `recyclarr.yml` | recyclarr |
| mediacms | `local_settings.py` | mediacms |
| ai-services | `searxng/settings.yml` | searxng |
| ai-services | `usage/app.py` | usage |
| ai-services | `hermes-backup/backup.sh` | hermes-backup |

A file mounted into a container must be added to this list, or changes to it won't deploy. Manual deploy: **Deploy** in the Komodo UI, or the `DeployStack` API call. Komodo updates its checkout (`/etc/komodo/stacks/<stack>`) with `git checkout -f main && git pull --rebase`.

### Other scheduled procedures

| Procedure | Schedule | Notes |
| --- | --- | --- |
| Backup Core Database | daily 01:00 | Writes to `/etc/komodo/backups` (persistent, via the symlink above, i.e. `/mnt/user/appdata/komodo/run/backups`) |
| Global Auto Update | daily 03:00 | Currently does nothing for these stacks: image polling / auto-update is off. Images update only on redeploy |
| Rotate Server Keys | — | Komodo default |
| docker-cleanup | Sun 04:30 (Toronto) | Prunes unused images, then build cache, in separate stages (executions in one stage run in parallel and fail with "Resource is busy"). Never volumes, containers, networks or system |

Komodo's own database lives in Docker named volumes (`komodo_mongo-data`) inside the Docker image on the cache pool, so it persists across reboots.

## Secrets

Real values live only in each Komodo Stack's **Environment**. Komodo writes them to that stack's `.env` at deploy time, and compose substitutes `${VAR}`. Nothing secret is committed. To add one: add it to the Environment of **each stack that reads it** in Komodo **before** pushing the compose change that uses it, then add a row here.

**A key belongs only in a stack whose compose (or mounted config) references it**, plus the `ai` stack when Hermes or its scripts read it. The `ai` stack is *not* a copy of everything: Hermes loads its whole Environment (`env_file: .env`), so every extra key there is access it doesn't need. Before adding a key to `ai`, name the script, plugin or documented API call that reads it.

`scripts/sync-env.sh` merges every stack's Environment into the gitignored repo-root `.env`, used for managing the lab from a workstation. Only `KOMODO_API_KEY` / `KOMODO_API_SECRET` are entered there by hand (template: `.env.example`). A key in several stacks must have the same value in each, or the sync refuses. `.env` values are shell-quoted, so `. ./.env` is safe with any characters.

| Key | Stack(s) | Where the value comes from |
| --- | --- | --- |
| `TECHNITIUM_ADMIN_PASSWORD` | ai | Admin password of oracle's Technitium (`infra/technitium/configure.sh` and Ansible log in with it; no stack deploys it) |
| `CLOUDFLARE_TUNNEL_TOKEN` | network | Cloudflare Zero Trust → Networks → Tunnels → the tunnel → token (passed to cloudflared as `TUNNEL_TOKEN`, not on the command line) |
| `SONARR_API_KEY`, `RADARR_API_KEY` | media, ops, ai | Sonarr / Radarr → Settings → General → API Key (also read by labsky) (recyclarr reads them via `!env_var` in `recyclarr.yml`) |
| `RECYCLARR_API_KEY` | media | Recyclarr's own key for its built-in API (port 7982 inside the container). Not a Sonarr/Radarr key |
| `PROWLARR_API_KEY`, `BAZARR_API_KEY` | ops, ai | Settings → General → API Key (also read by labsky) |
| `SABNZBD_API_KEY` | ops, ai | SABnzbd → Config → General → API Key (also read by labsky) |
| `TAUTULLI_API_KEY` | ops, ai | Tautulli → Settings → Web Interface → API Key (also read by labsky) |
| `SEERR_API_KEY` | ops, ai | Seerr → Settings → General → API Key (also read by labsky) |
| `PLEX_TOKEN` | ops, ai | `PlexOnlineToken` in `/mnt/user/appdata/binhex-plex/Plex Media Server/Preferences.xml` |
| `HASS_TOKEN` | ops, ai | Home Assistant → Profile → Security → Long-lived access tokens |
| `TECHNITIUM_TOKEN` | ops | Token on **oracle**'s Technitium (http://192.168.1.2:5380 → Administration → Sessions → Create Token, named `homepage`) |
| `UNRAID_API_KEY` | ops, ai | Unraid → Settings → Management Access → API Keys (Viewer role) (also read by labsky) |
| `UNIFI_API_KEY` | ops, ai | UniFi Network → Settings → Control Plane → Integrations |
| `KOMODO_API_KEY`, `KOMODO_API_SECRET` | ops, ai | Komodo → Settings → Users → `ai_agent` → New API Key |
| `KRUSADER_VNC_PASSWORD` | ops | Chosen freely (Krusader web VNC) |
| `LABSKY_EVENT_TOKEN` | ops; Hermes's own `/opt/data/.env` | Random (`openssl rand -hex 24`); lets Hermes's `labsky-feed` plugin post activity lines to labsky. Must match in both places |
| `TRANSACTIONS_SECRET_KEY` | apps | Random (`openssl rand -hex 32`). Signs sessions and encrypts stored bank credentials: changing it logs everyone out and makes saved connections unreadable, so keep a copy and never rotate casually |
| `MEDIACMS_DB_PASSWORD`, `MEDIACMS_ADMIN_PASSWORD` | mediacms | Chosen freely (Postgres password, MediaCMS `admin` login) |
| `OPENROUTER_API_KEY` | ai, ai-services | OpenRouter → Keys (set a credit limit on it) |
| `TELEGRAM_BOT_TOKEN` | ai | Telegram → @BotFather → `/newbot` |
| `TELEGRAM_ALLOWED_USERS` | ai | Your Telegram user ID(s), comma-separated (e.g. from @userinfobot). Not secret, but kept out of this public repo |
| `HERMES_WEB_PASSWORD`, `HERMES_WEB_SECRET` | ai | Chosen freely (Hermes webapp `admin` login); secret = `openssl rand -base64 32` |
| `HONCHO_DB_PASSWORD` | ai-services | Chosen freely (`openssl rand -hex 24`). Honcho's Postgres password, applied on first start only |
| `SEARXNG_SECRET` | ai-services | Chosen freely (`openssl rand -hex 32`). SearXNG's server secret key |
| `CRAWL4AI_API_TOKEN` | ai-services; Hermes's own `/opt/data/.env` | Random (`openssl rand -hex 32`). Crawl4AI refuses to serve (binds loopback) without it; callers send it as a Bearer token |
| `MINIFLUX_ADMIN_USERNAME`, `MINIFLUX_ADMIN_PASSWORD`, `MINIFLUX_DB_PASSWORD` | ai-services | Chosen freely. Miniflux admin login (created on first start only) and its Postgres password |
| `LANGFUSE_NEXTAUTH_SECRET`, `LANGFUSE_SALT`, `LANGFUSE_ENCRYPTION_KEY` | ai-services | Random (`openssl rand -hex 32`). Langfuse session secret, hash salt and at-rest encryption key; the encryption key must never change |
| `LANGFUSE_DB_PASSWORD`, `LANGFUSE_CLICKHOUSE_PASSWORD`, `LANGFUSE_REDIS_AUTH`, `LANGFUSE_MINIO_PASSWORD` | ai-services | Random (`openssl rand -hex 24`). Passwords for Langfuse's Postgres, ClickHouse, Redis and MinIO |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | ai-services; Hermes's own `/opt/data/.env` (as `HERMES_LANGFUSE_PUBLIC_KEY` / `_SECRET_KEY`) | `pk-lf-<uuid>` / `sk-lf-<uuid>`, seeded as the Hermes project's API keys on first start (`LANGFUSE_INIT_*`) |
| `LANGFUSE_ADMIN_EMAIL`, `LANGFUSE_ADMIN_PASSWORD` | ai-services | Langfuse UI login, created on first start only |
| `HOMELAB_GITHUB_TOKEN` | ai | GitHub → Settings → Developer settings → Fine-grained tokens. Repos: `homelab`, `jarvis-vault` (plus the project repos Hermes ships); permission Contents read/write. Lets Hermes push. Not named `GITHUB_TOKEN`: Hermes hides that name from its tools |
| `GARMIN_PERSONAL_API_KEY` | ai | Garmin personal API key, used by Hermes's tools |
| `IOS_WDA_BUNDLE_ID`, `IOS_ASC_KEY_ID`, `IOS_ASC_ISSUER_ID` | ios | Bundle ID chosen freely (e.g. `com.<name>.WebDriverAgentRunner`); key and issuer ID from App Store Connect → Users and Access → Integrations. Not secret, but kept out of this public repo |
| `IOS_MCP_TOKEN` | ios, ai | Chosen freely (`openssl rand -hex 24`). Bearer token for the ios-agent MCP endpoint |

## Stacks

Grouped by how often they change and what a restart breaks, so routine edits never redeploy DNS or Home Assistant. Bridge-network services share the `homelab` network, created by `network` (so **deploy `network` first** on a fresh install), and reach each other by `container_name` (e.g. `http://subgen:9000`).

### `network` — DNS, the tunnel and WireGuard

⚠️ A redeploy takes **DNS down for the whole network** for a few seconds. Change it rarely.

| Service | Port | Purpose |
| --- | --- | --- |
| cloudflared | — | Cloudflare Tunnel for public hostnames |
| wg-easy | 51820/udp, 51821 UI | WireGuard VPN, full tunnel; clients use oracle (`192.168.1.2`) for DNS. State in `/mnt/user/appdata/wg-easy`. See [WireGuard](#wireguard) |

### `media` — Plex, the *arrs, downloads

| Service | Port | Purpose |
| --- | --- | --- |
| binhex-plex | 32400 (host network) | Media server, NVIDIA transcoding |
| seerr | 5055 | Media requests. Public at `requests.sufyan.ca` |
| tautulli | 8181 | Plex stats |
| sonarr | 8989 | TV |
| radarr | 7878 | Movies |
| bazarr | 6767 | Subtitles |
| subgen | — (webhook 9000, internal) | Whisper AI subtitles on GPU |
| prowlarr | 9696 | Indexer manager |
| recyclarr | — | Syncs TRaSH quality profiles to Sonarr/Radarr (`recyclarr.yml`) |
| sabnzbd | 8081 → 8080 | Usenet downloader. Mounts `/mnt/user/data`, never `/mnt/cache/data` (the mover deletes that folder) |

### `home` — home automation and cameras

| Service | Port | Purpose |
| --- | --- | --- |
| homeassistant | 8123 (host network) | Home Assistant (container install, LAN only). Config in `/mnt/user/appdata/homeassistant` and managed in the HA UI, not in this repo |
| scrypted | 10443 (host network) | Camera / HomeKit bridge, GPU |

### `ops` — dashboard and admin tools

| Service | Port | Purpose |
| --- | --- | --- |
| homepage | 3000 | Dashboard. Config in `stacks/ops/homepage/`. Includes Plex, Tautulli, Home Assistant, Technitium, Unraid, UniFi and Komodo widgets. No bookmarks or search |
| homepage-docker-proxy | internal | `tecnativa/docker-socket-proxy`: read-only Docker API for Homepage (containers only; no POST). Homepage no longer mounts the Docker socket |
| scrutiny | 8082 → 8080 | Disk SMART monitoring |
| binhex-krusader | 6080 | Web file manager (`/mnt/user` → `/media`) |
| prometheus | 9090 | Metrics database for the whole lab (1 year, max 50 GB, `/mnt/user/appdata/prometheus`). Targets and probes in `ops/monitoring/prometheus.yml` |
| grafana | 3030 → 3000 | Dashboards (anonymous read-only viewers; `admin` password in `/mnt/user/appdata/grafana/admin_password`). The Homelab dashboard is shown on argus's screen; source `infra/grafana/homelab_dashboard.py` |
| unpoller | internal | UniFi metrics (UDM Pro, switch, APs, clients, WAN) via `UNIFI_API_KEY` |
| plex-exporter | internal | Current Plex streams (total/direct/transcode) from Tautulli's `get_activity`, scraped by Prometheus job `plex`; script `monitoring/plex_exporter.py` (not a config_file: restart the container after editing it); feeds Grafana's "Plex streams" tile |
| snmp-exporter | internal | UDM Pro interface counters over SNMP (SNMPv2c enabled on the UDM, community `homelab`, LAN only): live WAN throughput, plus cpu/ram/load/temperature of the UDM, switch and APs (job `snmp-devices`, `name` label = UniFi device name), for Grafana and labsky; the UniFi controller (unpoller) refreshes WAN rate only every ~20 s |
| blackbox | internal | Ping, DNS (a real query through oracle) and HTTP up/down probes |
| node-exporter | 9100 (host network) | the-ark host metrics |
| cadvisor | internal | Per-container CPU/RAM/network |
| nvidia-gpu-exporter | internal | RTX 3060 Ti metrics (NVML, `utility` capability only) |
| labsky | 9123 → 8080 | [labsky](https://github.com/sufyan-motala/labsky): the lab as a live 3D galaxy (for argus's screen). Reads Prometheus, Scrutiny, Tautulli, SABnzbd and Docker (via the proxy); Hermes posts its activity to `POST /api/events` (plugin `labsky-feed`, token `LABSKY_EVENT_TOKEN`). Also renders the Hermes vault (note names only) as a link graph: `VAULT_DIR=/vault`, `VAULT_FOLDERS=Hermes,Homelab,Knowledge`, those three folders mounted read-only from `/mnt/user/appdata/hermes/vault` (never `Private/`). Read-only, LAN only |
| labsky-docker-proxy | internal | `tecnativa/docker-socket-proxy`: read-only Docker API for labsky (containers, info, events; no POST) |

### `mediacms` — video hosting

| Service | Port | Purpose |
| --- | --- | --- |
| mediacms | 8090 → 80 | MediaCMS. Public at `videos.sufyan.ca` |
| mediacms-db | — | Postgres 15 (`/mnt/user/appdata/mediacms/postgres`) |
| mediacms-redis | — | Redis |

Django overrides in `stacks/mediacms/local_settings.py`.

### `ai` — Hermes Agent

Kept to Hermes alone on purpose: redeploying `ai` restarts Hermes (and the Telegram gateway). Everything Hermes talks to is in `ai-services`, so adding or updating those never restarts it.

| Service | Port | Purpose |
| --- | --- | --- |
| hermes | 9121 → 9120 (webapp) | [Hermes Agent](https://hermesagent.com) (Nous Research). LLM via the Claude subscription (OpenRouter is fallback only); chat in the webapp (LAN, basic auth `admin`) or Telegram (allowlisted users only) |

- State and config in `/mnt/user/appdata/hermes` (`config.yaml`, `.env`, `SOUL.md`, memories, skills, sessions). Hermes owns these files and migrates them on upgrade, so they are not in this repo. Change settings with `docker exec hermes hermes config set <key> <value>`.
- Settings applied there: `model.provider claude-subscription-directsdk-experimental` + `model.default sonnet` (`fallback_providers`: OpenRouter `anthropic/claude-sonnet-5.5`; every `auxiliary.*` task pinned to the subscription), `webapp.enabled/host 0.0.0.0/port 9120`, `memory.provider honcho`, and `terminal.env_passthrough` (names of `ai` keys exposed to its tools; not a security boundary, Hermes only blocks its own provider keys).
- **The `ai` stack's Komodo Environment is Hermes's key set**, not a master list (see [Secrets](#secrets)): `hermes` loads all of it (`env_file: .env`). Its tools run inside its own container (no Docker socket, no `/mnt/user` mount), but the keys include Komodo admin, Home Assistant, UniFi and Technitium admin, so Hermes can manage the lab through their APIs. When you add a key anywhere, add it to `ai` only if Hermes reads it, then redeploy `ai` (restarts Hermes).
- ⚠️ `HOMELAB_GITHUB_TOKEN` lets Hermes push to this repo's `main`, which Komodo deploys automatically. So Hermes (or anyone who reaches it through Telegram or the webapp) can deploy any container, which amounts to root on the-ark, and can take DNS down. Chosen deliberately; to undo it, scope the token to `jarvis-vault` only.
- Never run two Hermes containers on the same data directory.
- Hermes keeps credentials it uses itself out of its terminal and `execute_code` tools, and `env_passthrough` can't override that: `HASS_TOKEN`, `OPENROUTER_API_KEY`, `TELEGRAM_BOT_TOKEN`, `GITHUB_TOKEN`/`GH_TOKEN`, `HERMES_DASHBOARD_*` and other provider/platform keys. To give its tools such a value, use another name (hence `HOMELAB_GITHUB_TOKEN`). Check a name with `docker exec hermes /opt/hermes/.venv/bin/python -c 'import terminal_backends.local_env_policy as p; print("NAME" in p._HERMES_PROVIDER_ENV_BLOCKLIST)'`.
- Home Assistant: the `homeassistant` plugin (enabled automatically because `HASS_TOKEN` is set) gives Hermes `ha_*` tools, using `HASS_URL` from `compose.yaml`. Its event feed is off: no `watch_domains`/`watch_entities`/`watch_all` is set under `platforms.homeassistant.extra`, so no HA state change reaches the agent.
- Hermes's reference library (Obsidian vault) is at `/mnt/user/appdata/hermes/vault`, pushed to the `sufyan-motala/jarvis-vault` repo (keep it private).

### `ai-services` — services Hermes uses

Internal-only on the `homelab` network, except the `usage` dashboard (LAN port 9122), Miniflux (9125), Langfuse (9126) and changedetection.io (9127). Redeploying this stack never restarts Hermes, but briefly interrupts its memory, voice and search.

| Service | Port | Purpose |
| --- | --- | --- |
| ollama | — (internal `:11434`) | [Ollama](https://ollama.com) local LLM on the shared GPU, pinned `0.40.21`, for private-data jobs (e.g. `qwen3:8b`); no host port or tunnel route. `KEEP_ALIVE=5m` frees VRAM when idle; flash attention + `q8_0` KV cache to cut memory. Models in `/mnt/user/appdata/ollama` |
| honcho-api | — (internal `:8000`) | [Honcho](https://github.com/plastic-labs/honcho) memory server for Hermes. Runs DB migrations on start |
| honcho-deriver | — | Honcho background worker: derives conclusions, summaries and dreams from conversations |
| honcho-db | — | Postgres 15 + pgvector for Honcho, data in `/mnt/user/appdata/honcho/postgres` |
| honcho-redis | — | Honcho cache, data in `/mnt/user/appdata/honcho/redis` |
| searxng | — (internal `:8080`) | [SearXNG](https://github.com/searxng/searxng) metasearch, JSON API at `http://searxng:8080/search?q=...&format=json`. Settings in `stacks/ai-services/searxng/settings.yml` (a Komodo `config_file`), secret from `SEARXNG_SECRET`. Hermes uses it as its `web_search` backend via `SEARXNG_URL` (compose env, `ai` stack) + `web.search_backend searxng` |
| usage | 9122 → 8080 | Hermes usage dashboard (`stacks/ai-services/usage/app.py`, stdlib Python on `python:3-alpine`): Claude subscription limits, one card per pooled login (Anthropic OAuth usage endpoint, using each login's `.credentials.json` mounted read-only; `CLAUDE_ACCOUNTS=label=dir,...`), Claude API-equivalent cost (Claude account usage only, no OpenRouter; estimated from Hermes `state.db` by the `usage-export` cron into `/mnt/user/appdata/hermes/usage-export`, mounted read-only) and OpenRouter credits (`/credits`, falling back to `/key`). All amounts shown in CAD (USD→CAD via frankfurter.app, cached 12h). LAN only, no auth, cached 60s |
| hermes-backup | — | Daily 01:50 backup to the Unraid `backups` share (see [Backups](#backups)). `stacks/ai-services/hermes-backup/backup.sh` on the `pgvector/pgvector:pg15` image (same major as honcho-db); `PGPASSWORD` comes from `HONCHO_DB_PASSWORD` in the stack env. Never restarts Hermes |
| crawl4ai | — (internal `:11235`) | [Crawl4AI](https://github.com/unclecode/crawl4ai) headless-Chromium crawler, 2 GB limit, `shm_size 1g`. `POST http://crawl4ai:11235/md` returns LLM-ready markdown for JS-heavy or bot-walled pages that SearXNG/`web_extract` cannot read. Every call needs `Authorization: Bearer $CRAWL4AI_API_TOKEN` (without a token the server binds loopback and resets connections) |
| miniflux | 9125 → 8080 | [Miniflux](https://miniflux.app) RSS/Atom reader; Hermes's feed backend for the `watchers` skill (API `http://miniflux:8080/v1/`). LAN only |
| miniflux-db | — | Postgres 15 for Miniflux, data in `/mnt/user/appdata/miniflux/postgres` |
| langfuse-web | 9126 → 3000 | [Langfuse](https://langfuse.com) v4 LLM tracing UI + API. Org/project/keys/admin seeded by `LANGFUSE_INIT_*` on first start. Hermes's `langfuse` plugin ships one trace per turn here (`HERMES_LANGFUSE_BASE_URL=http://langfuse-web:3000`, keys in Hermes's `/opt/data/.env`). LAN only |
| langfuse-worker | — | Langfuse background ingestion/eval worker |
| langfuse-db | — | Postgres 17 for Langfuse, data in `/mnt/user/appdata/langfuse/postgres` |
| langfuse-clickhouse | — | ClickHouse (pinned to upstream's tag) trace/analytics store, data in `/mnt/user/appdata/langfuse/clickhouse` |
| langfuse-redis | — | Redis 7 queue/cache (password-protected), data in `/mnt/user/appdata/langfuse/redis` |
| langfuse-minio | — | MinIO blob store for event/media payloads, data in `/mnt/user/appdata/langfuse/minio` (runs as root: fresh bind dir is root-owned; internal only). Upstream's `ai-gateway` service is omitted |
| changedetection | 9127 → 5000 | [changedetection.io](https://changedetection.io) page-change watcher for sources without RSS (job boards, prices, stock). Data in `/mnt/user/appdata/changedetection`. Hermes reads it through its API (`x-api-key`, `changedetection-digest` cron); no notification URLs configured. LAN only, no password set |
| changedetection-browser | — | `sockpuppetbrowser` headless Chrome the watcher uses for JS-rendered pages (`PLAYWRIGHT_DRIVER_URL`), 1 GB limit |

- Honcho has no host ports and auth is off. It is reachable only from the `homelab` network (`http://honcho-api:8000`). Its LLM (`anthropic/claude-haiku-5.5`) and embedding (`openai/text-embedding-3-small`) calls use `OPENROUTER_API_KEY`. Hermes points at it via `/mnt/user/appdata/hermes/honcho.json` (`baseUrl`). `pg15` is pinned: a major upgrade needs a dump/restore.
- Voice (disabled 2026-12-13, services commented out in `compose.yaml`): `kokoro` and `speaches` have no host ports. Hermes reaches STT through `STT_OPENAI_BASE_URL`/`STT_OPENAI_MODEL` (compose env, `ai` stack) and TTS through `tts.openai.base_url http://kokoro:8880/v1` + `tts.openai.voice bm_george` (set with `hermes config set`; `tts.provider openai`, `stt.provider openai`). `VOICE_TOOLS_OPENAI_KEY` is a placeholder, not a secret.
- New service Hermes should use? Add it here, not to `ai`.

### `apps` — my own projects

Apps built from my own repos, each published as an image by that repo's CI. Kept out of `ops` so an app redeploy never restarts monitoring or Homepage. LAN only, except `transactions-demo` (public through the Cloudflare Tunnel).

| Service | Port | Purpose |
| --- | --- | --- |
| transactions | 9124 → 8000 | [transactions](https://github.com/sufyan-motala/transactions): self-hosted bank-transaction viewer (SimpleFIN). Runs as `99:100`; SQLite in `/mnt/user/appdata/transactions` (back it up; holds encrypted bank credentials). Open self-registration, so it must stay LAN only. `TRANSACTIONS_SECRET_KEY` must never change |
| transactions-demo | none (tunnel only) | Public demo of transactions (`DEMO_MODE=true`): a throwaway sandbox of sample data per visitor, no accounts, no outbound requests, data on tmpfs (256 MB). Cloudflare Tunnel route → `http://transactions-demo:8000`. Trusts `X-Forwarded-For` from the `homelab` network (172.20.0.0/16) |

### `ios` — spare iPhone for Hermes

| Service | Port | Purpose |
| --- | --- | --- |
| ios-agent | — (internal `:3000/mcp`) | One container (not privileged; `NET_ADMIN` + USB cgroup rule, 1 GB limit): usbmuxd, [go-ios](https://github.com/danielpaulus/go-ios) (iOS 17+ tunnel, launches WebDriverAgent), [mobile-mcp](https://github.com/mobile-next/mobile-mcp) (Streamable HTTP MCP, bearer `IOS_MCP_TOKEN`) |

- Purpose: a dedicated iPhone (logged into Chexy) that Hermes drives to draft the monthly house-bill payments from bill screenshots. Hermes never submits a payment without the owner's explicit approval.
- No host ports. WebDriverAgent (`:8100`) is unauthenticated control of the phone and the `homelab` network is shared by every stack, so `entrypoint.sh` firewalls `:8100` to loopback inside the container (the container refuses to start if it can't). Only `:3000` (bearer token) is reachable. Hermes reaches `http://ios-agent:3000/mcp` over the `homelab` network, registered under `mcp_servers` in `/mnt/user/appdata/hermes/config.yaml` with the bearer token.
- "The owner approves every send" is Hermes policy (prompt/skill), **not enforced by this stack**: anything holding `IOS_MCP_TOKEN` can drive the phone, including the Chexy app. Treat the token accordingly.
- Pairing records persist in `/mnt/user/appdata/ios-agent/lockdown`; signing assets (incl. the App Store Connect `.p8`) in `/mnt/user/appdata/ios-agent/config`: `chmod 700` it, keys `600`.
- The container exits if usbmuxd, the tunnel, mobile-mcp or the WDA loop dies, so `restart: unless-stopped` recovers it. Node image, `go-ios` and `mobile-mcp` are pinned in `stacks/ios/Dockerfile`; bump deliberately.
- Komodo builds this stack (`build: .`), so its repo checkout must include `stacks/ios/`. Create the `ios` Komodo stack and its Environment (`IOS_*`) by hand.
- Setup: plug in the phone, enable Developer Mode, tap Trust, create an App Store Connect API key, then `docker exec -it ios-agent /setup-wda.sh` (signs and installs WDA with the paid developer account, valid 1 year; no Mac needed). Not yet verified on hardware.

### `komodo` (not in repo)

| Service | Port |
| --- | --- |
| komodo-core | 9120 |
| komodo-periphery | 8120 (internal) |
| komodo-mongo | 27017 (internal) |

## Backups

Unraid share `backups` (created 2026-12-15): array-backed (`shareUseCache=yes`, pool `cache`; the mover moves it to the array), exported **private** over SMB with no users granted (so no guest/public access; grant a user in the Unraid UI to browse it), NFS off. The `hermes` folder is mode 700. Backups contain secrets (`.env`): never make the share public.

| What | When | Where |
| --- | --- | --- |
| `hermes-backup` service (`ai-services`): `pg_dumpall` of honcho-db (`honcho-db.sql.gz`, `gzip -t` checked) + tarball of `/mnt/user/appdata/hermes` (`hermes-data.tgz`, excluding `cache/ logs/ work/ .cache/ npm-global/ venvs/ installs/ lsp/ runtime/ environments/` and per-profile caches; includes `vault/Private`, `.env`, `honcho.json`, `memories/`, `state.db`, `cron/`, `skills/`, `profiles/`) + `SHA256SUMS` | daily 01:50, 14 days kept | `/mnt/user/backups/hermes/<YYYY-MM-DD>/` |
| Status for the watchdog | every run | `/mnt/user/appdata/hermes/metrics/backup-hermes.json` (`ok`, `epoch`); `homelab-watch.py` alerts if older than 36 h or `ok` is false |

Run now: `touch /mnt/user/appdata/hermes/metrics/backup-now` (picked up within 20 s). Not covered: mediacms-db (its password lives in the `mediacms` stack), Plex/*arr appdata, Komodo, `/boot/config`, off-site copy (see the staged restic proposal).

Restore (on the-ark, as root; stop Hermes first for a full restore):
- Files: `tar -xzf /mnt/user/backups/hermes/<date>/hermes-data.tgz -C /tmp/restore ./path/to/file`, then copy into `/mnt/user/appdata/hermes/`.
- honcho-db: `zcat /mnt/user/backups/hermes/<date>/honcho-db.sql.gz | docker exec -i honcho-db psql -U honcho -d postgres` (the dump uses `--clean`, so it drops and recreates objects; stop `honcho-api` and `honcho-deriver` first).

## Public exposure

The only UDM Pro port forward is WireGuard (below). Nothing else is port-forwarded. Public access goes through the Cloudflare Tunnel, whose hostname → service routes are configured in the Cloudflare Zero Trust dashboard, not in this repo. Routes point at host ports (`http://192.168.1.201:<port>`), not container names, so they don't depend on Docker networks.

| Hostname | Service |
| --- | --- |
| requests.sufyan.ca | seerr (`:5055`, behind Cloudflare Access) |
| videos.sufyan.ca | mediacms (`:8090`) |

### WireGuard

WireGuard is UDP, so it can't use the Cloudflare Tunnel. It is the one exception to "no UDM port forwards": **UDP 51820 → 192.168.1.201:51820** on the UDM Pro (set manually in UniFi). Clients connect to `sufyan.ddns.net`, which must track the WAN IP (DDNS). The wg-easy UI (`:51821`, plain HTTP) is LAN only; never forward or tunnel it.

First start (image `wg-easy:15`, a major-version pin like `pg15`) shows a setup wizard: create the admin account, then under Admin → Config set Host `sufyan.ddns.net`, Port `51820`, and under Admin → Interface/Defaults set DNS `192.168.1.2` and Allowed IPs `0.0.0.0/0, ::/0` (full tunnel). Clients, keys and settings live in `/mnt/user/appdata/wg-easy` (back it up; it holds private keys).

## Projects hosted from this lab

Apps I build are separate repos; this repo only runs their images. All three are tracked by Hermes's `coder` profile (backlog, quality pipeline, PRs).

| Project | Repo | Status on the-ark |
| --- | --- | --- |
| labsky | [sufyan-motala/labsky](https://github.com/sufyan-motala/labsky) | Running (`ops` stack, port 9123, `ghcr.io/sufyan-motala/labsky:latest`) |
| transactions | [sufyan-motala/transactions](https://github.com/sufyan-motala/transactions) | Running (`apps` stack, port 9124, `sufyanmotala/transactions-web:latest` from Docker Hub). LAN only; public demo as `transactions-demo` (tunnel only) |
| tablewatch | [sufyan-motala/tablewatch](https://github.com/sufyan-motala/tablewatch) | Not hosted (not needed for now) |

## Repo layout

```text
stacks/                  # one dir per Komodo stack, each with compose.yaml
├── network/             # cloudflared, wg-easy; creates the `homelab` network
├── media/               # plex, *arrs, sabnzbd, seerr, tautulli
│   └── recyclarr.yml
├── home/                # homeassistant, scrypted
├── ops/                 # homepage, scrutiny, krusader, labsky, monitoring (prometheus, grafana, exporters)
│   ├── homepage/        # mounted into the homepage container
│   └── monitoring/      # prometheus.yml, blackbox.yml, snmp.yml, Grafana provisioning + dashboards
├── mediacms/
│   └── local_settings.py
├── apps/                # transactions (my own projects)
├── ai/                  # hermes (Hermes Agent)
├── ios/                 # ios-agent: Dockerfile, entrypoint.sh, setup-wda.sh (spare iPhone via MCP)
└── ai-services/         # honcho, ollama, searxng, usage, crawl4ai, miniflux, langfuse, changedetection
    ├── searxng/settings.yml
    ├── usage/app.py     # usage dashboard, mounted into the usage container
    └── hermes-backup/backup.sh  # daily Hermes + honcho-db backup, mounted into hermes-backup
infra/                   # bare-metal hosts, built with Ansible (see infra/README.md)
├── ansible/             # oracle (DNS, NUT) and argus (rack screen) playbooks + roles
├── technitium/          # configure.sh: applies DNS settings to oracle's Technitium via API (run by Ansible)
└── grafana/             # homelab_dashboard.py: generates the Homelab dashboard JSON shown on argus
scripts/
└── sync-env.sh          # rebuilds local .env from Komodo
.env.example             # template for .env (just the Komodo key; sync-env.sh fills the rest)
.env                     # local only (gitignored): API keys for managing the lab from this machine
```
