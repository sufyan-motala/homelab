# infra

Host-level infrastructure as code for machines that are **not** Unraid containers. (Compose stacks for the-ark live in `../stacks/`.)

All of it is **Ansible** (`ansible/`): it turns a freshly installed Debian box into the finished server (OS baseline, tuning, Docker, the host's role). Bare metal has no provisioning API, so there is no Terraform: each host sets its own static IP (outside the DHCP pool) and its DNS name comes from the `records` list in `stacks/network/technitium/configure.sh`. Rebuilding a host = reinstall Debian, then `ansible-playbook`.

## Hosts

| Host | Status | Role | IP |
| --- | --- | --- | --- |
| `argus` | running | Metrics wall above the rack: Prometheus + Grafana (Docker) collecting from every host, UniFi and Technitium; Chromium kiosk shows Grafana (left) and the usage page (right) | 192.168.1.203 |
| `oracle` | in progress | **The network's only DNS server** (Technitium, native, no Docker) + NUT server for the UPS (Docker), tuned for lowest latency | 192.168.1.2 |

Static IPs sit outside the DHCP pool (.11-.200).

## Installing Debian on a new host

Debian 13 (trixie) netinst: hostname = the host name, **static IP** from the table above (gateway `192.168.1.1`, netmask `255.255.255.0`), **leave the root password blank** (Debian then installs sudo and gives your user sudo rights). In "Software selection" untick everything except **SSH server** and **standard system utilities**. Guided partitioning is fine. Afterwards: `ssh-copy-id <user>@<ip>`, and on the box `echo '<user> ALL=(ALL) NOPASSWD:ALL' | sudo tee /etc/sudoers.d/<user>`.

## Bring up argus

argus is an ASUS N3700T mini PC (Pentium N3700, 4 GB, 64 GB mSATA) with a 24" 1080p monitor on HDMI.

1. Install Debian as above (hostname and user `argus`, IP 192.168.1.203).
2. **Configure it.** In `inventory/group_vars/all/secrets.yml` set `grafana_admin_password`, `unifi_api_key` (same value as `UNIFI_API_KEY`) and `technitium_monitoring_token` (see [Metric sources](#metric-sources)), then
   ```bash
   cd infra/ansible
   ansible-galaxy collection install -r requirements.yml
   ansible-playbook playbooks/argus.yml
   ```
   It reboots by itself when kernel args change (argus serves nothing critical). If the box is still on a DHCP address, run once with `-e ansible_host=<that IP> -e allow_reboot=false`, then `sudo reboot` it by hand: it comes back on `static_ip` from `inventory/hosts.yml`. Re-runs are idempotent (`changed=0`).

Roles: `base`, `kiosk_tuning`, `static_ip`, `docker`, `node_exporter`, `monitoring`, `kiosk`.

- Grafana: <http://192.168.1.203:3000> (anonymous viewers read-only; `admin` / `grafana_admin_password` to edit). Prometheus: <http://192.168.1.203:9090>.
- The screen: `kiosk.service` runs cage (a one-app Wayland compositor) + Chromium on tty1. Chromium opens `/opt/kiosk/index.html`, which splits the screen into two iframes. URLs, split, per-pane zoom and reload interval are `kiosk_*` in `inventory/group_vars/argus.yml`. Chromium restarts daily (long-running Grafana tabs leak memory) and keeps its profile in RAM.
- See what's on the screen from anywhere: `ssh argus sudo kiosk-screenshot` writes `/tmp/kiosk.png`.

### argus tuning

Everything lives in `ansible/inventory/group_vars/argus.yml` (`roles/kiosk_tuning`). The goals are smooth rendering, no wasted RAM and a long-lived SSD, not latency.

| What | How |
| --- | --- |
| Smooth rendering | `performance` CPU governor (`cpu-governor.service`); the N3700 is a 6 W part |
| More usable RAM | zram swap (zstd, 50% of RAM, priority 100) in front of the disk swap partition; `vm.swappiness=100`, `vm.page-cluster=0` |
| Fewer SSD writes | journal capped at 200 MB, Docker logs rotated (`local` driver, 3 x 10 MB), Chromium profile in RAM, weekly TRIM |
| Containers capped | Prometheus 768 MB, Grafana 512 MB, unpoller 128 MB, blackbox 64 MB, so the browser always has room |
| Prometheus | 180 days, hard-capped at 20 GB |
| Only the real monitor | The board has an unused eDP (laptop panel) header that reports "connected". It's turned off inside cage with `wlr-randr` (`kiosk_disable_outputs`). **Not** with the kernel arg `video=eDP-1:d`: on this Cherry View iGPU it crashes i915 at boot and the next reboot hangs (a full power-off fixes it) |

### Metric sources

| Source | Exporter | Where |
| --- | --- | --- |
| argus, oracle | `prometheus-node-exporter` (Debian package, `roles/node_exporter`) | :9100 on each host |
| the-ark | `node-exporter`, `cadvisor` (containers), `nvidia-gpu-exporter` (RTX 3060 Ti) | `ops` stack: :9100, :9338, :9835 |
| UniFi (UDM Pro, switch, APs, clients, WAN) | `unpoller`, using the UniFi API key | container on argus |
| Technitium (oracle) | built-in `/api/dashboard/metrics/text` (Technitium 15+), metrics prefixed `technitium_` | token of Technitium user `monitoring` (Dashboard: View only), sent from a file as a Bearer header |
| Ping, DNS, web services | `blackbox` (ICMP, a real DNS query through oracle, HTTP checks) | container on argus; targets in `group_vars/argus.yml` |

The Technitium token: in Technitium, Administration → Users → add `monitoring`; Administration → Permissions → Dashboard → give `monitoring` View; log in as `monitoring` → Create API Token.

Not collected yet: the UPS (NUT) until its USB cable is plugged into oracle; per-disk SMART (Scrutiny has its own UI).

### The dashboard

`infra/grafana/homelab_dashboard.py` builds `ansible/roles/monitoring/files/dashboards/homelab.json` (stdlib Python; edit the script, not the JSON). It's laid out for the left half of the screen (960 x 1080) with no scrolling: internet + network stats, a servers table (status, CPU, RAM, disk, temp, load, uptime), CPU and internet traffic history, the-ark storage / GPU / busiest containers, UniFi devices, DNS stats, and up/down tiles for every web service. Then re-run the playbook; Grafana reloads it within 10 s.

## Bring up oracle

oracle replaces Technitium on the-ark as the **only** DNS server. Build and test it alongside the-ark, then cut over.

**Phase 0: BIOS.** Restore on AC power loss = **Power On** (it must come back by itself after an outage). C-states off (or C1 only), ASPM off, any "energy efficient"/"eco" mode off, power profile = performance.

**Phase 1: Debian 13.** As in [Installing Debian](#installing-debian-on-a-new-host): hostname and user `oracle`, IP `192.168.1.2`.

**Phase 2: Configure (Ansible).** Set `technitium_admin_password` and the two `nut_*_password`s in `inventory/group_vars/all/secrets.yml`, then
```bash
cd infra/ansible
ansible-galaxy collection install -r requirements.yml
ansible-playbook playbooks/oracle.yml -e allow_reboot=true
```
Roles: `base`, `tuning`, `static_ip`, `technitium` (official installer, then `stacks/network/technitium/configure.sh` against oracle: all DNS settings plus the `home.arpa` zone), `docker`, `nut` (skipped until the UPS USB cable is plugged in; re-run after), `node_exporter` (host metrics on :9100 for argus). Re-runs are idempotent; preview with `--check --diff`. Once oracle is the only DNS server, leave out `allow_reboot` and reboot at a quiet time; the playbook says when a reboot is pending.

**Phase 3: Test before cutover.** From your Mac: `dig @192.168.1.2 example.com`, `dig @192.168.1.2 oracle.home.arpa`; for the UPS, `docker exec nut-upsd upsc ups@localhost` on oracle.

**Phase 4: Cutover** (separate change, ask first): UniFi DHCP DNS → `192.168.1.2`, wg-easy DNS → `192.168.1.2`, Homepage Technitium widget → oracle, the-ark joins NUT as a client (`upsremote`), then remove `technitium` from the `network` stack.

### oracle tuning

Everything lives in `ansible/inventory/group_vars/oracle.yml`, with a comment on each knob.

| What | How | Applied |
| --- | --- | --- |
| No swap | `swapoff`, swap lines commented out of fstab, `swap.target` masked | now |
| CPU never sleeps deeply | `intel_idle.max_cstate=0 processor.max_cstate=1` (C1 only, ~1-2 us wake-up). `tuning_cpu_idle: poll` = `idle=poll` (never idles; hot, rarely faster) | reboot |
| CPU at full speed | `performance` governor + EPP (`perf-tuning.service`) | now |
| No NIC / PCIe / USB power saving | EEE off, interrupt coalescing off, `pcie_aspm=off`, runtime PM off for all PCI/USB devices, `usbcore.autosuspend=-1` | now + reboot |
| Fewer timer interrupts | `nowatchdog nmi_watchdog=0`, `vm.stat_interval=10` | reboot |
| No conntrack for DNS | nftables `inet dns_notrack` table (raw priority) skips connection tracking for UDP 53, which Docker would otherwise turn on for every query. Docker's own tables are untouched | now |
| Network stack | bigger UDP socket buffers, busy polling (50 us), wide source-port range; `bpftune` auto-tunes the rest (it leaves alone any sysctl set here) | now |
| Technitium | native systemd unit + drop-in: .NET Server GC, `Nice=-10`, high file limit | restart |
| Optional | `tuning_mitigations_off: true` adds `mitigations=off` (faster syscalls, weaker CPU isolation). Off by default | reboot |

oracle's own `/etc/resolv.conf` is `127.0.0.1` then `1.1.1.1`, so it can still reach apt if Technitium is down. Its address is static on the box, so DNS doesn't depend on the UDM's DHCP after a power cut.

### NUT

`nut-upsd` (image `instantlinux/nut-upsd`) talks to the CyberPower over USB and serves port 3493. Users: `upsmon` (primary, used inside the container) and `upsremote` (secondary, for clients). oracle's own shutdown on low battery is the native `nut-client` (`nut-monitor.service`), because a container can't power off its host.

## Secrets and the public repo

This repo is public. `inventory/group_vars/all/secrets.yml` is gitignored and holds every password and token (Grafana, UniFi API key, Technitium admin and monitoring token, NUT). Back it up privately; never commit it.
