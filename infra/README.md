# infra

Host-level infrastructure as code for machines that are **not** Unraid containers. (Compose stacks for the-ark live in `../stacks/`.)

All of it is **Ansible** (`ansible/`): it turns a freshly installed Debian box into the finished server (OS baseline, tuning, Docker, the host's role). Bare metal has no provisioning API, so there is no Terraform: each host sets its own static IP (outside the DHCP pool) and its DNS name comes from the `records` list in `stacks/network/technitium/configure.sh`. Rebuilding a host = reinstall Debian, then `ansible-playbook`.

## Hosts

| Host | Status | Role | IP |
| --- | --- | --- | --- |
| `argus` | in progress | Metrics wall: Grafana + Prometheus + node-exporter in Docker, Chromium kiosk on the screen above the rack | 192.168.1.203 |
| `oracle` | in progress | **The network's only DNS server** (Technitium, native, no Docker) + NUT server for the UPS (Docker), tuned for lowest latency | 192.168.1.2 |

Static IPs sit outside the DHCP pool (.11-.200).

## Installing Debian on a new host

Debian 13 (trixie) netinst: hostname = the host name, **static IP** from the table above (gateway `192.168.1.1`, netmask `255.255.255.0`), **leave the root password blank** (Debian then installs sudo and gives your user sudo rights). In "Software selection" untick everything except **SSH server** and **standard system utilities**. Guided partitioning is fine. Afterwards: `ssh-copy-id <user>@<ip>`, and on the box `echo '<user> ALL=(ALL) NOPASSWD:ALL' | sudo tee /etc/sudoers.d/<user>`.

## Bring up argus

1. Install Debian as above (user `sufyan`, IP 192.168.1.203).
2. **Configure it**
   ```bash
   cd infra/ansible
   ansible-galaxy collection install -r requirements.yml
   cp inventory/group_vars/all/secrets.yml.example inventory/group_vars/all/secrets.yml   # gitignored: set grafana_admin_password
   ansible-playbook playbooks/argus.yml
   ```
   Re-running is safe (idempotent). Use `--check --diff` to preview.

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
Roles: `base`, `tuning`, `static_ip`, `technitium` (official installer, then `stacks/network/technitium/configure.sh` against oracle: all DNS settings plus the `home.arpa` zone), `docker`, `nut` (skipped until the UPS USB cable is plugged in; re-run after). Re-runs are idempotent; preview with `--check --diff`. Once oracle is the only DNS server, leave out `allow_reboot` and reboot at a quiet time; the playbook says when a reboot is pending.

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

This repo is public. `inventory/group_vars/all/secrets.yml` is gitignored and holds every password (Grafana, Technitium admin, NUT). Back it up privately; never commit it.

## Grafana dashboards (later)

Provisioning is already wired: drop dashboard JSON into `ansible/roles/monitoring/files/dashboards/` and re-run the playbook. Prometheus scrapes argus itself; add the-ark and oracle to `prometheus_scrape_targets` in `ansible/inventory/group_vars/argus.yml` once their exporters exist.
