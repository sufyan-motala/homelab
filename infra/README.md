# infra

Host-level infrastructure as code for machines that are **not** Unraid containers. (Compose stacks for the-ark live in `../stacks/`.)

| Layer | Tool | What it owns |
| --- | --- | --- |
| Network identity | Terraform (`terraform/`) | UniFi fixed-IP reservation + Technitium DNS A record, one per host in `var.hosts` |
| Host config | Ansible (`ansible/`) | OS baseline, Docker, and each host's role |

Bare-metal machines have no hypervisor API, so Terraform does not create them. Terraform gives each host a stable IP and a DNS name; Ansible turns a freshly installed Debian box into the finished server. Rebuilding a host = reinstall Debian, then `ansible-playbook`.

## Hosts

| Host | Status | Role | IP |
| --- | --- | --- | --- |
| `argus` | in progress | Metrics wall: Grafana + Prometheus + node-exporter in Docker, Chromium kiosk on the screen above the rack | 192.168.1.203 |
| `oracle` | in progress | **The network's only DNS server** (Technitium, native, no Docker) + NUT server for the UPS (Docker), tuned for lowest latency | 192.168.1.2 |

Static IPs sit outside the DHCP pool (.11-.200).

## Bring up argus

1. **Install Debian 13 (trixie)** on the box: minimal install + "SSH server" + "standard system utilities", no desktop. Create user `sufyan`, add your SSH public key to `~/.ssh/authorized_keys`, and give `sufyan` passwordless sudo.
2. **Reserve the IP + DNS name**
   ```bash
   cd infra/terraform
   cp terraform.tfvars.example terraform.tfvars   # gitignored: put the real MAC + tokens here
   export TF_VAR_unifi_api_key=... TF_VAR_technitium_api_token=...
   terraform init && terraform plan && terraform apply   # DNS records need oracle up first
   ```
   Reboot the box (or renew DHCP) so it picks up the reservation.
3. **Configure it**
   ```bash
   cd infra/ansible
   ansible-galaxy collection install -r requirements.yml
   cp group_vars/secrets.yml.example group_vars/secrets.yml   # gitignored: set grafana_admin_password
   ansible-playbook playbooks/argus.yml
   ```
   Re-running is safe (idempotent). Use `--check --diff` to preview.

## Bring up oracle

oracle replaces Technitium on the-ark as the **only** DNS server. Build and test it alongside the-ark, then cut over.

**Phase 0: BIOS.** Restore on AC power loss = **Power On** (it must come back by itself after an outage). C-states off (or C1 only), ASPM off, any "energy efficient"/"eco" mode off, power profile = performance. Boot from USB for the install.

**Phase 1: Debian 13 (trixie).** Minimal install with DHCP: hostname `oracle`, user `sufyan`, untick everything in "Software selection" except **SSH server** and **standard system utilities**. Guided partitioning is fine (Ansible disables the swap partition it creates). Then add your SSH key to `~/.ssh/authorized_keys` and give `sufyan` passwordless sudo.

**Phase 2: IP reservation (Terraform, UniFi only).** Put oracle's real MAC in `terraform.tfvars`, then
```bash
cd infra/terraform
terraform apply -target=unifi_client.host   # DNS records come in phase 3, once oracle runs Technitium
```
Reboot oracle; it comes up on 192.168.1.2.

**Phase 3: Configure (Ansible).** Set `technitium_admin_password` and the two `nut_*_password`s in `group_vars/secrets.yml`, plug the UPS USB cable into oracle, then
```bash
cd infra/ansible
ansible-galaxy collection install -r requirements.yml
ansible-playbook playbooks/oracle.yml -e allow_reboot=true
```
Roles: `base`, `tuning`, `static_ip`, `technitium` (official installer, then `stacks/network/technitium/configure.sh` against oracle), `docker`, `nut`. Re-runs are idempotent; preview a re-run with `--check --diff`. While oracle is the only DNS server, leave out `allow_reboot` and reboot at a quiet time; the playbook tells you when a reboot is pending.

**Phase 4: DNS records (Terraform, full).** In oracle's UI (http://192.168.1.2:5380) create an API token (Administration → Sessions → Create Token), export it as `TF_VAR_technitium_api_token`, then `terraform apply`. This creates the `home.arpa` zone and `oracle.home.arpa` / `argus.home.arpa`.

**Phase 5: Test before cutover.** From your Mac: `dig @192.168.1.2 example.com`, `dig @192.168.1.2 oracle.home.arpa`, then `upsc ups@192.168.1.2` (needs NUT client tools) or `docker exec nut-upsd upsc ups@localhost` on oracle.

**Phase 6: Cutover** (separate change, not done yet): UniFi DHCP DNS → `192.168.1.2`, wg-easy DNS → `192.168.1.2`, Homepage Technitium widget → oracle, the-ark joins NUT as a client (`upsremote`), then remove `technitium` from the `network` stack.

### oracle tuning

Everything lives in `ansible/group_vars/oracle.yml`, with a comment on each knob.

| What | How | Applied |
| --- | --- | --- |
| No swap | `swapoff`, swap lines commented out of fstab, `swap.target` masked | now |
| CPU never sleeps deeply | `intel_idle.max_cstate=0 processor.max_cstate=1` (C1 only, ~1-2 us wake-up). `tuning_cpu_idle: poll` = `idle=poll` (never idles; hot, rarely faster) | reboot |
| CPU at full speed | `performance` governor + EPP (`perf-tuning.service`) | now |
| No NIC / PCIe / USB power saving | EEE off, interrupt coalescing off, `pcie_aspm=off`, runtime PM off for all PCI/USB devices, `usbcore.autosuspend=-1` | now + reboot |
| Fewer timer interrupts | `nowatchdog nmi_watchdog=0`, `vm.stat_interval=10` | reboot |
| Network stack | bigger UDP socket buffers, busy polling (50 us), wide source-port range; `bpftune` auto-tunes the rest (it leaves alone any sysctl set here) | now |
| Technitium | native systemd unit + drop-in: .NET Server GC, `Nice=-10`, high file limit | restart |
| Optional | `tuning_mitigations_off: true` adds `mitigations=off` (faster syscalls, weaker CPU isolation). Off by default | reboot |

oracle's own `/etc/resolv.conf` is `127.0.0.1` then `1.1.1.1`, so it can still reach apt if Technitium is down. Its address is set statically on the box (same as the UniFi reservation), so DNS doesn't depend on the UDM's DHCP after a power cut.

### NUT

`nut-upsd` (image `instantlinux/nut-upsd`) talks to the CyberPower over USB and serves port 3493. Users: `upsmon` (primary, used inside the container) and `upsremote` (secondary, for clients). oracle's own shutdown on low battery is the native `nut-client` (`nut-monitor.service`), because a container can't power off its host.

## Secrets and the public repo

This repo is public. `terraform.tfvars`, `*.tfstate*`, and `group_vars/secrets.yml` are gitignored. MAC addresses live only in `terraform.tfvars`. Passwords (Technitium admin, NUT) live only in `group_vars/secrets.yml`. Terraform state is local and contains secrets: back it up privately, do not commit it.

## Grafana dashboards (later)

Provisioning is already wired: drop dashboard JSON into `ansible/roles/monitoring/files/dashboards/` and re-run the playbook. Prometheus scrapes argus itself; add the-ark and oracle to `prometheus_scrape_targets` in `ansible/group_vars/argus.yml` once their exporters exist.
