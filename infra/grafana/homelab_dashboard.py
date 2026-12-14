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


def stat(title, grid, targets, color_mode="value", text_mode="auto", graph=False, text_size=None, title_size=None, **kw):
    opts = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": color_mode, "graphMode": "area" if graph else "none", "textMode": text_mode,
            "justifyMode": "center", "orientation": "auto", "wideLayout": True, "showPercentChange": False}
    if text_size:
        opts["text"] = {"valueSize": text_size, **({"titleSize": title_size} if title_size else {})}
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


CPU = '100 * (1 - avg by (host) (rate(node_cpu_seconds_total{mode="idle"}[10s])))'
RAM = "100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)"
# Main data disk per host: / on oracle and argus, the array (/mnt/user) on the-ark (its / is RAM).
DISK = ('max by (host) (100 * (1 - node_filesystem_avail_bytes{mountpoint=~"/|/mnt/user"}'
        ' / node_filesystem_size_bytes{mountpoint=~"/|/mnt/user"}))')
# UniFi gear (unpoller) joins the Servers table as extra rows: its device "name" becomes "host".
def UNIFI(expr):
    return f'max by (host) (label_replace({expr}, "host", "$1", "name", "(.+)"))'

# (`or on (name)`: a plain `or` keeps unpoller's series too, and `max by (host)` would then show the larger of the two.)
# UniFi device health straight from each device over SNMP (job snmp-devices, 5 s; its `name` label = the UniFi device name),
# with unpoller (controller data, ~20 s old) as the fallback. CPU: live tick rates (UDM, switch) else hrProcessorLoad (APs, a
# 1 min average). RAM excludes buffers and page cache (what is really in use). Uptime stays on unpoller: sysUpTime on the UDM is
# the SNMP daemon's, which restarts whenever SNMP settings change.
_T = lambda n: f'sum by (name) (rate({n}{{job="snmp-devices"}}[20s]))'
_CPU_TOTAL = ' + '.join(_T(n) for n in ("ssCpuRawUser", "ssCpuRawNice", "ssCpuRawSystem", "ssCpuRawIdle", "ssCpuRawWait", "ssCpuRawSoftIRQ"))
SNMP_CPU = f'(100 * (1 - {_T("ssCpuRawIdle")} / ({_CPU_TOTAL})) or avg by (name) (hrProcessorLoad{{job="snmp-devices"}}))'
SNMP_RAM = '(100 * (1 - sum by (name) (memAvailReal + memBuffer + memCached) / sum by (name) (memTotalReal)))'
SNMP_TEMP = '(max by (name) (lmTempSensorsValue{lmTempSensorsDevice="temp-CPU"}) / 1000)'
SNMP_LOAD5 = '(sum by (name) (laLoadInt{laIndex="2"}) / 100)'

# WAN throughput: live interface counters from the UDM over SNMP (snmp job, 2 s) first; unpoller's rate (the UniFi
# controller refreshes it only every ~20 s) is the fallback if the SNMP series is ever missing. The WAN interface is not
# hardcoded: unpoller labels its WAN series with `port` (eth8 on this UDM Pro), which is matched to SNMP's `ifDescr`.
def _wan(oct_, m):
    ports = f'label_replace(unpoller_device_wan_{m}_rate_bytes, "ifDescr", "$1", "port", "(.*)")'
    return f'sum(rate({oct_}[10s]) and on (ifDescr) {ports}) * 8 or sum(unpoller_device_wan_{m}_rate_bytes) * 8'
WAN_DOWN = _wan("ifHCInOctets", "receive")
WAN_UP = _wan("ifHCOutOctets", "transmit")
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
    stat("Download", (8, y, 4, 3), [target(WAN_DOWN)],
         unit="bps", thresholds=steps(BLUE), graph=True),
    stat("Upload", (12, y, 4, 3), [target(WAN_UP)],
         unit="bps", thresholds=steps(BLUE), graph=True),
    stat("Clients", (16, y, 4, 3), [target('sum(unpoller_site_users{subsystem=~"lan|wlan"})')],
         thresholds=steps(BLUE), decimals=0),
    # Shows ALL UP, or one red tile per web service that is down (the extra series only exists when nothing is down).
    stat("Health", (20, y, 4, 3), [target(
        '(probe_success{job="http"} == 0) or on() label_replace(vector(1), "name", "ALL UP", "", "")', "{{name}}", instant=True)],
         mappings=[{"type": "value", "options": {"0": {"color": RED, "index": 0}, "1": {"color": GREEN, "index": 1}}}],
         color_mode="background", text_mode="name", thresholds=steps(RED, 1, GREEN), text_size=22),
]

