"""Usage dashboard: Claude subscription limits + OpenRouter credits. Stdlib only, read-only."""
import json, os, time, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# One entry per Claude login, "label=dir,label=dir"; each dir is a read-only mount of a Claude config directory.
ACCOUNTS = [a.split("=", 1) for a in os.environ.get("CLAUDE_ACCOUNTS", "sub1=/claude").split(",") if "=" in a]
OR_KEY = os.environ.get("OPENROUTER_API_KEY", "")
COST = os.environ.get("COST_FILE", "/export/cost.json")
TTL = 60
_cache = {"t": 0, "data": None}
_lock = threading.Lock()
_fx = {"t": 0, "rate": 1.38, "date": "fallback"}


def get(url, headers):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def claude(path):
    try:
        oauth = json.load(open(path + "/.credentials.json"))["claudeAiOauth"]
        if oauth["expiresAt"] / 1000 < time.time():
            return {"error": "OAuth token expired; it refreshes the next time Hermes uses this login."}
        d = get("https://api.anthropic.com/api/oauth/usage", {
            "Authorization": "Bearer " + oauth["accessToken"],
            "anthropic-beta": "oauth-2025-04-20", "User-Agent": "claude-code/2.0.0"})
        names = {"session": "Session (5h)", "weekly_all": "Weekly (all models)",
                 "weekly_sonnet": "Weekly (Sonnet)", "weekly_opus": "Weekly (Opus)"}
        limits = [{"label": names.get(l["kind"], l["kind"].replace("_", " ").title()),
                   "percent": l.get("percent_precise", l.get("percent")), "resets_at": l.get("resets_at")}
                  for l in d.get("limits") or [] if l.get("percent") is not None]
        if not limits:
            for k, lbl in (("five_hour", "Session (5h)"), ("seven_day", "Weekly (all models)")):
                if d.get(k):
                    limits.append({"label": lbl, "percent": d[k]["utilization"], "resets_at": d[k]["resets_at"]})
        return {"plan": oauth.get("subscriptionType"), "limits": limits}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def claude_all():
    return [{"name": n, **claude(p)} for n, p in ACCOUNTS]


def openrouter():
    if not OR_KEY:
        return {"error": "OPENROUTER_API_KEY not set"}
    h = {"Authorization": "Bearer " + OR_KEY}
    out = {}
    try:  # account-wide; OpenRouter may require a management key for this
        c = get("https://openrouter.ai/api/v1/credits", h)["data"]
        out["account"] = {"total": c["total_credits"], "used": c["total_usage"],
                          "left": c["total_credits"] - c["total_usage"]}
    except Exception:
        pass
    try:  # this key
        k = get("https://openrouter.ai/api/v1/key", h)["data"]
        out["key"] = {"label": k.get("label"), "used": k.get("usage"), "limit": k.get("limit"),
                      "left": k.get("limit_remaining"), "daily": k.get("usage_daily"),
                      "weekly": k.get("usage_weekly"), "monthly": k.get("usage_monthly")}
    except Exception as e:
        if "account" not in out:
            out["error"] = f"{type(e).__name__}: {e}"
    return out


def cost():
    try:  # written every 10 min by Hermes cron (scripts/usage-export.py) from its state.db
        return json.load(open(COST))
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def fx():
    """USD->CAD, cached 12h; falls back to the last good rate (or a rough default)."""
    if time.time() - _fx["t"] > 43200:
        try:
            r = get("https://api.frankfurter.app/latest?from=USD&to=CAD", {"User-Agent": "usage-dashboard"})
            _fx.update(rate=r["rates"]["CAD"], date=r["date"], t=time.time())
        except Exception:
            _fx["t"] = time.time() - 43200 + 600  # retry in 10 min
    return {"rate": _fx["rate"], "date": _fx["date"]}


def snapshot():
    with _lock:
        if time.time() - _cache["t"] > TTL or not _cache["data"]:
            _cache["data"] = {"claudes": claude_all(), "openrouter": openrouter(), "cost": cost(), "fx": fx(), "fetched": time.time()}
            _cache["t"] = time.time()
        return _cache["data"]


