#!/usr/bin/env python3
"""Builds the Grafana "Homelab" dashboard shown on argus's screen (left half, ~960x1080).

Edit this file, then run:  python3 infra/grafana/homelab_dashboard.py
It writes stacks/ops/monitoring/grafana/dashboards/homelab.json. Push to main: Komodo pulls it and
Grafana (ops stack on the-ark) picks it up within 10 s. Stdlib only. Metric sources are listed in infra/README.md.
"""
import json
import pathlib

OUT = pathlib.Path(__file__).resolve().parents[2] / "stacks/ops/monitoring/grafana/dashboards/homelab.json"
DS = {"type": "prometheus", "uid": "prometheus"}
GREEN, YELLOW, ORANGE, RED, BLUE, GREY = "green", "yellow", "orange", "red", "blue", "#5a5f69"

_ids = iter(range(1, 1000))


def target(expr, legend="", ref="A", instant=False, fmt="time_series"):
    return {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref,
            "instant": instant, "range": not instant, "format": fmt}


def steps(*pairs):
    """steps(GREEN, 70, YELLOW, 90, RED) -> threshold steps."""
    out = [{"color": pairs[0], "value": None}]
    for i in range(1, len(pairs), 2):
        out.append({"color": pairs[i + 1], "value": pairs[i]})
    return {"mode": "absolute", "steps": out}


UPDOWN = [{"type": "value", "options": {
    "0": {"text": "DOWN", "color": RED, "index": 0},
    "1": {"text": "UP", "color": GREEN, "index": 1}}}]


def panel(kind, title, grid, targets, unit=None, thresholds=None, mappings=None, decimals=None,
          options=None, overrides=None, custom=None, **field):
    defaults = {"color": {"mode": "thresholds"}, "thresholds": thresholds or steps(GREEN)}
    if unit:
        defaults["unit"] = unit
    if mappings:
        defaults["mappings"] = mappings
    if decimals is not None:
        defaults["decimals"] = decimals
    if custom:
        defaults["custom"] = custom
    defaults.update(field)
    x, y, w, h = grid
    return {"id": next(_ids), "type": kind, "title": title, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
            "fieldConfig": {"defaults": defaults, "overrides": overrides or []},
            "options": options or {}}


def stat(title, grid, targets, color_mode="value", text_mode="auto", graph=False, text_size=None, **kw):
    opts = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": color_mode, "graphMode": "area" if graph else "none", "textMode": text_mode,
            "justifyMode": "center", "orientation": "auto", "wideLayout": True, "showPercentChange": False}
    if text_size:
        opts["text"] = {"valueSize": text_size}
    return panel("stat", title, grid, targets, options=opts, **kw)


def timeseries(title, grid, targets, unit, **kw):
    custom = {"drawStyle": "line", "lineWidth": 1, "fillOpacity": 12, "gradientMode": "opacity",
              "showPoints": "never", "spanNulls": True, "axisSoftMin": 0}
    opts = {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
            "tooltip": {"mode": "multi", "sort": "desc"}}
    p = panel("timeseries", title, grid, targets, unit=unit, custom=custom, options=opts, **kw)
    p["fieldConfig"]["defaults"]["color"] = {"mode": "palette-classic"}
    return p


def bargauge(title, grid, targets, unit, thresholds, **kw):
    opts = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "orientation": "horizontal", "displayMode": "lcd", "showUnfilled": True,
            "valueMode": "color", "namePlacement": "left", "sizing": "auto", "minVizHeight": 10}
    return panel("bargauge", title, grid, targets, unit=unit, thresholds=thresholds, options=opts, **kw)


def by_ref(ref, **props):
    return {"matcher": {"id": "byFrameRefID", "options": ref},
            "properties": [{"id": k, "value": v} for k, v in props.items()]}


def by_name(name, **props):
    return {"matcher": {"id": "byName", "options": name},
            "properties": [{"id": k, "value": v} for k, v in props.items()]}


CPU = '100 * (1 - avg by (host) (rate(node_cpu_seconds_total{mode="idle"}[2m])))'
RAM = "100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)"
# Main data disk per host: / on oracle and argus, the array (/mnt/user) on the-ark (its / is RAM).
DISK = ('max by (host) (100 * (1 - node_filesystem_avail_bytes{mountpoint=~"/|/mnt/user"}'
        ' / node_filesystem_size_bytes{mountpoint=~"/|/mnt/user"}))')
