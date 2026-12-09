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
| `oracle` | planned | Dedicated DNS (Technitium, **native, no Docker**, for performance) + NUT server (Docker is fine) | 192.168.1.202 |

Static IPs sit above the DHCP pool (.11-.200).

## Bring up argus

1. **Install Debian 13 (trixie)** on the box: minimal install + "SSH server" + "standard system utilities", no desktop. Create user `sufyan`, add your SSH public key to `~/.ssh/authorized_keys`, and give `sufyan` passwordless sudo.
2. **Reserve the IP + DNS name**
   ```bash
   cd infra/terraform
   cp terraform.tfvars.example terraform.tfvars   # gitignored: put the real MAC + tokens here
   export TF_VAR_unifi_api_key=... TF_VAR_technitium_api_token=...
   terraform init && terraform plan && terraform apply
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

## Secrets and the public repo

This repo is public. `terraform.tfvars`, `*.tfstate*`, and `group_vars/secrets.yml` are gitignored. MAC addresses live only in `terraform.tfvars`. Terraform state is local and contains secrets: back it up privately, do not commit it.

## Grafana dashboards (later)

Provisioning is already wired: drop dashboard JSON into `ansible/roles/monitoring/files/dashboards/` and re-run the playbook. Prometheus scrapes argus itself; add the-ark and oracle to `prometheus_scrape_targets` in `ansible/group_vars/argus.yml` once their exporters exist.