HTML = r"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Usage</title><style>
:root{--bg:#09090b;--border:#27272a;--muted:#a1a1aa;--fg:#fafafa;--track:#27272a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
-webkit-font-smoothing:antialiased}main{max-width:640px;margin:0 auto;padding:48px 20px}
h1{font-size:24px;font-weight:600;letter-spacing:-.02em;margin:0 0 4px}.sub{color:var(--muted);margin:0 0 28px}
.card{border:1px solid var(--border);border-radius:12px;padding:24px;margin-bottom:16px}
.card h2{font-size:15px;font-weight:600;margin:0 0 2px;display:flex;justify-content:space-between;align-items:center}
.badge{font-size:12px;font-weight:500;border:1px solid var(--border);border-radius:999px;padding:1px 10px;color:var(--muted)}
.desc{color:var(--muted);font-size:13px;margin:0 0 18px}.row{margin-bottom:16px}.row:last-child{margin-bottom:0}
.top{display:flex;justify-content:space-between;margin-bottom:6px}.m{color:var(--muted);font-size:13px}
.bar{height:8px;background:var(--track);border-radius:999px;overflow:hidden}.fill{height:100%;background:var(--fg);border-radius:999px;transition:width .4s}
.fill.warn{background:#f59e0b}.fill.crit{background:#ef4444}.big{font-size:30px;font-weight:600;letter-spacing:-.02em}
.err{color:#f87171;font-size:13px}.foot{color:var(--muted);font-size:12px;text-align:center;margin-top:20px}
</style><main><h1>Usage</h1><p class=sub>Claude limits and OpenRouter credits · CAD</p><div id=app></div><p class=foot id=foot></p></main>
<script>
let FX=1;const $=s=>document.querySelector(s),usd=n=>n==null?'—':'C$'+(Number(n)*FX).toFixed(2);
const rel=iso=>{if(!iso)return'';let s=(new Date(iso)-Date.now())/1000;if(s<=0)return'resetting';
let d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);return'resets in '+(d?d+'d ':'')+(h?h+'h ':'')+(!d?m+'m':'')};
const bar=p=>`<div class=bar><div class="fill ${p>=90?'crit':p>=75?'warn':''}" style="width:${Math.min(100,p)}%"></div></div>`;
function row(l,r,p,sub){return`<div class=row><div class=top><span>${l}</span><span class=m>${r}</span></div>${bar(p)}${sub?`<div class=m style="margin-top:6px">${sub}</div>`:''}</div>`}
async function load(){const d=await (await fetch('api/usage')).json();FX=d.fx.rate;const o=d.openrouter,k2=d.cost;let h='';
for(const c of d.claudes){h+=`<section class=card><h2>Claude · ${c.name}<span class=badge>${c.plan||'—'}</span></h2><p class=desc>Subscription usage limits</p>`;
h+=c.error?`<div class=err>${c.error}</div>`:c.limits.map(l=>row(l.label,Math.round(l.percent)+'% used',l.percent,rel(l.resets_at))).join('');h+='</section>'}
h+=`<section class=card><h2>Claude API-equivalent cost</h2><p class=desc>All Claude logins combined, priced at list API rates (estimate, excludes OpenRouter)</p>`;
if(!k2||k2.error)h+=`<div class=err>${k2?k2.error:'no data'}</div>`;else{const s=k2.routes.subscription,w=s?s.windows:{};
h+=`<div class=big>${usd(w.week)}</div><div class=m style="margin-bottom:12px">last 7 days · what your Claude subscription usage would cost on the API</div>`+
`<div class=m>Today ${usd(w.today)} · 30 days ${usd(w.month)} · All time ${usd(w.all)}</div>`;
if(s){const t=Object.values(s.models).reduce((a,m)=>a+m.cost,0)||1;h+='<div style="height:16px"></div>'+Object.entries(s.models).sort((a,b)=>b[1].cost-a[1].cost).map(([n,m])=>row(n,`${usd(m.cost)} · ${m.calls} calls`,m.cost/t*100)).join('')}
h+=`<div class=m style="margin-top:6px">Updated ${new Date(k2.generated*1000).toLocaleTimeString()}</div>`}
h+='</section>';
h+=`<section class=card><h2>OpenRouter</h2><p class=desc>Credits</p>`;
if(o.error)h+=`<div class=err>${o.error}</div>`;
if(o.account){const a=o.account;h+=`<div class=big>${usd(a.left)}</div><div class=m style="margin-bottom:12px">left of ${usd(a.total)} purchased</div>`+row('Account used',usd(a.used),a.total?a.used/a.total*100:0)}
if(o.key){const k=o.key;h+=(o.account?'<div style="height:16px"></div>':'');
if(k.limit!=null)h+=(o.account?'':`<div class=big>${usd(k.left)}</div><div class=m style="margin-bottom:12px">left on this key</div>`)+row('Key limit',`${usd(k.used)} / ${usd(k.limit)}`,k.used/k.limit*100);
else h+=(o.account?'':`<div class=big>${usd(k.used)}</div><div class=m style="margin-bottom:12px">used by this key (no limit set)</div>`);
h+=`<div class=m style="margin-top:12px">Today ${usd(k.daily)} · Week ${usd(k.weekly)} · Month ${usd(k.monthly)}</div>`}
h+='</section>';$('#app').innerHTML=h;$('#foot').textContent='Updated '+new Date(d.fetched*1000).toLocaleTimeString()+' · USD→CAD '+FX.toFixed(4)+' ('+d.fx.date+')'}
load().catch(e=>$('#app').textContent=e);setInterval(()=>load().catch(()=>{}),60000);
</script></html>"""


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/usage"):
            body, ctype = json.dumps(snapshot()).encode(), "application/json"
        elif self.path in ("/", "/index.html"):
            body, ctype = HTML.encode(), "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), H).serve_forever()