TEMP = 'max by (host) (node_hwmon_temp_celsius{chip=~"platform_coretemp.*"})'

panels = []

# --- Row 1: internet and network at a glance (h=3) ---
y = 0
panels += [
    stat("Internet", (0, y, 4, 3), [target('max(probe_success{job="ping", name=~"Cloudflare|Google"})')],
         mappings=UPDOWN, color_mode="background", thresholds=steps(RED, 1, GREEN)),
    stat("Ping 1.1.1.1", (4, y, 4, 3),
         [target('probe_icmp_duration_seconds{job="ping", name="Cloudflare", phase="rtt"} * 1000')],
         unit="ms", decimals=1, thresholds=steps(GREEN, 30, YELLOW, 80, RED), graph=True),
    stat("Download", (8, y, 4, 3), [target("sum(unpoller_device_wan_receive_rate_bytes) * 8")],
         unit="bps", thresholds=steps(BLUE), graph=True),
    stat("Upload", (12, y, 4, 3), [target("sum(unpoller_device_wan_transmit_rate_bytes) * 8")],
         unit="bps", thresholds=steps(BLUE), graph=True),
    stat("Clients", (16, y, 4, 3), [target('sum(unpoller_site_users{subsystem=~"lan|wlan"})')],
         thresholds=steps(BLUE), decimals=0),
    stat("DNS / min", (20, y, 4, 3), [target("sum(rate(technitium_queries_total[5m])) * 60")],
         unit="short", decimals=0, thresholds=steps(BLUE), graph=True),
]

# --- Row 2: servers table (h=6) ---
y += 3
server_targets = [
    target('max by (host) (up{job="node"})', ref="A", instant=True, fmt="table"),
    target(CPU, ref="B", instant=True, fmt="table"),
    target(f"max by (host) ({RAM})", ref="C", instant=True, fmt="table"),
    target(DISK, ref="D", instant=True, fmt="table"),
    target(TEMP, ref="E", instant=True, fmt="table"),
    target("max by (host) (node_load5)", ref="F", instant=True, fmt="table"),
    target("max by (host) (time() - node_boot_time_seconds)", ref="G", instant=True, fmt="table"),
]
pct_gauge = {"type": "gauge", "mode": "lcd", "valueDisplayMode": "text"}
servers = panel(
    "table", "Servers", (0, y, 24, 6), server_targets,
    custom={"align": "center", "cellOptions": {"type": "auto"}, "inspect": False},
    options={"showHeader": True, "cellHeight": "sm", "footer": {"show": False},
             "sortBy": [{"displayName": "Host", "desc": False}]},
    overrides=[
        by_name("Host", **{"custom.align": "left", "custom.width": 110}),
        by_name("Status", mappings=UPDOWN, **{"custom.cellOptions": {"type": "color-background"},
                                               "custom.width": 80}),
        by_name("CPU", unit="percent", decimals=0, max=100, min=0,
                thresholds=steps(GREEN, 70, YELLOW, 90, RED), **{"custom.cellOptions": pct_gauge}),
        by_name("RAM", unit="percent", decimals=0, max=100, min=0,
                thresholds=steps(GREEN, 80, YELLOW, 92, RED), **{"custom.cellOptions": pct_gauge}),
        by_name("Disk", unit="percent", decimals=0, max=100, min=0,
                thresholds=steps(GREEN, 80, YELLOW, 90, RED), **{"custom.cellOptions": pct_gauge}),
        by_name("Temp", unit="celsius", decimals=0, thresholds=steps(GREEN, 70, YELLOW, 85, RED),
                **{"custom.cellOptions": {"type": "color-text"}, "custom.width": 80}),
        by_name("Load", decimals=2, **{"custom.width": 70}),
        by_name("Uptime", unit="dtdurations", decimals=0, **{"custom.width": 110}),
    ],
)
servers["transformations"] = [
    {"id": "merge", "options": {}},
    {"id": "organize", "options": {
        "excludeByName": {"Time": True},
        "indexByName": {"host": 0, "Value #A": 1, "Value #B": 2, "Value #C": 3, "Value #D": 4,
                        "Value #E": 5, "Value #F": 6, "Value #G": 7},
        "renameByName": {"host": "Host", "Value #A": "Status", "Value #B": "CPU", "Value #C": "RAM",
                         "Value #D": "Disk", "Value #E": "Temp", "Value #F": "Load", "Value #G": "Uptime"}}},
]
panels.append(servers)