# --- Row 2: servers table (h=6) ---
y += 3
server_targets = [
    target('max by (host) (up{job="node"}) or ' + UNIFI("unpoller_device_uptime_seconds > bool 0"), ref="A", instant=True, fmt="table"),
    target(f"{CPU} or " + UNIFI(SNMP_CPU + " or on (name) 100 * unpoller_device_cpu_utilization_ratio"), ref="B", instant=True, fmt="table"),
    target(f"max by (host) ({RAM}) or " + UNIFI(SNMP_RAM + " or on (name) 100 * unpoller_device_memory_utilization_ratio"), ref="C", instant=True, fmt="table"),
    target(DISK, ref="D", instant=True, fmt="table"),
    target(f"{TEMP} or " + UNIFI(SNMP_TEMP + ' or on (name) unpoller_device_temperature_celsius{temp_type="cpu"}'), ref="E", instant=True, fmt="table"),
    target("max by (host) (node_load5) or " + UNIFI(SNMP_LOAD5 + " or on (name) unpoller_device_load_average_5"), ref="F", instant=True, fmt="table"),
    target("max by (host) (time() - node_boot_time_seconds) or " + UNIFI("unpoller_device_uptime_seconds"), ref="G", instant=True, fmt="table"),
]
pct_gauge = {"type": "gauge", "mode": "lcd", "valueDisplayMode": "text"}
servers = panel(
    "table", "Servers & network gear", (0, y, 24, 9), server_targets,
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
                mappings=[{"type": "special", "options": {"match": "null", "result": {"text": "-", "color": GREY}}}],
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

# --- Row 3: history (h=7) ---
y += 9
panels += [
    timeseries("CPU", (0, y, 12, 5),
               [target('100 * (1 - avg by (host) (rate(node_cpu_seconds_total{mode="idle"}[$__rate_interval])))'
                       ' or ' + UNIFI(SNMP_CPU + " or on (name) 100 * unpoller_device_cpu_utilization_ratio"), "{{host}}")],
               unit="percent", max=100),
    timeseries("Internet traffic", (12, y, 12, 5),
               [target(WAN_DOWN, "down", "A"),
                target(WAN_UP, "up", "B")], unit="bps"),
]

# --- Row 4: the-ark storage (+ cache temp) and busiest containers (h=5) ---
y += 5
panels += [
    bargauge("the-ark storage", (0, y, 12, 4), [
        target('label_replace(label_replace(label_replace(100 * (1 - node_filesystem_avail_bytes{host="the-ark",'
               ' mountpoint=~"/mnt/user|/mnt/cache|/boot"} / node_filesystem_size_bytes),'
               ' "disk", "Array", "mountpoint", "/mnt/user"), "disk", "Cache", "mountpoint", "/mnt/cache"),'
               ' "disk", "Flash", "mountpoint", "/boot")', "{{disk}}", "A"),
        # Only the cache NVMe reports a temperature; the array disks have no exporter.
        target('node_hwmon_temp_celsius{host="the-ark", chip="nvme_nvme0"}', "Cache temp", "B"),
    ], unit="percent", thresholds=steps(GREEN, 80, YELLOW, 90, RED), min=0, max=100, decimals=0,
        overrides=[by_ref("B", unit="celsius", max=80, thresholds=steps(GREEN, 55, YELLOW, 70, RED))]),
    bargauge("Busiest containers", (12, y, 12, 4), [target(
        'topk(5, sum by (name) (rate(container_cpu_usage_seconds_total{host="the-ark", name!=""}[10s])) * 100)',
        "{{name}}", instant=True)], unit="percent", thresholds=steps(BLUE, 100, YELLOW, 300, RED),
        decimals=0, min=0),
]

# --- Row 5: the-ark GPU (half width) beside the DNS tiles (h=3) ---
y += 4
panels.append(stat("the-ark GPU", (0, y, 12, 3), [
    target("nvidia_smi_utilization_gpu_ratio * 100", "Load", "A"),
    target("100 * nvidia_smi_memory_used_bytes / nvidia_smi_memory_total_bytes", "VRAM", "C"),
    target("nvidia_smi_temperature_gpu", "Temp", "B"),
    target("nvidia_smi_power_draw_watts", "Power", "D"),
], text_mode="value_and_name", text_size=22, title_size=14, overrides=[
    by_ref("A", unit="percent", decimals=0, thresholds=steps(GREEN, 80, YELLOW, 95, RED)),
    by_ref("B", unit="celsius", decimals=0, thresholds=steps(GREEN, 75, YELLOW, 85, RED)),
    by_ref("C", unit="percent", decimals=0, thresholds=steps(GREEN, 85, YELLOW, 95, RED)),
    by_ref("D", unit="watt", decimals=0, thresholds=steps(BLUE)),
]))

panels += [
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
# --- Row 6: Wi-Fi health (h=3) ---
y += 3
SAT = 'unpoller_client_satisfaction_ratio{ap_name!=""}'
panels += [
    stat("Wi-Fi clients per AP", (0, y, 6, 3), [target(
        'sum by (name) (unpoller_device_stations) and on (name) unpoller_device_cpu_utilization_ratio{type="uap"}',
        "{{name}}")], text_mode="value_and_name", thresholds=steps(BLUE), decimals=0),
    stat("Busiest client", (6, y, 6, 3), [target(
        "topk(1, sum by (name) (unpoller_client_receive_rate_bytes + unpoller_client_transmit_rate_bytes)) * 8",
        "{{name}}", instant=True)], unit="bps", text_mode="value_and_name", thresholds=steps(BLUE)),
    stat("Wi-Fi quality", (12, y, 6, 3), [target(f"100 * avg({SAT})")],
         unit="percent", decimals=0, thresholds=steps(RED, 80, YELLOW, 90, GREEN), graph=True),
    # RSSI here is dB above the noise floor; below ~20 dB is a flaky link.
    stat("Weakest client signal", (18, y, 6, 3), [target('min(unpoller_client_rssi_db{ap_name!=""})')],
         unit="dB", decimals=0, thresholds=steps(RED, 15, YELLOW, 25, GREEN)),
]
y += 3

# Pure-black theme + no "Powered by Grafana" footer. Grafana has no setting for either, so an invisible
# full-width text panel on the last row carries the CSS (needs GF_PANELS_DISABLE_SANITIZE_HTML in the ops compose).
BLACK_CSS = (
    'html,body,#reactRoot,main,[class*="canvas-content"],[class*="page-scrollbar"],section,'
    '[data-testid^="data-testid Panel"]{background:#000!important}'
    'section:has(style){opacity:0!important}'
    'section,[data-testid^="data-testid Panel"]{border-color:#1c1c1c!important}'
    'div:has(> a[href*="grafana.com"]){display:none!important}'
    # Table grid (react-data-grid) and the top controls strip have their own grey backgrounds.
    '[class*="rdg"],[class*="dashboard-controls"]{background:#000!important}'
    '.rdg{--rdg-background-color:#000;--rdg-header-background-color:#000}'
)
panels.append({"id": next(_ids), "type": "text", "title": "", "transparent": True,
               "gridPos": {"x": 0, "y": y, "w": 24, "h": 1},
               "options": {"mode": "html", "content": f"<style>{BLACK_CSS}</style>"}})

dashboard = {
    "uid": "homelab", "title": "Homelab", "tags": ["homelab", "argus"], "timezone": "browser",
    "editable": False, "graphTooltip": 1, "refresh": "2s", "schemaVersion": 41, "version": 1,
    "time": {"from": "now-6h", "to": "now"}, "timepicker": {"refresh_intervals": ["1s", "2s", "5s", "10s", "30s", "1m", "5m"]},
    "templating": {"list": []}, "annotations": {"list": []}, "links": [], "panels": panels,
}

OUT.write_text(json.dumps(dashboard, indent=2) + "\n")
print(f"wrote {OUT} ({len(panels)} panels)")
