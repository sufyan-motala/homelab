# homelab

Infrastructure-as-code for my homelab. This repo holds the Docker Compose stacks running on **the-ark**, deployed by [Komodo](https://komo.do).

> Last verified against the live server: 2026-12-07

## Overview

```text
Internet
   │
   ├── Cloudflare Tunnel (cloudflared container) ──► requests.sufyan.ca, videos.sufyan.ca
   │
UDM Pro (192.168.1.1) ── gateway, UniFi Network 11.1
   │   Network: "Default" 192.168.1.0/24, VLAN 1 (no other VLANs), IPv6 disabled
   │   DHCP: .11–.200, DNS handed out = 192.168.1.201 (Technitium) only
   │   Wi-Fi: main SSID + IoT SSID, both on Default
   │
   ├── UAP-nanoHD (192.168.1.3)
   ├── UAP-AC-LR  (192.168.1.4) ── currently offline
   └── the-ark    (192.168.1.201) ── Unraid, all services
```

## DNS

| Component | Setting |
| --- | --- |
| Clients | Get **`192.168.1.201` (Technitium on the-ark) as their only DNS server** via UDM DHCP |
| Technitium | Forwards to `1.1.1.1` / `8.8.8.8` (unfiltered). Tuning in `stacks/network/technitium/configure.sh` |
| UDM Pro | Upstream (WAN) DNS `1.1.1.1` / `8.8.8.8`. Only used by the UDM itself |
| the-ark host | Uses `192.168.1.1` (static, in Unraid network settings). Keep it that way, so the-ark can resolve while Docker is down |
| IPv6 | Disabled on the Default network, so clients can't bypass Technitium via the UDM's IPv6 DNS |

⚠️ **There is deliberately no fallback DNS server.** If Technitium or the-ark is down (reboot, Docker restart, array stop, Unraid identity/network changes), **the whole network loses DNS** until it's back. Emergency fix: in UniFi, set **Settings → Networks → Default → DHCP → DNS Server** back to Auto. Plan: a dedicated DNS server becomes primary, and the-ark becomes secondary (settings applied with the same `configure.sh`).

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

Komodo (v2.3.4) runs on the-ark and is the only way stacks get deployed.

- **Komodo UI / API:** <http://192.168.1.201:9120>
- Komodo itself (core + periphery + mongo) is **not** in this repo. Its compose file is at `/mnt/user/appdata/komodo/mongo.compose.yaml` with secrets in `compose.env` alongside it.
- One Komodo server (`Local`) and five Stacks: `network`, `media`, `home`, `ops` and `mediacms` (see [Stacks](#stacks)). Each tracks `sufyan-motala/homelab@main` over HTTPS (GitHub account token stored in Komodo), with run directory `stacks/<stack>` and env file `.env`.
- Secrets are set in each Stack's **Environment** in Komodo. Komodo writes them to `.env` at deploy time. They are never committed. Each stack's `.env.example` lists the required variable names (and where each value comes from) and must stay in sync with Komodo. A key used by two stacks (`SONARR_API_KEY`, `RADARR_API_KEY` in `media` and `ops`) is set in both with the same value. `scripts/sync-env.sh` merges every stack's values into the local `.env` used for managing the lab (and refuses if a shared key differs).

### Pushing to `main` deploys automatically

Komodo procedures `poll-<stack>-stack` (one per stack) run **every minute** and execute `DeployStackIfChanged`. Stack webhooks are also enabled in Komodo. No manual deploy step is needed, so treat a push to `main` as a production deploy. What happens depends on which files changed:

| Change | Result |
| --- | --- |
| `compose.yaml` | Full redeploy: `git pull`, `docker compose pull`, `up -d`. Because of the `pull`, **every `:latest` image in the stack is updated** and those containers are recreated |
| A file in the stack's Komodo `config_files` list (below) | Only the listed service is restarted. No image pull |
| Any other file (docs, `.env.example`, new unlisted files) | Nothing deploys |

Komodo `config_files` (set in each Stack's config in Komodo, not in this repo):

| Stack | File | Restarts |
| --- | --- | --- |
| ops | `homepage/bookmarks.yaml`, `docker.yaml`, `services.yaml`, `settings.yaml`, `widgets.yaml` | homepage |
| media | `recyclarr.yml` | recyclarr |
| mediacms | `local_settings.py` | mediacms |

A file mounted into a container must be added to this list, or changes to it won't deploy. A manual deploy also works: **Deploy** in the Komodo UI, or the `DeployStack` API call.

Komodo updates its server checkout with `git checkout -f main && git pull --rebase`.

### Other scheduled procedures

| Procedure | Schedule | Notes |
| --- | --- | --- |
| Backup Core Database | daily 01:00 | Writes to `/etc/komodo/backups`. ⚠️ On Unraid `/etc` is RAM, so **these backups are lost on reboot** |
| Global Auto Update | daily 03:00 | Currently does nothing for these stacks: image polling / auto-update is off. Images update only on redeploy |
| Rotate Server Keys | — | Komodo default |
| docker-cleanup | Sundays 04:30 (America/Toronto) | Two sequential stages: prune unused images (`docker image prune -a`), then build cache. Deliberately no container, network, volume or system prune. Stages must stay separate: two prunes in one stage run in parallel and fail with "Resource is busy" |

Komodo's own database lives in Docker named volumes (`komodo_mongo-data`) inside the Docker image on the cache pool, so it persists across reboots.

## Stacks

Services are split into stacks by how often they change and what a restart breaks, so a routine edit (an *arr, Homepage) never redeploys DNS or Home Assistant. Bridge-network services share the `homelab` network, which the `network` stack creates; the other stacks join it as `external`, so **deploy `network` first** on a fresh install. Containers in different stacks reach each other by `container_name` over `homelab` (e.g. bazarr → `http://subgen:9000`). Common env: `PUID=99 PGID=100 UMASK=002 TZ=America/Toronto`.

### `network` — DNS and the tunnel

⚠️ Redeploying this stack takes **DNS down for the whole network** for a few seconds. Change it rarely.

| Service | Port | Purpose |
| --- | --- | --- |
| technitium | 53 tcp/udp, 5380 UI (host network) | Technitium DNS, tuned for latency: forwards over UDP to Cloudflare + Google (all four raced on every miss), big cache (min TTL 300s) with prefetch, instant serve-stale (expired entries answered from cache, refreshed in background), no blocking, no local DNSSEC. Settings are applied by `stacks/network/technitium/configure.sh`. **The network's only DNS server** (see [DNS](#dns)) |
| cloudflared | — | Cloudflare Tunnel for public hostnames |

Secrets: see `stacks/network/.env.example`.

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
| sabnzbd | 8081 → 8080 | Usenet downloader. Mounts `/mnt/user/data` like the *arrs (a direct `/mnt/cache/data` mount broke when the mover deleted that folder) |

Secrets: see `stacks/media/.env.example`.

### `home` — home automation and cameras

| Service | Port | Purpose |
| --- | --- | --- |
| homeassistant | 8123 (host network) | Home Assistant (container install, LAN only). Config in `/mnt/user/appdata/homeassistant` and managed in the HA UI, not in this repo |
| scrypted | 10443 (host network) | Camera / HomeKit bridge, GPU |

No secrets.

### `ops` — dashboard and admin tools

| Service | Port | Purpose |
| --- | --- | --- |
| homepage | 3000 | Dashboard. Config in `stacks/ops/homepage/`. Includes Plex, Tautulli, Home Assistant, Technitium, Unraid, UniFi and Komodo widgets. No bookmarks or search |
| scrutiny | 8082 → 8080 | Disk SMART monitoring |
| binhex-krusader | 6080 | Web file manager (`/mnt/user` → `/media`) |

Secrets (mostly Homepage widget keys): see `stacks/ops/.env.example`.

### `mediacms` — video hosting

Joins the external `homelab` network, so **the `network` stack must be deployed first**.

| Service | Port | Purpose |
| --- | --- | --- |
| mediacms | 8090 → 80 | MediaCMS. Public at `videos.sufyan.ca` |
| mediacms-db | — | Postgres 15 (`/mnt/user/appdata/mediacms/postgres`) |
| mediacms-redis | — | Redis |

Django overrides in `stacks/mediacms/local_settings.py`. Secrets: see `stacks/mediacms/.env.example`.

### `komodo` (not in repo)

| Service | Port |
| --- | --- |
| komodo-core | 9120 |
| komodo-periphery | 8120 (internal) |
| komodo-mongo | 27017 (internal) |

## Public exposure

Nothing is port-forwarded on the UDM Pro for these services. Public access goes through the Cloudflare Tunnel, whose hostname → service routes are configured in the Cloudflare Zero Trust dashboard, not in this repo. Routes point at host ports (`http://192.168.1.201:<port>`), not container names, so they don't depend on Docker networks.

| Hostname | Service |
| --- | --- |
| requests.sufyan.ca | seerr (`:5055`, behind Cloudflare Access) |
| videos.sufyan.ca | mediacms (`:8090`) |

## Repo layout

```text
stacks/
├── network/             # technitium, cloudflared; creates the `homelab` network
│   └── technitium/      # configure.sh: applies DNS settings via API
├── media/               # plex, *arrs, sabnzbd, seerr, tautulli
│   └── recyclarr.yml
├── home/                # homeassistant, scrypted
├── ops/                 # homepage, scrutiny, krusader
│   └── homepage/        # mounted into the homepage container
└── mediacms/
    ├── compose.yaml
    ├── .env.example
    └── local_settings.py
scripts/
└── sync-env.sh          # rebuilds local .env from Komodo
.env.example             # template for .env (just the Komodo key; sync-env.sh fills the rest)
.env                     # local only (gitignored): API keys for managing the lab from this machine
```