# --- Row 3: history (h=4) ---
y += 6
panels += [
    timeseries("CPU", (0, y, 12, 4),
               [target('100 * (1 - avg by (host) (rate(node_cpu_seconds_total{mode="idle"}[$__rate_interval])))',
                       "{{host}}")], unit="percent", max=100),
    timeseries("Internet traffic", (12, y, 12, 4),
               [target("sum(unpoller_device_wan_receive_rate_bytes) * 8", "down", "A"),
                target("sum(unpoller_device_wan_transmit_rate_bytes) * 8", "up", "B")], unit="bps"),
]

# --- Row 4: the-ark detail (h=5) ---
y += 4
gpu = stat("the-ark GPU", (8, y, 8, 5), [
    target("nvidia_smi_utilization_gpu_ratio * 100", "Load", "A"),
    target("nvidia_smi_temperature_gpu", "Temp", "B"),
    target("100 * nvidia_smi_memory_used_bytes / nvidia_smi_memory_total_bytes", "VRAM", "C"),
    target("nvidia_smi_power_draw_watts", "Power", "D"),
], text_mode="value_and_name", overrides=[
    by_ref("A", unit="percent", decimals=0, thresholds=steps(GREEN, 80, YELLOW, 95, RED)),
    by_ref("B", unit="celsius", decimals=0, thresholds=steps(GREEN, 75, YELLOW, 85, RED)),
    by_ref("C", unit="percent", decimals=0, thresholds=steps(GREEN, 85, YELLOW, 95, RED)),
    by_ref("D", unit="watt", decimals=0, thresholds=steps(BLUE)),
])
panels += [
    bargauge("the-ark storage", (0, y, 8, 5), [target(
        'label_replace(label_replace(label_replace(100 * (1 - node_filesystem_avail_bytes{host="the-ark",'
        ' mountpoint=~"/mnt/user|/mnt/cache|/boot"} / node_filesystem_size_bytes),'
        ' "disk", "Array", "mountpoint", "/mnt/user"), "disk", "Cache", "mountpoint", "/mnt/cache"),'
        ' "disk", "Flash", "mountpoint", "/boot")', "{{disk}}")],
        unit="percent", thresholds=steps(GREEN, 80, YELLOW, 90, RED), min=0, max=100, decimals=0),
    gpu,
    bargauge("Busiest containers", (16, y, 8, 5), [target(
        'topk(5, sum by (name) (rate(container_cpu_usage_seconds_total{host="the-ark", name!=""}[2m])) * 100)',
        "{{name}}", instant=True)], unit="percent", thresholds=steps(BLUE, 100, YELLOW, 300, RED),
        decimals=0, min=0),
]

# --- Row 5: network gear + DNS (h=3) ---
y += 5
panels += [
    stat("UniFi", (0, y, 12, 3), [target("unpoller_device_uptime_seconds > bool 0", "{{name}}")],
         mappings=[{"type": "value", "options": {"0": {"text": "OFFLINE", "color": RED},
                                                 "1": {"text": "ONLINE", "color": GREEN}}}],
         color_mode="background", text_mode="value_and_name", thresholds=steps(RED, 1, GREEN)),
    stat("Cache hit", (12, y, 4, 3), [target(
        "100 * sum(rate(technitium_cached_total[15m])) / sum(rate(technitium_queries_total[15m]))")],
        unit="percent", decimals=0, thresholds=steps(ORANGE, 50, GREEN)),
    # Time for oracle to answer a real query (blackbox dns probe: connect + request phases).
    stat("DNS reply", (16, y, 4, 3), [target('sum(probe_dns_duration_seconds{job="dns"}) * 1000')],
         unit="ms", decimals=1, thresholds=steps(GREEN, 50, YELLOW, 200, RED), graph=True),
    stat("DNS fails", (20, y, 4, 3), [target(
        "100 * sum(rate(technitium_server_failure_total[15m])) / sum(rate(technitium_queries_total[15m]))")],
        unit="percent", decimals=1, thresholds=steps(GREEN, 1, YELLOW, 5, RED)),
]

# --- Row 6: service health as widgets (h=3): one summary tile + a strip with every service ---
y += 3
HTTP = 'probe_success{job="http"}'
MEDIA = "Plex|Sonarr|Radarr|Prowlarr|Bazarr|SABnzbd|Seerr|Tautulli"
panels += [
    stat("Health", (0, y, 4, 3), [target(f"count({HTTP} == 0) or vector(0)")],
         mappings=[{"type": "range", "options": {"from": 0, "to": 0, "result": {"text": "ALL UP", "color": GREEN, "index": 0}}},
                   {"type": "range", "options": {"from": 1, "to": 999, "result": {"text": "DOWN", "color": RED, "index": 1}}}],
         color_mode="background", thresholds=steps(GREEN, 1, RED)),
    stat("Media", (4, y, 11, 3), [target(f'probe_success{{job="http", name=~"{MEDIA}"}}', "{{name}}")], mappings=UPDOWN,
         color_mode="background", text_mode="name", thresholds=steps(RED, 1, GREEN), text_size=13),
    stat("Services", (15, y, 8, 3), [target(f'probe_success{{job="http", name!~"{MEDIA}"}}', "{{name}}")], mappings=UPDOWN,
         color_mode="background", text_mode="name", thresholds=steps(RED, 1, GREEN), text_size=13),
]

# --- Row 7: more at-a-glance numbers (h=3). The last 1-wide panel only carries the CSS below. ---
y += 3
panels += [
    stat("Containers", (0, y, 4, 3), [target('count(container_last_seen{host="the-ark", name!=""})')],
         decimals=0, thresholds=steps(BLUE)),
    stat("Updates", (4, y, 4, 3), [target("sum(apt_upgrades_pending)")],
         decimals=0, thresholds=steps(GREEN, 1, YELLOW, 25, ORANGE)),
    stat("Disk temp", (8, y, 4, 3), [target("max(smartmon_temperature_celsius_raw_value or nvme_temperature_celsius)")],
         unit="celsius", decimals=0, thresholds=steps(GREEN, 45, YELLOW, 55, RED)),
    stat("Wi-Fi", (12, y, 4, 3), [target('sum(unpoller_site_users{subsystem="wlan"})')],
         decimals=0, thresholds=steps(BLUE)),
    stat("Gateway", (16, y, 4, 3), [target('probe_icmp_duration_seconds{job="ping", name="UDM Pro", phase="rtt"} * 1000')],
         unit="ms", decimals=1, thresholds=steps(GREEN, 5, YELLOW, 20, RED), graph=True),
    stat("Reboot", (20, y, 4, 3), [target("sum(node_reboot_required)")],
         mappings=[{"type": "value", "options": {"0": {"text": "NO", "color": GREEN, "index": 0}}}],
         decimals=0, thresholds=steps(GREEN, 1, YELLOW)),
]
y += 3

# Pure-black theme + no "Powered by Grafana" footer. Grafana has no setting for either, so a tiny invisible
# text panel carries the CSS (needs GF_PANELS_DISABLE_SANITIZE_HTML in the ops compose).
BLACK_CSS = (
    'html,body,#reactRoot,main,[class*="canvas-content"],[class*="page-scrollbar"],section,'
    '[data-testid^="data-testid Panel"]{background:#000!important}'
    'section:has(style){visibility:hidden!important}'
    'section,[data-testid^="data-testid Panel"]{border-color:#1c1c1c!important}'
    'div:has(> a[href*="grafana.com"]){display:none!important}'
)
panels.append({"id": next(_ids), "type": "text", "title": "", "transparent": True,
               "gridPos": {"x": 23, "y": y - 6, "w": 1, "h": 3},
               "options": {"mode": "html", "content": f"<style>{BLACK_CSS}</style>"}})

dashboard = {
    "uid": "homelab", "title": "Homelab", "tags": ["homelab", "argus"], "timezone": "browser",
    "editable": False, "graphTooltip": 1, "refresh": "5s", "schemaVersion": 41, "version": 1,
    "time": {"from": "now-6h", "to": "now"}, "timepicker": {"refresh_intervals": ["5s", "10s", "30s", "1m", "5m"]},
    "templating": {"list": []}, "annotations": {"list": []}, "links": [], "panels": panels,
}

OUT.write_text(json.dumps(dashboard, indent=2) + "\n")
print(f"wrote {OUT} ({len(panels)} panels)")
