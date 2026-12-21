import os, re, io, json, html, hmac, time, gzip, math, zlib, struct, shutil, socket
import signal, select, hashlib, zipfile, platform, tempfile, threading, mimetypes
import subprocess, collections, heapq, urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn

CFG_PATH = os.path.expanduser("~/.config/lapcloud.json")
with open(CFG_PATH, "r") as f:
    CFG = json.load(f)

USER = CFG["user"]
PASS = CFG["pass"]
SECRET = CFG["secret"]
PORT = int(CFG.get("port", 8080))
DEFAULT_ROOT = os.path.abspath(os.path.expanduser(CFG.get("root") or "~/LapCloud/shared"))
os.makedirs(DEFAULT_ROOT, exist_ok=True)
TRASH = os.path.join(os.path.dirname(DEFAULT_ROOT), ".trash")
COOKIE_NAME = "lapcloud_session"
SESSION_TTL = 30 * 24 * 3600
CLIP_PATH = os.path.expanduser("~/.config/lapcloud_clip.txt")
THUMB_DIR = os.path.expanduser("~/.cache/lapcloud_thumbs")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".cache", "Trash", "proc", "sys", "dev", "run", ".venv", "venv"}
EXEC_TIMEOUT = 900
VID_EXT = {".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v"}
try:
    import PIL
    HAS_PIL = True
except Exception:
    HAS_PIL = False
HAS_FFMPEG = shutil.which("ffmpeg") is not None
THUMB_SEM = threading.Semaphore(3)
TLS_PORT = int(CFG.get("tls_port", 8443))
TLS_ON = shutil.which("openssl") is not None
TLS_DIR = os.path.expanduser("~/.config/lapcloud_tls")
VENDOR_DIR = os.path.expanduser("~/.local/share/lapcloud/vendor")
VENDOR = {"xterm.js": "https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/lib/xterm.js",
          "xterm.css": "https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/css/xterm.css",
          "addon-fit.js": "https://cdn.jsdelivr.net/npm/@xterm/addon-fit@0.10.0/lib/addon-fit.js"}

_ICON_CACHE = {}
_ICON_LOCK = threading.Lock()

def _png_chunk(tag, data):
    c = struct.pack(">I", len(data)) + tag + data
    return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)

def make_icon(n):
    with _ICON_LOCK:
        if n in _ICON_CACHE:
            return _ICON_CACHE[n]
        aa = 1.6 / n

        def seg(px, py, ax, ay, bx, by):
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
            return math.hypot(px - ax - t * dx, py - ay - t * dy)

        def cov(d, r):
            return max(0.0, min(1.0, (r - d) / aa + 0.5))

        rows = []
        for j in range(n):
            y = (j + 0.5) / n
            row = bytearray([0])
            for i in range(n):
                x = (i + 0.5) / n
                d = math.hypot(x - .5, y - .5)
                g = max(0.0, 1 - d / 0.72) ** 2
                r, gc, b = 8 * g, 44 * g, 100 * g
                if abs(d - .30) < .06:
                    c = cov(abs(d - .30), .02)
                    r += (56 - r) * c; gc += (189 - gc) * c; b += (248 - b) * c
                if .33 < x < .72 and .36 < y < .66:
                    c = max(cov(seg(x, y, .40, .40, .53, .50), .028),
                            cov(seg(x, y, .53, .50, .40, .60), .028),
                            cov(seg(x, y, .58, .61, .68, .61), .028))
                    if c > 0:
                        r += (248 - r) * c; gc += (250 - gc) * c; b += (252 - b) * c
                row += bytes((int(r), int(gc), int(b)))
            rows.append(bytes(row))
        raw = b"".join(rows)
        png = (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
               + _png_chunk(b"IDAT", zlib.compress(raw, 6)) + _png_chunk(b"IEND", b""))
        _ICON_CACHE[n] = png
        return png

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect width="512" height="512" fill="#000"/>
  <path d="M168 336h184c44 0 80-34 80-76 0-39-30-71-68-75-13-53-60-93-116-93-66 0-120 54-120 120 0 4 0 8 1 12-34 9-59 40-59 77 0 44 36 80 80 80z" fill="#0A84FF" fill-opacity="0.22" stroke="#38BDF8" stroke-width="18" stroke-linejoin="round" transform="translate(0 20)"/>
  <path d="M210 270l34 30-34 30M262 330h44" fill="none" stroke="#F8FAFC" stroke-width="18" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""

MANIFEST_JSON = json.dumps({
    "id": "/",
    "name": "LapCloud",
    "short_name": "LapCloud",
    "description": "Personal laptop cloud: files, terminal and system monitor",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "display_override": ["standalone", "minimal-ui"],
    "prefer_related_applications": False,
    "lang": "en",
    "background_color": "#000000",
    "theme_color": "#000000",
    "orientation": "any",
    "categories": ["utilities", "productivity"],
    "icons": [
        {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}
    ],
    "shortcuts": [
        {"name": "Terminal", "url": "/#term", "icons": [{"src": "/icon-192.png", "sizes": "192x192"}]},
        {"name": "System", "url": "/#sys", "icons": [{"src": "/icon-192.png", "sizes": "192x192"}]}
    ]
}).encode()

SW_JS = b"""const V='lapcloud-v1';
const OFF='<meta name=viewport content="width=device-width,initial-scale=1"><body style="background:#000;color:#38BDF8;font:16px monospace;display:grid;place-items:center;height:100vh;margin:0"><div style="text-align:center">LAPTOP OFFLINE<br><br><a style="color:#fff" href="/">retry</a></div></body>';
self.addEventListener('install',e=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==V).map(x=>caches.delete(x)))).then(()=>clients.claim())));
self.addEventListener('fetch',e=>{
  const r=e.request,u=new URL(r.url);
  if(r.method!=='GET'||u.origin!==location.origin)return;
  if(u.pathname.startsWith('/vendor/')||u.pathname.startsWith('/icon')){
    e.respondWith(caches.open(V).then(c=>c.match(r).then(h=>h||fetch(r).then(x=>{if(x.ok)c.put(r,x.clone());return x}))));return;
  }
  if(r.mode==='navigate')e.respondWith(fetch(r).catch(()=>new Response(OFF,{headers:{'Content-Type':'text/html'}})));
});"""

LOGIN_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<meta name="theme-color" content="#000000">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="/manifest.json">
<link rel="apple-touch-icon" href="/icon-180.png">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<title>LapCloud</title>
<style>
  *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
  html,body{overscroll-behavior:none}
  body{margin:0;min-height:100dvh;background:#000;color:#F8FAFC;font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","Segoe UI",Roboto,sans-serif;display:flex;align-items:center;justify-content:center;padding:20px;-webkit-font-smoothing:antialiased}
  body::before{content:"";position:fixed;inset:0;background:radial-gradient(60% 40% at 50% 0,rgba(10,132,255,.22),transparent 70%);pointer-events:none}
  .card{position:relative;width:100%;max-width:360px;background:#0d1117;border:1px solid rgba(255,255,255,.1);border-radius:28px;padding:26px 22px;animation:pop .35s cubic-bezier(.2,.8,.2,1) both}
  @keyframes pop{from{opacity:0;transform:translateY(16px) scale(.97)}to{opacity:1;transform:none}}
  .logo{width:46px;height:46px;border-radius:14px;background:rgba(10,132,255,.16);border:1px solid rgba(56,189,248,.35);display:flex;align-items:center;justify-content:center;color:#38BDF8;margin-bottom:14px}
  .logo svg{width:24px;height:24px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
  h1{margin:0 0 4px;font-size:26px;font-weight:800;letter-spacing:-.03em}
  p{margin:0 0 20px;color:#8a94a6;font-size:13.5px;min-height:20px}
  .typed::after{content:"";display:inline-block;width:7px;height:14px;margin-left:2px;vertical-align:-2px;background:#38BDF8;animation:bl 1s steps(1) infinite}
  @keyframes bl{50%{opacity:0}}
  label{display:block;font-size:11px;font-weight:700;color:#8a94a6;letter-spacing:.06em;margin:0 0 6px 4px}
  input{width:100%;background:#000;border:1px solid rgba(255,255,255,.14);color:#fff;padding:14px;border-radius:15px;font-size:16px;margin-bottom:14px;font-family:inherit;transition:border-color .15s}
  input:focus{outline:none;border-color:#0A84FF}
  button{width:100%;margin-top:4px;background:#0A84FF;color:#fff;border:none;padding:15px;border-radius:16px;font-size:16px;font-weight:600;cursor:pointer;transition:transform .15s cubic-bezier(.2,.8,.2,1)}
  button:active{transform:scale(.97)}
  .err{background:rgba(220,38,38,.16);border:1px solid rgba(248,113,113,.4);color:#FCA5A5;padding:11px 14px;border-radius:14px;font-size:13px;margin-bottom:16px;animation:shake .4s}
  @keyframes shake{20%,60%{transform:translateX(-6px)}40%,80%{transform:translateX(6px)}}
</style>
</head>
<body>
  <div class="card">
    <div class="logo"><svg viewBox="0 0 24 24"><path d="M7 18a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 10.5 3.75 3.75 0 0 1 17.5 18z"/></svg></div>
    <h1>LapCloud</h1>
    <p class="typed" id="typed"></p>
    __ERR__
    <form method="POST" action="/login">
      <label>USERNAME</label>
      <input type="text" name="username" autocomplete="username" autocapitalize="off" required>
      <label>PASSWORD</label>
      <input type="password" name="password" autocomplete="current-password" required>
      <button type="submit">Unlock</button>
    </form>
  <a id="inst" href="/setup" style="display:none;text-align:center;margin-top:14px;color:#38BDF8;font-size:13px;text-decoration:none">Install as app (HTTPS setup)</a>
  <div style="text-align:center;margin-top:18px;color:#64748B;font-size:12px">Developed by Tharindu Liyanage</div>
  </div>
<script>
if(!window.isSecureContext)document.getElementById("inst").style.display="block";
(function(){var t="authenticate to unlock filesystem and terminal",el=document.getElementById("typed"),i=0;(function k(){if(i<=t.length){el.textContent=t.slice(0,i++);setTimeout(k,22)}})()})();
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(function(){});
</script>
</body>
</html>"""

APP_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<meta name="theme-color" content="#000000">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="LapCloud">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="/manifest.json">
<link rel="apple-touch-icon" href="/icon-180.png">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<title>LapCloud</title>
<style>
:root{--bg:#000;--card:#0f1218;--card2:#161a23;--bd:rgba(255,255,255,.08);--ac:10,132,255;--text:#f5f7fa;--muted:#8a94a6;--green:#30d158;--red:#ff453a;--amber:#ff9f0a;--ease:cubic-bezier(.2,.8,.2,1);--sat:env(safe-area-inset-top,0px);--sab:env(safe-area-inset-bottom,0px)}
body[data-theme=green]{--ac:48,209,88}
body[data-theme=violet]{--ac:191,90,242}
body[data-theme=orange]{--ac:255,159,10}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{overscroll-behavior:none}
body{margin:0;background:var(--bg);color:var(--text);overflow-x:hidden;font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased;padding-bottom:calc(88px + var(--sab));-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;touch-action:manipulation}
.sel-text,.t-out,.hit-snip,.ed-area,input,textarea{-webkit-user-select:text;user-select:text;-webkit-touch-callout:default}
button{font-family:inherit;color:inherit}
.i{width:1.2em;height:1.2em;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0;pointer-events:none}
.acc{color:rgb(var(--ac))}

header{position:sticky;top:0;z-index:30;background:#000;border-bottom:1px solid var(--bd);padding:calc(8px + var(--sat)) 12px 8px}
.top-row{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px}
.brand{display:flex;align-items:center;gap:8px;font-weight:800;font-size:18px;letter-spacing:-.03em}
.brand .i{color:rgb(var(--ac));width:22px;height:22px}
.brand-sub{font-size:9px;font-weight:800;letter-spacing:.16em;color:rgb(var(--ac));border:1px solid rgba(var(--ac),.45);padding:2px 5px;border-radius:6px}
.sys-pills{display:flex;gap:6px;align-items:center}
.stat-pill{font-size:11px;font-weight:700;color:rgb(var(--ac));background:rgba(var(--ac),.12);border:1px solid rgba(var(--ac),.28);padding:5px 10px;border-radius:999px;white-space:nowrap;max-width:44vw;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
.ibtn{width:32px;height:32px;border-radius:10px;border:1px solid var(--bd);background:var(--card2);color:#fff;cursor:pointer;display:flex;align-items:center;justify-content:center;transition:transform .15s var(--ease),background .15s}
.ibtn:active{transform:scale(.88);background:#232a38}

.view{display:none;position:relative}
.view.active{display:block;animation:viewIn .2s var(--ease)}
@keyframes viewIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}

.quick-bar{display:flex;gap:6px;margin-bottom:8px;overflow-x:auto;scrollbar-width:none}
.quick-bar::-webkit-scrollbar,.crumbs::-webkit-scrollbar,.term-chips::-webkit-scrollbar,#selTools::-webkit-scrollbar{display:none}
.qbtn{display:inline-flex;align-items:center;gap:6px;background:var(--card2);border:1px solid var(--bd);color:var(--text);padding:7px 12px;border-radius:999px;font-size:12.5px;font-weight:600;cursor:pointer;white-space:nowrap;flex-shrink:0;transition:transform .15s var(--ease),background .15s}
.qbtn .i{width:15px;height:15px}
.qbtn:active{transform:scale(.92);background:#252c3a}
.qbtn.on{background:rgba(var(--ac),.2);border-color:rgba(var(--ac),.55);color:rgb(var(--ac))}
.qbtn.danger{color:#ff8a82;border-color:rgba(255,69,58,.35)}
.search-box{position:relative}
.search-box input{width:100%;background:var(--card2);border:1px solid var(--bd);color:#fff;padding:9px 12px 9px 36px;border-radius:13px;font-size:16px}
.search-box input:focus{outline:none;border-color:rgb(var(--ac))}
.search-box .i{position:absolute;left:12px;top:50%;transform:translateY(-50%);width:16px;height:16px;color:var(--muted)}
#selTools{display:none;align-items:center;gap:6px;overflow-x:auto;scrollbar-width:none}
#selCount{font-weight:800;font-size:15px;margin-right:auto;white-space:nowrap}

.ptr{position:fixed;top:0;left:50%;z-index:28;width:34px;height:34px;border-radius:50%;background:rgb(var(--ac));color:#fff;display:flex;align-items:center;justify-content:center;opacity:0;transform:translate(-50%,-50px);pointer-events:none}
.ptr.spin .i{animation:spin .7s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}

.crumbs{display:flex;align-items:center;gap:4px;padding:10px 14px 2px;overflow-x:auto;scrollbar-width:none}
.crumb{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;color:var(--muted);background:var(--card2);padding:5px 9px;border-radius:9px;cursor:pointer;white-space:nowrap}
.crumb.curr{color:rgb(var(--ac));background:rgba(var(--ac),.14);font-weight:700}
.sep{color:#475569;font-size:12px}

.list{padding:8px 12px;display:flex;flex-direction:column;gap:6px}
.list.push{animation:pushIn .2s var(--ease)}
.list.pop{animation:popIn .2s var(--ease)}
@keyframes pushIn{from{opacity:0;transform:translateX(28px)}to{opacity:1;transform:none}}
@keyframes popIn{from{opacity:0;transform:translateX(-28px)}to{opacity:1;transform:none}}
.swrap{position:relative;border-radius:16px;overflow:hidden;content-visibility:auto;contain-intrinsic-size:auto 62px}
.swact{position:absolute;top:0;right:0;bottom:0;width:150px;display:flex}
.sa{flex:1;border:none;color:#fff;font-size:12.5px;font-weight:700;cursor:pointer}
.sa-ren{background:#0A84FF}.sa-del{background:#ff453a}
.row{position:relative;z-index:1;display:flex;align-items:center;gap:11px;background:var(--card);border:1px solid var(--bd);border-radius:16px;padding:9px 10px;touch-action:pan-y;transition:transform .22s var(--ease),background .12s,border-color .12s}
.row.drag{transition:none}
.row:active{background:var(--card2)}
.swrap.sel .row{background:rgba(var(--ac),.16);border-color:rgba(var(--ac),.6)}
.chk{width:0;height:22px;border-radius:50%;border:2px solid rgba(255,255,255,.3);flex-shrink:0;opacity:0;margin-right:-11px;transition:width .2s var(--ease),opacity .15s,margin .2s var(--ease),background .15s;display:flex;align-items:center;justify-content:center}
.chk::after{content:"";width:5px;height:10px;border:solid #fff;border-width:0 2px 2px 0;transform:rotate(45deg) translate(-1px,-1px);opacity:0}
body.selmode .chk{width:22px;opacity:1;margin-right:0}
.sel .chk{background:rgb(var(--ac));border-color:rgb(var(--ac))}
.sel .chk::after{opacity:1}
.row-main{display:flex;align-items:center;gap:11px;flex:1;min-width:0}
.ico{position:relative;width:46px;height:46px;border-radius:13px;display:flex;align-items:center;justify-content:center;flex-shrink:0;overflow:hidden}
.ico .i{width:22px;height:22px}
.ico .th,.thumb .th{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0;transition:opacity .2s}
.th.ld{opacity:1}
.ic-dir{background:rgba(var(--ac),.16);color:rgb(var(--ac))}
.ic-img{background:rgba(175,82,222,.16);color:#c88af0}
.ic-vid{background:rgba(255,69,58,.16);color:#ff8a82}
.ic-aud{background:rgba(48,209,88,.16);color:#6fe08c}
.ic-arc{background:rgba(255,159,10,.16);color:#ffbb4d}
.ic-code{background:rgba(100,210,255,.14);color:#7dd8ff}
.ic-doc{background:rgba(148,163,184,.14);color:#b5bfcf}
.meta{flex:1;min-width:0}
.fname{font-size:14.5px;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fsub{font-size:11.5px;color:var(--muted);margin-top:2px}
.dots{width:34px;height:34px;border-radius:11px;border:1px solid var(--bd);background:transparent;color:var(--muted);display:flex;align-items:center;justify-content:center;cursor:pointer;flex-shrink:0;transition:transform .15s var(--ease),background .15s}
.dots:active{background:#252c3a;color:#fff;transform:scale(.88)}
.list.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(100px,1fr));gap:8px}
.tile{position:relative;border-radius:16px;background:var(--card);border:1px solid var(--bd);overflow:hidden;cursor:pointer;content-visibility:auto;contain-intrinsic-size:auto 130px;transition:transform .15s var(--ease)}
.tile:active{transform:scale(.95)}
.tile.sel{border-color:rgb(var(--ac));box-shadow:0 0 0 2px rgba(var(--ac),.5)}
.tile .thumb{position:relative;aspect-ratio:1;display:flex;align-items:center;justify-content:center;overflow:hidden}
.tile .thumb .i{width:34px;height:34px}
.tile .tn{padding:6px 8px 8px;font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tile .chk{position:absolute;top:7px;left:7px;margin:0;background:rgba(0,0,0,.6);z-index:2}
body.selmode .tile .chk{width:22px}
.tile .dots{position:absolute;top:5px;right:5px;width:28px;height:28px;background:rgba(0,0,0,.6);border:none;color:#fff;z-index:2}
.tile .dots .i{width:14px;height:14px}
.skel{height:62px;border-radius:16px;background:linear-gradient(100deg,#0f1218 30%,#1a2030 50%,#0f1218 70%);background-size:300% 100%;animation:shim 1.2s linear infinite}
@keyframes shim{to{background-position:-150% 0}}
.empty{text-align:center;color:var(--muted);padding:50px 16px;font-size:14px;grid-column:1/-1}

.search-panel{padding:12px 14px}
.seg-ctrl{position:relative;display:flex;background:var(--card2);border:1px solid var(--bd);border-radius:14px;padding:3px;margin-bottom:10px}
.seg-ind{position:absolute;top:3px;bottom:3px;left:3px;width:calc(50% - 3px);border-radius:11px;background:rgb(var(--ac));transition:transform .25s var(--ease)}
.seg-btn{position:relative;z-index:1;flex:1;border:none;background:transparent;color:var(--muted);padding:9px;font-size:13px;font-weight:700;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:6px;transition:color .15s}
.seg-btn.active{color:#fff}
.deep-form{display:flex;gap:8px;margin-bottom:8px}
.deep-form input{flex:1;background:var(--card2);border:1px solid var(--bd);color:#fff;padding:12px 13px;border-radius:14px;font-size:16px}
.deep-form input:focus{outline:none;border-color:rgb(var(--ac))}
.btn-ac{background:rgb(var(--ac));color:#fff;border:none;padding:0 17px;border-radius:14px;font-weight:700;font-size:14px;cursor:pointer;transition:transform .15s var(--ease)}
.btn-ac:active{transform:scale(.92)}
.scope-row{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:12px;color:var(--muted);margin-bottom:12px}
.scope-row span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-family:ui-monospace,monospace}
.hit-card{display:flex;gap:10px;align-items:center;background:var(--card);border:1px solid var(--bd);border-radius:15px;padding:9px 10px;margin-bottom:7px;cursor:pointer;transition:transform .15s var(--ease)}
.hit-card:active{transform:scale(.98);border-color:rgb(var(--ac))}
.hit-card .ico{width:40px;height:40px}
.hit-body{min-width:0;flex:1}
.hit-path{font-family:ui-monospace,monospace;font-size:12px;color:rgb(var(--ac));word-break:break-all}
.hit-snip{font-family:ui-monospace,monospace;font-size:12px;color:#e2e8f0;background:#000;padding:6px 8px;border-radius:8px;border:1px solid var(--bd);overflow-x:auto;white-space:pre-wrap;word-break:break-all;margin-top:4px}
mark{background:rgba(var(--ac),.4);color:#fff;border-radius:3px;padding:0 2px}

.term-wrap{padding:10px 12px;display:flex;flex-direction:column;height:calc(var(--vh,100dvh) - 132px - var(--sat) - var(--sab))}
.term-chips{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;margin-bottom:8px;flex-shrink:0}
.tchip{background:rgba(var(--ac),.1);border:1px solid rgba(var(--ac),.3);color:rgb(var(--ac));font-family:ui-monospace,monospace;font-size:11.5px;padding:6px 11px;border-radius:999px;white-space:nowrap;cursor:pointer;transition:transform .15s var(--ease)}
.tchip:active{transform:scale(.92)}
.term-screen{flex:1;background:#04060a;border:1px solid rgba(var(--ac),.25);border-radius:18px;padding:12px;overflow-y:auto;-webkit-overflow-scrolling:touch;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;line-height:1.45;color:#e2e8f0}
.t-entry{margin-bottom:12px;border-bottom:1px solid rgba(255,255,255,.05);padding-bottom:8px}
.t-prompt{color:rgb(var(--ac));font-weight:700;margin-bottom:4px;word-break:break-all}
.t-out{white-space:pre-wrap;word-break:break-word;color:#cbd5e1;margin:0;font-family:inherit}
.t-err{color:#fca5a5}
.t-meta{font-size:10.5px;color:#64748b;margin-top:4px}
.t-meta.run::before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--green);margin-right:6px;animation:pulse 1s infinite}
@keyframes pulse{50%{opacity:.25}}
.term-cwd{display:flex;align-items:center;gap:6px;font-family:ui-monospace,monospace;font-size:11px;color:var(--muted);margin-top:7px;padding:0 4px;white-space:nowrap;overflow:hidden;cursor:pointer;flex-shrink:0}
.term-cwd .i{width:13px;height:13px}
.term-bar{display:flex;gap:6px;margin-top:6px;flex-shrink:0}
.term-bar input{flex:1;min-width:0;background:#070a10;border:1px solid rgba(var(--ac),.4);color:rgb(var(--ac));font-family:ui-monospace,monospace;font-size:16px;padding:11px 12px;border-radius:14px}
.term-bar input:focus{outline:none;border-color:rgb(var(--ac))}
.t-btn{background:var(--card2);border:1px solid var(--bd);color:#fff;width:44px;border-radius:14px;display:flex;align-items:center;justify-content:center;cursor:pointer;transition:transform .15s var(--ease)}
.t-btn:active{transform:scale(.88)}
.t-run{background:rgb(var(--ac));border:none;width:48px}
.t-stop{background:var(--red);border:none;display:none}

.sys{padding:12px;display:grid;gap:10px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:20px;padding:14px}
.card h3{margin:0 0 10px;font-size:11px;font-weight:800;letter-spacing:.12em;color:var(--muted);text-transform:uppercase;display:flex;justify-content:space-between;align-items:center}
.gauges{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.gauge{position:relative;text-align:center}
.gauge svg{width:100%;max-width:98px;display:block;margin:0 auto}
.g-bg{fill:none;stroke:rgba(255,255,255,.08);stroke-width:6}
.g-fg{fill:none;stroke:rgb(var(--ac));stroke-width:6;stroke-linecap:round;stroke-dasharray:163.4;stroke-dashoffset:163.4;transform:rotate(-90deg);transform-origin:50% 50%;transition:stroke-dashoffset .5s var(--ease),stroke .3s}
.g-val{position:absolute;top:0;left:0;right:0;height:98px;max-height:100%;display:flex;align-items:center;justify-content:center;font-size:19px;font-weight:800;font-variant-numeric:tabular-nums}
.g-val small{font-size:10px;color:var(--muted);margin-left:1px}
.g-lbl{font-size:11px;font-weight:700;color:var(--muted);margin-top:2px;letter-spacing:.06em}
canvas.spark{width:100%;height:56px;display:block}
.netrow{display:flex;justify-content:space-between;font-size:12px;font-weight:700;margin-bottom:4px;font-variant-numeric:tabular-nums}
.igrid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.ibox{background:var(--card2);border:1px solid var(--bd);border-radius:13px;padding:9px 11px}
.ibox b{display:block;font-size:10px;color:var(--muted);letter-spacing:.1em;font-weight:800;margin-bottom:3px}
.ibox span{font-size:14px;font-weight:700;font-variant-numeric:tabular-nums;word-break:break-all}
.proc{display:flex;align-items:center;gap:8px;padding:7px 0;border-bottom:1px solid rgba(255,255,255,.05);font-size:12.5px}
.proc:last-child{border:none}
.proc .pn{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-family:ui-monospace,monospace}
.proc .pv{font-variant-numeric:tabular-nums;color:rgb(var(--ac));font-weight:700;width:46px;text-align:right}
.proc .px{width:28px;height:28px;border-radius:8px;border:1px solid rgba(255,69,58,.3);background:rgba(255,69,58,.12);color:#ff8a82;cursor:pointer;display:flex;align-items:center;justify-content:center}
.proc .px .i{width:14px;height:14px}
.clip{width:100%;min-height:84px;background:#000;border:1px solid var(--bd);border-radius:13px;color:#e2e8f0;padding:10px;font-family:ui-monospace,monospace;font-size:14px;resize:vertical}
.clip:focus{outline:none;border-color:rgb(var(--ac))}
.btnrow{display:flex;gap:6px;margin-top:8px}
.btnrow .qbtn{flex:1;justify-content:center;padding:10px 6px}

.tab-bar{position:fixed;left:10px;right:10px;bottom:calc(8px + var(--sab));z-index:35;background:#0e1118;border:1px solid rgba(255,255,255,.1);border-radius:24px;padding:5px;box-shadow:0 8px 24px rgba(0,0,0,.7);transition:transform .25s var(--ease),opacity .2s}
body.kb .tab-bar,body.kb .fab,body.kb .fab-menu{transform:translateY(140%);opacity:0;pointer-events:none}
.tabs{position:relative;display:flex}
.tab-ind{position:absolute;top:0;bottom:0;left:0;width:25%;border-radius:19px;background:rgba(var(--ac),.2);border:1px solid rgba(var(--ac),.45);transition:transform .28s var(--ease)}
.tab-item{position:relative;z-index:1;flex:1;display:flex;flex-direction:column;align-items:center;gap:2px;background:transparent;border:none;color:var(--muted);padding:8px 0 6px;font-size:10.5px;font-weight:700;cursor:pointer;transition:color .15s,transform .15s var(--ease)}
.tab-item .i{width:21px;height:21px}
.tab-item:active{transform:scale(.9)}
.tab-item.active{color:rgb(var(--ac))}

.fab{position:fixed;right:16px;bottom:calc(88px + var(--sab));width:54px;height:54px;border-radius:18px;border:none;background:rgb(var(--ac));color:#fff;display:flex;align-items:center;justify-content:center;box-shadow:0 6px 18px rgba(var(--ac),.4);cursor:pointer;z-index:34;transition:transform .25s var(--ease),background .2s,opacity .2s}
.fab .i{width:26px;height:26px;stroke-width:2.2}
.fab:active{transform:scale(.9)}
.fab.open{transform:rotate(45deg);background:#232a38;box-shadow:none}
.fab-menu{position:fixed;right:16px;bottom:calc(152px + var(--sab));display:flex;flex-direction:column;align-items:flex-end;gap:8px;z-index:34;pointer-events:none}
.fab-opt{display:flex;align-items:center;gap:10px;background:#161b26;border:1px solid rgba(255,255,255,.12);color:#fff;padding:11px 15px;border-radius:16px;font-size:13.5px;font-weight:600;cursor:pointer;opacity:0;transform:translateY(16px) scale(.9);transition:transform .22s var(--ease),opacity .15s}
.fab-opt .i{color:rgb(var(--ac))}
.fab-menu.open{pointer-events:auto}
.fab-menu.open .fab-opt{opacity:1;transform:none}
.fab-menu.open .fab-opt:nth-last-child(2){transition-delay:25ms}.fab-menu.open .fab-opt:nth-last-child(3){transition-delay:50ms}.fab-menu.open .fab-opt:nth-last-child(4){transition-delay:75ms}
.fab-opt:active{transform:scale(.95)!important}

.backdrop{position:fixed;inset:0;background:rgba(0,0,0,.72);z-index:50;opacity:0;pointer-events:none;transition:opacity .2s}
.backdrop.show{opacity:1;pointer-events:auto}
.sheet{position:fixed;left:8px;right:8px;bottom:calc(8px + var(--sab));background:#12161f;border:1px solid rgba(255,255,255,.12);border-radius:26px;padding:10px 16px 18px;z-index:60;max-height:86dvh;overflow-y:auto;transform:translateY(115%);transition:transform .3s var(--ease);will-change:transform}
.sheet.show{transform:translateY(0)}
.sheet.dragging{transition:none}
.grab{width:40px;height:5px;border-radius:99px;background:rgba(255,255,255,.25);margin:0 auto 12px}
.stitle{font-size:15px;font-weight:800;color:rgb(var(--ac));margin-bottom:4px;word-break:break-all}
.ssub{font-size:12px;color:var(--muted);margin-bottom:12px}
.sbtn{width:100%;display:flex;align-items:center;gap:12px;background:var(--card2);border:1px solid var(--bd);color:#fff;padding:13px 15px;border-radius:15px;font-size:14.5px;font-weight:600;margin-bottom:7px;text-decoration:none;cursor:pointer;transition:transform .15s var(--ease),background .15s}
.sbtn .i{color:rgb(var(--ac))}
.sbtn:active{transform:scale(.97);background:#252c3a}
.sbtn.danger{color:#ff8a82;background:rgba(255,69,58,.12);border-color:rgba(255,69,58,.28)}
.sbtn.danger .i{color:#ff8a82}
.sgrid{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin-bottom:7px}
.sgrid .sbtn{margin:0}
.minput{width:100%;background:#000;border:1px solid rgba(255,255,255,.16);color:#fff;padding:13px 14px;border-radius:14px;font-size:16px;margin-bottom:10px}
.minput:focus{outline:none;border-color:rgb(var(--ac))}
.pbtn{width:100%;background:rgb(var(--ac));color:#fff;border:none;padding:14px;border-radius:16px;font-size:15px;font-weight:700;cursor:pointer;transition:transform .15s var(--ease)}
.pbtn:active{transform:scale(.97)}
.pbtn.red{background:var(--red)}
.setrow{display:flex;align-items:center;justify-content:space-between;padding:11px 4px;border-bottom:1px solid rgba(255,255,255,.06);font-size:14.5px;font-weight:600}
.sw{position:relative;width:51px;height:31px;border-radius:99px;background:rgba(255,255,255,.16);cursor:pointer;transition:background .2s;flex-shrink:0}
.sw::after{content:"";position:absolute;top:2px;left:2px;width:27px;height:27px;border-radius:50%;background:#fff;transition:transform .22s var(--ease)}
.sw.on{background:var(--green)}.sw.on::after{transform:translateX(20px)}
.swatches{display:flex;gap:8px;padding:12px 0}
.swatch{flex:1;padding:10px 4px;border-radius:15px;border:2px solid transparent;background:var(--card2);color:#fff;font-weight:700;font-size:11.5px;cursor:pointer;text-align:center;transition:transform .15s var(--ease),border-color .15s}
.swatch i{display:block;height:20px;border-radius:7px;margin-bottom:6px}
.swatch.on{border-color:rgb(var(--ac))}
.pbar-bg{width:100%;height:10px;background:rgba(255,255,255,.1);border-radius:99px;overflow:hidden;margin:10px 0}
.pbar-fill{height:100%;width:0%;background:rgb(var(--ac));transition:width .12s}

.toast{position:fixed;top:calc(12px + var(--sat));left:50%;transform:translate(-50%,-90px);background:#161c28;border:1px solid rgba(var(--ac),.45);color:#fff;padding:10px 18px;border-radius:999px;font-size:13px;font-weight:700;z-index:120;max-width:90vw;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;transition:transform .3s var(--ease)}
.toast.bad{border-color:rgba(255,69,58,.6)}
.toast.show{transform:translate(-50%,0)}

.editor-modal{position:fixed;inset:0;background:#000;z-index:80;display:none;flex-direction:column;padding-top:var(--sat);padding-bottom:var(--sab)}
.editor-modal.show{display:flex;animation:edIn .25s var(--ease)}
@keyframes edIn{from{transform:translateY(100%)}to{transform:none}}
.ed-head{display:flex;align-items:center;gap:8px;padding:10px 12px;background:#0d1017;border-bottom:1px solid var(--bd)}
.ed-name{font-family:ui-monospace,monospace;font-size:13px;color:rgb(var(--ac));overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;text-align:center}
.ed-name.dirty::after{content:" *";color:var(--amber)}
.ed-btn{background:var(--card2);border:none;color:#fff;padding:8px 12px;border-radius:11px;font-size:13px;font-weight:700;cursor:pointer;display:flex;align-items:center;gap:6px}
.ed-btn:active{transform:scale(.92)}
.ed-save{background:var(--green);color:#000}
.ed-area{flex:1;width:100%;background:#000;color:#e2e8f0;border:none;padding:14px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13.5px;line-height:1.55;resize:none;tab-size:2;white-space:pre;overflow:auto}
.ed-area:focus{outline:none}
.ed-foot{display:flex;justify-content:space-between;padding:6px 14px;font-size:11px;color:var(--muted);font-family:ui-monospace,monospace;background:#0d1017;border-top:1px solid var(--bd)}

.lb{position:fixed;inset:0;z-index:90;display:none;touch-action:none}
.lb.show{display:block}
.lb-bg{position:absolute;inset:0;background:#000}
.lb-stage{position:absolute;inset:0;display:flex;align-items:center;justify-content:center}
.lb-stage img,.lb-stage video{max-width:100%;max-height:100%;will-change:transform;transform-origin:0 0}
.lb-stage video{max-height:80%;transform-origin:center}
.lb-stage audio{width:86%}
.lb-top,.lb-bot{position:absolute;left:0;right:0;z-index:2;display:flex;align-items:center;gap:8px;padding:10px 14px;transition:opacity .2s}
.lb-top{top:0;padding-top:calc(10px + var(--sat));background:linear-gradient(#000b,transparent)}
.lb-bot{bottom:0;padding-bottom:calc(14px + var(--sab));background:linear-gradient(transparent,#000b)}
.lb-name{flex:1;font-size:13px;font-weight:700;text-align:center;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lb.hideui .lb-top,.lb.hideui .lb-bot{opacity:0;pointer-events:none}
.lb-nav{position:absolute;top:50%;z-index:2;transform:translateY(-50%);width:40px;height:40px;border-radius:50%;background:rgba(0,0,0,.6);border:1px solid rgba(255,255,255,.2);color:#fff;cursor:pointer;display:none;align-items:center;justify-content:center}
@media (hover:hover){.lb-nav{display:flex}}

.palette{position:fixed;inset:0;z-index:100;display:none;padding:calc(60px + var(--sat)) 14px 14px;background:rgba(0,0,0,.75)}
.palette.show{display:block;animation:fadeIn .15s}
@keyframes fadeIn{from{opacity:0}}
.pal-box{max-width:560px;margin:0 auto;background:#12161f;border:1px solid rgba(var(--ac),.4);border-radius:22px;overflow:hidden;animation:palIn .22s var(--ease)}
@keyframes palIn{from{transform:translateY(-14px) scale(.96);opacity:0}}
.pal-box input{width:100%;background:transparent;border:none;border-bottom:1px solid var(--bd);color:#fff;font-size:16px;padding:16px 18px;font-family:ui-monospace,monospace}
.pal-box input:focus{outline:none}
.pal-list{max-height:52dvh;overflow-y:auto;padding:6px}
.pal-item{display:flex;align-items:center;gap:12px;padding:11px 12px;border-radius:13px;font-size:14.5px;font-weight:600;cursor:pointer}
.pal-item .i{color:rgb(var(--ac))}
.pal-item.act,.pal-item:active{background:rgba(var(--ac),.2)}
.pal-item small{margin-left:auto;color:var(--muted);font-size:11px;font-family:ui-monospace,monospace}
.dropzone{position:fixed;inset:10px;border:2px dashed rgb(var(--ac));border-radius:26px;background:rgba(var(--ac),.12);z-index:95;display:none;align-items:center;justify-content:center;font-size:20px;font-weight:800;pointer-events:none}
.dropzone.show{display:flex}
body.nomotion *,body.nomotion *::before,body.nomotion *::after{animation-duration:.01ms!important;transition-duration:.01ms!important}
@media (prefers-reduced-motion:reduce){*{animation-duration:.01ms!important;transition-duration:.01ms!important}}
html:has(body.term-on){overflow:hidden;height:100%}
body.term-on{overflow:hidden;padding-bottom:0;position:fixed;inset:0;width:100%;overscroll-behavior:none}
body.term-on .view.active{animation:none}
.tscr .xterm-viewport{touch-action:pan-y;-webkit-overflow-scrolling:touch}
.tscr .xterm-helper-textarea{opacity:0!important;position:fixed!important;left:-9999px!important;top:0!important}
.tk.big{background:rgba(var(--ac),.18);border-color:rgba(var(--ac),.5);color:rgb(var(--ac));padding:0 12px;font-weight:800}
.term-wrap{height:auto;padding:4px 4px 0;gap:4px;display:flex;flex-direction:column}
.tstrip{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;flex-shrink:0;align-items:center}
.tstrip::-webkit-scrollbar,.tkeys::-webkit-scrollbar,.tchips::-webkit-scrollbar{display:none}
.tt{display:flex;align-items:center;gap:5px;background:var(--card2);border:1px solid var(--bd);color:var(--muted);font-size:11px;font-weight:700;padding:4px 9px;border-radius:999px;white-space:nowrap;cursor:pointer;flex-shrink:0}
.tt.on{background:rgba(var(--ac),.16);border-color:rgba(var(--ac),.5);color:rgb(var(--ac))}
.tt .dot{width:7px;height:7px;border-radius:50%;background:#64748b}.tt .dot.up{background:var(--green)}.tt .dot.wait{background:var(--amber);animation:pulse 1s infinite}
.tt .x{opacity:.7;font-size:15px;line-height:1;padding:0 0 0 2px}
.thost{flex:1;min-height:0;position:relative;background:#04060a;border:1px solid rgba(var(--ac),.25);border-radius:12px;overflow:hidden}
.tscr{position:absolute;inset:3px 2px 2px 5px}
.tscr .xterm{height:100%}.tscr .xterm-viewport{background:transparent!important;overscroll-behavior:contain}
.tmsg{color:#64748b;font:12px ui-monospace,monospace;padding:8px}
.tchips{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;flex-shrink:0}
.tkeys{display:flex;gap:5px;overflow-x:auto;scrollbar-width:none;flex-shrink:0;padding-bottom:2px;touch-action:pan-x}
.tk{flex-shrink:0;min-width:30px;height:26px;padding:0 7px;border-radius:9px;background:var(--card2);border:1px solid var(--bd);color:#e2e8f0;font:600 11px ui-monospace,Menlo,monospace;display:flex;align-items:center;justify-content:center;cursor:pointer;user-select:none;-webkit-user-select:none}
.tk:active{background:#232a38;transform:scale(.94)}
.tk.on{background:rgb(var(--ac));border-color:rgb(var(--ac));color:#fff}
.tk.sep{width:1px;min-width:1px;padding:0;background:var(--bd);border:0;height:22px;align-self:center}
body.term-on header{display:none}
.tchip{padding:4px 9px;font-size:11px}
.tab-ind{width:20%}
.tab-item{font-size:10px}
.desk{padding:8px 10px;display:flex;flex-direction:column;gap:8px}
.dbar,.dkeys{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none}
.dbar::-webkit-scrollbar,.dkeys::-webkit-scrollbar{display:none}
.dscr{position:relative;background:#04060a;border:1px solid rgba(var(--ac),.3);border-radius:14px;overflow:hidden;touch-action:none;min-height:170px}
.dscr img{display:block;width:100%;height:auto;pointer-events:none;-webkit-user-drag:none}
.dscr .dmsg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:14px;background:rgba(0,0,0,.65);color:#cbd5e1;font-size:13px}
.dtype{display:flex;gap:6px}
.dtype input{flex:1;min-width:0;background:var(--card2);border:1px solid var(--bd);color:#fff;padding:10px 12px;border-radius:13px;font-size:16px}
.dtype input:focus{outline:none;border-color:rgb(var(--ac))}
.dscr .dfsui{display:none}
.dscr.fs{position:fixed;inset:0;z-index:85;border:none;border-radius:0;background:#000;min-height:0;display:flex;align-items:center;justify-content:center}
.dscr.fs img{width:100%;height:100%;object-fit:contain}
.dscr.fs .dfsui{display:flex}
.dscr.fs .dfspanel:not(.open){display:none}
.dfsbar{position:absolute;top:calc(8px + var(--sat));right:8px;gap:6px;z-index:3;opacity:.5;transition:opacity .2s}
.dfsbar:hover,.dfsbar:active{opacity:1}
.dfsbar button{min-width:42px;height:42px;padding:0 8px;border-radius:12px;border:1px solid rgba(255,255,255,.25);background:rgba(0,0,0,.65);color:#fff;font-weight:700;font-size:13px;cursor:pointer}
.dfsbar button.on{background:rgb(var(--ac))}
.dfspanel{position:absolute;left:0;right:0;bottom:0;z-index:3;flex-direction:column;gap:6px;padding:8px 8px calc(8px + var(--sab));background:linear-gradient(transparent,rgba(0,0,0,.88))}
</style>
</head>
<body data-theme="ios">
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<symbol id="i-folder" viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></symbol>
<symbol id="i-file" viewBox="0 0 24 24"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/></symbol>
<symbol id="i-image" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="10" r="1.6"/><path d="m21 16-5-5-9 9"/></symbol>
<symbol id="i-video" viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3z"/></symbol>
<symbol id="i-audio" viewBox="0 0 24 24"><path d="M9 18V6l11-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/></symbol>
<symbol id="i-archive" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="5" rx="1.5"/><path d="M5 9v9a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9M10 13h4"/></symbol>
<symbol id="i-code" viewBox="0 0 24 24"><path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14"/></symbol>
<symbol id="i-up" viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></symbol>
<symbol id="i-down" viewBox="0 0 24 24"><path d="M12 5v14M6 13l6 6 6-6"/></symbol>
<symbol id="i-home" viewBox="0 0 24 24"><path d="M4 11 12 4l8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z"/></symbol>
<symbol id="i-root" viewBox="0 0 24 24"><rect x="3" y="13" width="18" height="7" rx="2"/><path d="m5 13 2-8h10l2 8M7 16.5h.01"/></symbol>
<symbol id="i-refresh" viewBox="0 0 24 24"><path d="M20 11a8 8 0 1 0-2.3 6.1M20 5v6h-6"/></symbol>
<symbol id="i-grid" viewBox="0 0 24 24"><rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/></symbol>
<symbol id="i-list" viewBox="0 0 24 24"><path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/></symbol>
<symbol id="i-sort" viewBox="0 0 24 24"><path d="M7 4v16M3 16l4 4 4-4M17 20V4M13 8l4-4 4 4"/></symbol>
<symbol id="i-eye" viewBox="0 0 24 24"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></symbol>
<symbol id="i-plus" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></symbol>
<symbol id="i-upload" viewBox="0 0 24 24"><path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></symbol>
<symbol id="i-filenew" viewBox="0 0 24 24"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M12 11v6M9 14h6"/></symbol>
<symbol id="i-foldernew" viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 10.5v5M9.5 13h5"/></symbol>
<symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></symbol>
<symbol id="i-terminal" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="m7 10 3 2-3 2M12 15h5"/></symbol>
<symbol id="i-pulse" viewBox="0 0 24 24"><path d="M3 12h4l3-8 4 16 3-8h4"/></symbol>
<symbol id="i-cloud" viewBox="0 0 24 24"><path d="M7 18a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 10.5 3.75 3.75 0 0 1 17.5 18z"/></symbol>
<symbol id="i-settings" viewBox="0 0 24 24"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></symbol>
<symbol id="i-command" viewBox="0 0 24 24"><path d="M9 9V6a3 3 0 1 0-3 3zM9 9h6M9 9v6M15 9V6a3 3 0 1 1 3 3zM15 9v6M9 15H6a3 3 0 1 0 3 3zM15 15h3a3 3 0 1 1-3 3zM9 15h6"/></symbol>
<symbol id="i-x" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></symbol>
<symbol id="i-trash" viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/></symbol>
<symbol id="i-edit" viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/></symbol>
<symbol id="i-download" viewBox="0 0 24 24"><path d="M12 4v12M7 11l5 5 5-5M4 20h16"/></symbol>
<symbol id="i-copy" viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/></symbol>
<symbol id="i-cut" viewBox="0 0 24 24"><circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="M8 7.5 20 18M8 16.5 20 6"/></symbol>
<symbol id="i-clipboard" viewBox="0 0 24 24"><rect x="6" y="5" width="12" height="16" rx="2"/><path d="M9 5a3 3 0 0 1 6 0M9 12h6M9 16h4"/></symbol>
<symbol id="i-ruler" viewBox="0 0 24 24"><path d="M3 17 17 3l4 4L7 21z"/><path d="m7 13 2 2M10 10l2 2M13 7l2 2"/></symbol>
<symbol id="i-link" viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3A4 4 0 0 0 11 18.7l1-1"/></symbol>
<symbol id="i-star" viewBox="0 0 24 24"><path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/></symbol>
<symbol id="i-clock" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></symbol>
<symbol id="i-more" viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.7" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.7" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.7" fill="currentColor" stroke="none"/></symbol>
<symbol id="i-stop" viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2.5" fill="currentColor" stroke="none"/></symbol>
<symbol id="i-play" viewBox="0 0 24 24"><path d="m8 5 11 7-11 7z" fill="currentColor"/></symbol>
<symbol id="i-logout" viewBox="0 0 24 24"><path d="M9 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h3M16 8l4 4-4 4M20 12H9"/></symbol>
<symbol id="i-back" viewBox="0 0 24 24"><path d="m15 6-6 6 6 6"/></symbol>
<symbol id="i-next" viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></symbol>
<symbol id="i-share" viewBox="0 0 24 24"><circle cx="18" cy="5" r="2.5"/><circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="19" r="2.5"/><path d="m8.2 10.8 7.6-4.6M8.2 13.2l7.6 4.6"/></symbol>
<symbol id="i-text" viewBox="0 0 24 24"><path d="M5 7V5h14v2M12 5v14M9 19h6"/></symbol>
<symbol id="i-check" viewBox="0 0 24 24"><path d="m5 12 5 5 9-10"/></symbol>
<symbol id="i-install" viewBox="0 0 24 24"><rect x="6" y="2.5" width="12" height="19" rx="3"/><path d="M12 8v6M9.5 11.5 12 14l2.5-2.5"/></symbol>
</defs></svg>

<div id="toast" class="toast"></div>
<div class="ptr" id="ptr"><svg class="i"><use href="#i-refresh"/></svg></div>
<div class="dropzone" id="dropzone">Drop to upload</div>

<header>
  <div class="top-row">
    <div class="brand"><svg class="i"><use href="#i-cloud"/></svg><span>LapCloud</span></div>
    <div class="sys-pills">
      <span class="stat-pill" id="sysStats" onclick="switchTab('sys')">...</span>
      <button class="ibtn" onclick="openPalette()" aria-label="Command palette"><svg class="i"><use href="#i-command"/></svg></button>
      <button class="ibtn" onclick="openSheet('settingsSheet')" aria-label="Settings"><svg class="i"><use href="#i-settings"/></svg></button>
    </div>
  </div>
  <div id="filesTools">
    <div class="quick-bar" id="quickBar"></div>
    <div class="search-box"><svg class="i"><use href="#i-search"/></svg><input type="text" id="quickFilter" placeholder="Filter this folder" oninput="filterRows()" autocapitalize="off" autocorrect="off" enterkeyhint="search"></div>
  </div>
  <div id="selTools">
    <button class="qbtn" onclick="exitSel()"><svg class="i"><use href="#i-x"/></svg></button>
    <span id="selCount">0 selected</span>
    <button class="qbtn" onclick="selAll()"><svg class="i"><use href="#i-check"/></svg>All</button>
    <button class="qbtn" onclick="selClip('copy')"><svg class="i"><use href="#i-copy"/></svg>Copy</button>
    <button class="qbtn" onclick="selClip('move')"><svg class="i"><use href="#i-cut"/></svg>Cut</button>
    <button class="qbtn" onclick="selZip()"><svg class="i"><use href="#i-archive"/></svg>Zip</button>
    <button class="qbtn danger" onclick="selDelete()"><svg class="i"><use href="#i-trash"/></svg>Delete</button>
  </div>
</header>

<div class="view active" id="viewFiles">
  <div class="crumbs" id="breadcrumbs"></div>
  <div class="list" id="fileList"></div>
</div>

<div class="view" id="viewSearch">
  <div class="search-panel">
    <div class="seg-ctrl">
      <div class="seg-ind" id="segInd"></div>
      <button class="seg-btn active" id="modeName" onclick="setSearchMode('name')"><svg class="i"><use href="#i-folder"/></svg>File names</button>
      <button class="seg-btn" id="modeContent" onclick="setSearchMode('content')"><svg class="i"><use href="#i-text"/></svg>Inside files</button>
    </div>
    <div class="deep-form">
      <input type="text" id="deepQuery" placeholder="Search filenames" autocapitalize="off" autocorrect="off" oninput="liveSearch()" onkeydown="if(event.key==='Enter') runDeepSearch()">
      <button class="btn-ac" onclick="runDeepSearch()">Go</button>
    </div>
    <div class="scope-row"><span id="searchScopeLabel"></span><button class="qbtn" id="scopeToggleBtn" onclick="toggleSearchScope()">Search Shared</button></div>
    <div id="searchResults"></div>
  </div>
</div>

<div class="view" id="viewTerm">
  <div class="term-wrap" id="termWrap">
    <div class="tstrip" id="termTabs"></div>
    <div class="thost" id="termHost"><div class="tmsg" id="termMsg">Loading terminal...</div></div>
    <div class="tchips" id="termChips" style="display:none">
      <span class="tchip" onclick="runCmd('ls -lah')">ls -lah</span>
      <span class="tchip" onclick="runCmd('free -h')">free -h</span>
      <span class="tchip" onclick="runCmd('df -h')">df -h</span>
      <span class="tchip" onclick="runCmd('ip -br a')">ip -br a</span>
      <span class="tchip" onclick="runCmd('htop || top')">htop</span>
      <span class="tchip" onclick="runCmd('journalctl -u lapcloud -n 40 --no-pager')">cloud log</span>
      <span class="tchip" onclick="runCmd('sudo systemctl restart lapcloud')">restart cloud</span>
      <span class="tchip" onclick="runCmd('ping -c 4 1.1.1.1')">ping</span>
    </div>
    <div class="tkeys" id="termKeys"></div>
    <div id="termCwdLbl" style="display:none"><span></span></div>
  </div>
</div>

<div class="view" id="viewSys">
  <div class="sys">
    <div class="card">
      <h3><span>Live monitor</span><span id="hostLbl" style="letter-spacing:0;text-transform:none"></span></h3>
      <div class="gauges">
        <div class="gauge"><svg viewBox="0 0 64 64"><circle class="g-bg" cx="32" cy="32" r="26"/><circle class="g-fg" id="gCpu" cx="32" cy="32" r="26"/></svg><div class="g-val"><span id="vCpu">0</span><small>%</small></div><div class="g-lbl">CPU</div></div>
        <div class="gauge"><svg viewBox="0 0 64 64"><circle class="g-bg" cx="32" cy="32" r="26"/><circle class="g-fg" id="gMem" cx="32" cy="32" r="26"/></svg><div class="g-val"><span id="vMem">0</span><small>%</small></div><div class="g-lbl">RAM</div></div>
        <div class="gauge"><svg viewBox="0 0 64 64"><circle class="g-bg" cx="32" cy="32" r="26"/><circle class="g-fg" id="gDisk" cx="32" cy="32" r="26"/></svg><div class="g-val"><span id="vDisk">0</span><small>%</small></div><div class="g-lbl">DISK</div></div>
      </div>
    </div>
    <div class="card"><h3><span>CPU, 60s</span><span id="cpuTxt" style="letter-spacing:0"></span></h3><canvas class="spark" id="spCpu"></canvas></div>
    <div class="card">
      <h3>Network</h3>
      <div class="netrow"><span style="color:#34D399">Down <span id="rxTxt">0</span></span><span style="color:#F472B6">Up <span id="txTxt">0</span></span></div>
      <canvas class="spark" id="spNet"></canvas>
    </div>
    <div class="card"><h3>System</h3><div class="igrid" id="infoGrid"></div></div>
    <div class="card">
      <h3><span>Phone / laptop clipboard</span></h3>
      <textarea class="clip sel-text" id="clipText" placeholder="Type or paste here, then send. Pull it on any device." autocapitalize="off" spellcheck="false"></textarea>
      <div class="btnrow">
        <button class="qbtn" onclick="clipSend()"><svg class="i"><use href="#i-up"/></svg>Send</button>
        <button class="qbtn" onclick="clipPull()"><svg class="i"><use href="#i-down"/></svg>Pull</button>
        <button class="qbtn" onclick="clipCopy()"><svg class="i"><use href="#i-copy"/></svg>Copy</button>
        <button class="qbtn" onclick="clipPaste()"><svg class="i"><use href="#i-clipboard"/></svg>Paste</button>
      </div>
    </div>
    <div class="card"><h3><span>Top processes</span><span style="letter-spacing:0">tap x to kill</span></h3><div id="procList"></div></div>
  </div>
</div>

<div class="view" id="viewDesk">
  <div class="desk">
    <div class="dbar">
      <button class="qbtn" onclick="deskApps()"><svg class="i"><use href="#i-grid"/></svg>Apps</button>
      <button class="qbtn" onclick="deskBrowser()"><svg class="i"><use href="#i-cloud"/></svg>Browser</button>
      <button class="qbtn" onclick="deskUrl()"><svg class="i"><use href="#i-link"/></svg>Open URL</button>
      <button class="qbtn" id="dDragBtn" onclick="deskDragToggle()"><svg class="i"><use href="#i-command"/></svg>Drag: Off</button>
      <button class="qbtn" onclick="deskFull(true)"><svg class="i"><use href="#i-eye"/></svg>Fullscreen</button>
      <button class="qbtn" id="dSnd" onclick="deskSound()"><svg class="i"><use href="#i-audio"/></svg>Sound: Off</button>
      <button class="qbtn" id="dMute" onclick="deskMuteToggle()"><svg class="i"><use href="#i-x"/></svg>Mute laptop: Off</button>
    </div>
    <div class="dscr" id="dScr"><img id="dImg" alt=""><div class="dmsg" id="dMsg">Connecting to laptop screen...</div>
      <div class="dfsui dfsbar"><button id="dFsSnd" onclick="deskSound()">Snd</button><button onclick="deskPanel()">Keys</button><button id="dFsDrag" onclick="deskDragToggle()">Drag</button><button onclick="deskFull(false)">&times;</button></div>
      <div class="dfsui dfspanel" id="dPanel"><div class="dtype"><input type="text" id="dFsType" placeholder="Type, Enter to send" autocapitalize="off" autocorrect="off" enterkeyhint="send" onkeydown="if(event.key==='Enter'){event.preventDefault();deskSendText(true,'dFsType')}"><button class="btn-ac" onclick="deskSendText(false,'dFsType')">Send</button></div><div class="dkeys" id="dFsKeys"></div></div>
    </div>
    <div class="dtype"><input type="text" id="dType" placeholder="Type to laptop, Enter to send" autocapitalize="off" autocorrect="off" enterkeyhint="send" onkeydown="if(event.key==='Enter'){event.preventDefault();deskSendText(true)}"><button class="btn-ac" onclick="deskSendText(false)">Send</button></div>
    <div class="dkeys" id="dKeys"></div>
    <div style="font-size:11px;color:var(--muted)">Tap = click, double tap = double click, long press = right click, swipe = scroll. Drag mode: swipe moves the mouse with button held.</div>
  </div>
</div>

<input type="file" id="galleryInput" accept="image/*,video/*" multiple style="display:none" onchange="uploadFiles(this.files); this.value=''">
<input type="file" id="anyFileInput" multiple style="display:none" onchange="uploadFiles(this.files); this.value=''">

<div class="fab-menu" id="fabMenu">
  <div class="fab-opt" onclick="pickGallery()"><svg class="i"><use href="#i-image"/></svg>Gallery photos</div>
  <div class="fab-opt" onclick="pickAnyFile()"><svg class="i"><use href="#i-upload"/></svg>Upload files</div>
  <div class="fab-opt" onclick="openPrompt('New file','e.g. script.py','', 'Create', n=>mk('file',n))"><svg class="i"><use href="#i-filenew"/></svg>New file</div>
  <div class="fab-opt" onclick="openPrompt('New folder','Folder name','', 'Create', n=>mk('folder',n))"><svg class="i"><use href="#i-foldernew"/></svg>New folder</div>
</div>
<button class="fab" id="fabBtn" onclick="toggleFab()" aria-label="Add"><svg class="i"><use href="#i-plus"/></svg></button>

<nav class="tab-bar"><div class="tabs">
  <div class="tab-ind" id="tabInd"></div>
  <button class="tab-item active" id="tabFiles" onclick="switchTab('files')"><svg class="i"><use href="#i-folder"/></svg>Files</button>
  <button class="tab-item" id="tabSearch" onclick="switchTab('search')"><svg class="i"><use href="#i-search"/></svg>Search</button>
  <button class="tab-item" id="tabTerm" onclick="switchTab('term')"><svg class="i"><use href="#i-terminal"/></svg>Terminal</button>
  <button class="tab-item" id="tabSys" onclick="switchTab('sys')"><svg class="i"><use href="#i-pulse"/></svg>System</button>
  <button class="tab-item" id="tabDesk" onclick="switchTab('desk')"><svg class="i"><use href="#i-grid"/></svg>Desktop</button>
</div></nav>

<div class="backdrop" id="backdrop" onclick="closeSheets()"></div>

<div class="sheet" id="itemSheet">
  <div class="grab"></div>
  <div class="stitle" id="sheetTitle">Item</div>
  <div class="ssub" id="sheetSub"></div>
  <button class="sbtn" id="shOpen" onclick="sheetOpen()"><svg class="i"><use href="#i-eye"/></svg><span id="shOpenT">Open</span></button>
  <button class="sbtn" id="shEdit" onclick="sheetEdit()"><svg class="i"><use href="#i-code"/></svg>Edit text / code</button>
  <div class="sgrid">
    <button class="sbtn" onclick="sheetRename()"><svg class="i"><use href="#i-edit"/></svg>Rename</button>
    <button class="sbtn" onclick="sheetDownload()"><svg class="i"><use href="#i-download"/></svg>Download</button>
    <button class="sbtn" onclick="sheetClip('copy')"><svg class="i"><use href="#i-copy"/></svg>Copy</button>
    <button class="sbtn" onclick="sheetClip('move')"><svg class="i"><use href="#i-cut"/></svg>Cut</button>
  </div>
  <button class="sbtn" id="shShare" onclick="sheetShare()"><svg class="i"><use href="#i-share"/></svg>Share to app</button>
  <button class="sbtn" id="shPin" onclick="sheetPin()"><svg class="i"><use href="#i-star"/></svg><span id="shPinT">Pin to quick bar</span></button>
  <button class="sbtn" onclick="sheetSize()"><svg class="i"><use href="#i-ruler"/></svg>Calculate size</button>
  <button class="sbtn" onclick="sheetTerm()"><svg class="i"><use href="#i-terminal"/></svg>Open folder in terminal</button>
  <button class="sbtn" onclick="copyPath()"><svg class="i"><use href="#i-link"/></svg>Copy full path</button>
  <button class="sbtn danger" onclick="sheetDelete()"><svg class="i"><use href="#i-trash"/></svg><span id="shDelT">Move to Trash</span></button>
</div>

<div class="sheet" id="appSheet">
  <div class="grab"></div>
  <div class="stitle">Laptop apps</div>
  <input class="minput" type="text" id="appFilter" placeholder="Search apps" autocapitalize="off" oninput="renderApps()">
  <div id="appList"></div>
</div>

<div class="sheet" id="promptSheet">
  <div class="grab"></div>
  <div class="stitle" id="promptTitle">Name</div>
  <input class="minput" type="text" id="promptInput" autocapitalize="off" autocorrect="off" onkeydown="if(event.key==='Enter') submitPrompt()">
  <button class="pbtn" id="promptBtn" onclick="submitPrompt()">OK</button>
</div>

<div class="sheet" id="confirmSheet">
  <div class="grab"></div>
  <div class="stitle" id="confTitle">Sure?</div>
  <div class="ssub" id="confSub"></div>
  <button class="pbtn red" id="confBtn" onclick="doConfirm()">Delete</button>
  <button class="sbtn" style="margin:8px 0 0;justify-content:center" onclick="closeSheets()">Cancel</button>
</div>

<div class="sheet" id="uploadSheet">
  <div class="grab"></div>
  <div class="stitle" id="upTitle">Uploading</div>
  <div class="pbar-bg"><div class="pbar-fill" id="upBar"></div></div>
  <div class="ssub" id="upStat" style="margin:0">0%</div>
</div>

<div class="sheet" id="settingsSheet">
  <div class="grab"></div>
  <div class="stitle">Settings</div>
  <div class="swatches">
    <button class="swatch" data-t="ios" onclick="setTheme('ios')"><i style="background:#0A84FF"></i>Blue</button>
    <button class="swatch" data-t="green" onclick="setTheme('green')"><i style="background:#30d158"></i>Green</button>
    <button class="swatch" data-t="violet" onclick="setTheme('violet')"><i style="background:#bf5af2"></i>Violet</button>
    <button class="swatch" data-t="orange" onclick="setTheme('orange')"><i style="background:#ff9f0a"></i>Amber</button>
  </div>
  <div class="setrow">Haptic feedback <div class="sw" id="swHaptics" onclick="toggleSet('haptics')"></div></div>
  <div class="setrow">Reduce motion <div class="sw" id="swMotion" onclick="toggleSet('nomotion')"></div></div>
  <div class="setrow">Show hidden files <div class="sw" id="swHidden" onclick="toggleHidden()"></div></div>
  <div class="setrow">Grid view <div class="sw" id="swGrid" onclick="toggleView()"></div></div>
  <button class="sbtn" id="rowInstall" style="margin-top:10px" onclick="installApp()"><svg class="i"><use href="#i-install"/></svg>Install as app</button>
  <a class="sbtn danger" href="/logout" style="margin-top:4px"><svg class="i"><use href="#i-logout"/></svg>Logout</a>
</div>

<div class="editor-modal" id="editorModal">
  <div class="ed-head">
    <button class="ed-btn" onclick="closeEditor()"><svg class="i"><use href="#i-back"/></svg>Close</button>
    <div class="ed-name" id="edFileName">file.txt</div>
    <button class="ed-btn" onclick="edFont(-1)">A-</button>
    <button class="ed-btn" onclick="edFont(1)">A+</button>
    <button class="ed-btn ed-save" onclick="saveEditor()"><svg class="i"><use href="#i-check"/></svg>Save</button>
  </div>
  <textarea class="ed-area" id="edContent" spellcheck="false" autocapitalize="off" autocorrect="off" oninput="edDirty(true); edPos()" onkeyup="edPos()" onclick="edPos()" onkeydown="edKey(event)" wrap="off"></textarea>
  <div class="ed-foot"><span id="edPos">Ln 1, Col 1</span><span id="edInfo"></span></div>
</div>

<div class="lb" id="lb">
  <div class="lb-bg" id="lbBg"></div>
  <div class="lb-stage" id="lbStage"></div>
  <div class="lb-top"><button class="ed-btn" onclick="closeLB()" aria-label="Close"><svg class="i"><use href="#i-x"/></svg></button><div class="lb-name" id="lbName"></div><button class="ed-btn" onclick="lbDownload()" aria-label="Download"><svg class="i"><use href="#i-download"/></svg></button></div>
  <button class="lb-nav" style="left:12px" onclick="lbStep(-1)" aria-label="Previous"><svg class="i"><use href="#i-back"/></svg></button>
  <button class="lb-nav" style="right:12px" onclick="lbStep(1)" aria-label="Next"><svg class="i"><use href="#i-next"/></svg></button>
  <div class="lb-bot"><div class="lb-name" id="lbCount"></div></div>
</div>

<div class="palette" id="palette" onclick="if(event.target===this) closePalette()">
  <div class="pal-box">
    <input type="text" id="palIn" placeholder="Command or file. Start with > to run a shell command" autocapitalize="off" autocorrect="off" spellcheck="false" oninput="palRender()" onkeydown="palKey(event)">
    <div class="pal-list" id="palList"></div>
  </div>
</div>

<script>
const CONF = __CONF_JSON__;
const HOME = CONF.root, TRASH = CONF.trash;
const $ = id => document.getElementById(id);
const enc = encodeURIComponent;
const TABS = ['files', 'search', 'term', 'sys', 'desk'];
const ic = (n, c) => '<svg class="i' + (c ? ' ' + c : '') + '"><use href="#i-' + n + '"/></svg>';

let S = Object.assign({theme:'ios', haptics:true, nomotion:false, hidden:false, view:'list', sort:'name', favs:[]}, (() => { try { return JSON.parse(localStorage.getItem('lapcloudsettings') || '{}'); } catch (e) { return {}; } })());
if (!Array.isArray(S.favs)) S.favs = [];
function saveS() { try { localStorage.setItem('lapcloudsettings', JSON.stringify(S)); } catch (e) {} }
function hap(ms) { if (S.haptics && navigator.vibrate) { try { navigator.vibrate(ms || 8); } catch (e) {} } }
function applySettings() {
  document.body.dataset.theme = S.theme;
  document.body.classList.toggle('nomotion', !!S.nomotion);
  document.querySelectorAll('.swatch').forEach(b => b.classList.toggle('on', b.dataset.t === S.theme));
  $('swHaptics').classList.toggle('on', S.haptics); $('swMotion').classList.toggle('on', S.nomotion);
  $('swHidden').classList.toggle('on', S.hidden); $('swGrid').classList.toggle('on', S.view === 'grid');
  renderQuick();
}
function setTheme(t) { S.theme = t; saveS(); applySettings(); hap(10); if (tab === 'sys') drawSys(); }
function toggleSet(k) { S[k] = !S[k]; saveS(); applySettings(); hap(8); }

async function api(url, body) {
  const opt = body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Requested-With': 'x'}, body: JSON.stringify(body)};
  try {
    const r = await fetch(url, opt);
    if (r.status === 401) { location.reload(); return {error: 'Session expired'}; }
    return await r.json();
  } catch (e) { return {error: 'Network error'}; }
}
let toastT = 0;
function toast(msg, bad) { const t = $('toast'); t.textContent = msg; t.classList.toggle('bad', !!bad); t.classList.add('show'); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('show'), 2200); }
function fmtSize(b) { const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0; while (b >= 1024 && i < 4) { b /= 1024; i++; } return (i ? b.toFixed(1) : b) + ' ' + u[i]; }
function fmtRate(b) { return fmtSize(b) + '/s'; }
function ago(ts) { const s = Date.now() / 1000 - ts; if (s < 60) return 'just now'; if (s < 3600) return Math.floor(s / 60) + 'm ago'; if (s < 86400) return Math.floor(s / 3600) + 'h ago'; if (s < 2592000) return Math.floor(s / 86400) + 'd ago'; return new Date(ts * 1000).toLocaleDateString(); }
function extOf(n) { return (n.split('.').pop() || '').toLowerCase(); }
function kindOf(n) {
  const e = extOf(n);
  if (['jpg','jpeg','png','gif','webp','svg','bmp','avif','heic'].includes(e)) return 'img';
  if (['mp4','mkv','webm','avi','mov','m4v'].includes(e)) return 'vid';
  if (['mp3','wav','flac','ogg','m4a','aac'].includes(e)) return 'aud';
  if (['zip','tar','gz','7z','rar','xz','zst','bz2'].includes(e)) return 'arc';
  if (['py','sh','js','ts','jsx','tsx','json','html','css','c','cpp','h','rs','go','java','yaml','yml','toml','sql','rb','php','lua','xml','service'].includes(e)) return 'code';
  return 'doc';
}
function badge(it) { if (it.is_dir) return ['ic-dir', 'folder']; return ({img:['ic-img','image'], vid:['ic-vid','video'], aud:['ic-aud','audio'], arc:['ic-arc','archive'], code:['ic-code','code'], doc:['ic-doc','file']})[kindOf(it.name)]; }
function isText(n) { const e = extOf(n); return ['txt','py','sh','js','ts','jsx','tsx','json','md','html','css','c','cpp','h','rs','go','java','yaml','yml','toml','ini','conf','cfg','service','log','env','xml','sql','csv','rb','php','lua','vim','bashrc','gitignore'].includes(e) || !n.includes('.'); }
function dl(url) { const a = document.createElement('a'); a.href = url; a.download = ''; document.body.appendChild(a); a.click(); a.remove(); }
function overlayOpen() { return document.querySelector('.sheet.show, #lb.show, #editorModal.show, #palette.show'); }
function inTrash(p) { return p === TRASH || p.startsWith(TRASH + '/'); }

let CAP = {img:false, vid:false};
function thumbUrl(it) {
  if (it.is_dir) return '';
  const k = kindOf(it.name);
  if (k === 'img') {
    if (CAP.img) return '/thumb?path=' + enc(it.path) + '&v=' + (it.mtime || 0);
    if (it.size < 2097152 && /\.(jpe?g|png|webp|gif|svg|bmp|avif)$/i.test(it.name)) return '/view?path=' + enc(it.path);
  }
  if (k === 'vid' && CAP.vid) return '/thumb?path=' + enc(it.path) + '&v=' + (it.mtime || 0);
  return '';
}
function fillIco(el, it) {
  const b = badge(it); el.classList.add(b[0]); el.innerHTML = ic(b[1]);
  const u = thumbUrl(it); if (!u) return;
  const im = document.createElement('img'); im.className = 'th'; im.alt = ''; im.decoding = 'async'; im.loading = 'lazy';
  im.onload = () => im.classList.add('ld'); im.onerror = () => im.remove();
  el.appendChild(im); im.src = u;
}

let openedSheet = null, sheetLock = false;
function openSheet(id, lock) {
  closeFab();
  if (openedSheet && openedSheet !== id) $(openedSheet).classList.remove('show');
  openedSheet = id; sheetLock = !!lock;
  $(id).style.transform = ''; $('backdrop').classList.add('show'); $(id).classList.add('show'); hap(6);
}
function closeSheets(force) {
  if (sheetLock && !force) return;
  closeFab(); $('backdrop').classList.remove('show');
  document.querySelectorAll('.sheet').forEach(s => { s.classList.remove('show'); s.style.transform = ''; });
  openedSheet = null; sheetLock = false;
}
document.querySelectorAll('.sheet').forEach(sh => {
  let y0 = 0, dy = 0, on = false;
  sh.addEventListener('touchstart', e => { if (sh.scrollTop > 0 || sheetLock) return; y0 = e.touches[0].clientY; dy = 0; on = true; }, {passive: true});
  sh.addEventListener('touchmove', e => { if (!on) return; dy = e.touches[0].clientY - y0; if (dy > 0) { sh.classList.add('dragging'); sh.style.transform = 'translateY(' + dy + 'px)'; } }, {passive: true});
  sh.addEventListener('touchend', () => { if (!on) return; on = false; sh.classList.remove('dragging'); if (dy > 90) closeSheets(); else sh.style.transform = ''; dy = 0; });
});
let confirmFn = null;
function confirmSheet(title, sub, cta, fn) { $('confTitle').textContent = title; $('confSub').textContent = sub; $('confBtn').textContent = cta; confirmFn = fn; openSheet('confirmSheet'); }
function doConfirm() { const f = confirmFn; closeSheets(); confirmFn = null; if (f) f(); }
let promptFn = null;
function openPrompt(title, ph, val, cta, fn) {
  $('promptTitle').textContent = title; const i = $('promptInput'); i.placeholder = ph; i.value = val || ''; $('promptBtn').textContent = cta; promptFn = fn;
  openSheet('promptSheet');
}
function submitPrompt() { const v = $('promptInput').value.trim(); if (!v) return; const f = promptFn; closeSheets(); if (f) f(v); }
function toggleFab() { $('fabBtn').classList.toggle('open'); $('fabMenu').classList.toggle('open'); hap(8); }
function closeFab() { $('fabBtn').classList.remove('open'); $('fabMenu').classList.remove('open'); }

let tab = 'files', sysTimer = null;
function switchTab(t) {
  closeFab(); closeSheets(true);
  if (tab === 'term' && t !== 'term') termHide();
  if (tab === 'desk' && t !== 'desk') deskHide();
  tab = t; hap(7);
  document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
  document.querySelectorAll('.tab-item').forEach(b => b.classList.remove('active'));
  $({files:'viewFiles', search:'viewSearch', term:'viewTerm', sys:'viewSys', desk:'viewDesk'}[t]).classList.add('active');
  $({files:'tabFiles', search:'tabSearch', term:'tabTerm', sys:'tabSys', desk:'tabDesk'}[t]).classList.add('active');
  $('tabInd').style.transform = 'translateX(' + (TABS.indexOf(t) * 100) + '%)';
  const files = t === 'files';
  $('filesTools').style.display = files && !selMode ? 'block' : 'none';
  $('selTools').style.display = files && selMode ? 'flex' : 'none';
  $('fabBtn').style.display = files ? 'flex' : 'none';
  clearInterval(sysTimer); sysTimer = null;
  if (t === 'search') updateScopeLabel();
  if (t === 'term') termShow();
  if (t === 'desk') deskShow();
  if (t === 'sys') { pollSys(); sysTimer = setInterval(() => { if (!document.hidden) pollSys(); }, 2000); clipPull(true); }
}
if (window.visualViewport) {
  const vv = window.visualViewport;
  const onvv = () => { document.documentElement.style.setProperty('--vh', vv.height + 'px'); document.body.classList.toggle('kb', vv.height < innerHeight * 0.75); };
  vv.addEventListener('resize', onvv); onvv();
}

function renderQuick() {
  const b = $('quickBar'); if (!b) return; b.innerHTML = '';
  const add = (icon, label, fn, cls) => {
    const x = document.createElement('button'); x.className = 'qbtn' + (cls ? ' ' + cls : '');
    x.innerHTML = ic(icon) + (label ? '<span></span>' : ''); if (label) x.lastChild.textContent = label;
    x.onclick = () => { if (x._lp) { x._lp = false; return; } hap(6); fn(); };
    b.appendChild(x); return x;
  };
  add('home', 'Shared', () => loadDir(HOME), cwd === HOME ? 'on' : '');
  add('clock', 'Recent', showRecent);
  add('trash', 'Trash', () => loadDir(TRASH), inTrash(cwd) ? 'on' : '');
  S.favs.forEach(p => {
    const x = add('star', p.split('/').pop() || '/', () => loadDir(p), cwd === p ? 'on' : ''); let t = 0;
    x.addEventListener('touchstart', () => { t = setTimeout(() => { x._lp = true; hap(18); confirmSheet('Unpin ' + (p.split('/').pop() || '/') + '?', 'Remove it from the quick bar.', 'Unpin', () => { S.favs = S.favs.filter(f => f !== p); saveS(); renderQuick(); }); }, 520); }, {passive: true});
    x.addEventListener('touchend', () => clearTimeout(t)); x.addEventListener('touchmove', () => clearTimeout(t), {passive: true});
  });
  add('root', 'Root', () => loadDir('/'), cwd === '/' ? 'on' : '');
  add('refresh', '', () => refresh(true));
  add(S.view === 'grid' ? 'list' : 'grid', S.view === 'grid' ? 'List' : 'Grid', toggleView);
  add('sort', 'Sort: ' + ({name:'Name', size:'Size', date:'Date'})[S.sort], cycleSort);
  add('eye', 'Hidden: ' + (S.hidden ? 'On' : 'Off'), toggleHidden, S.hidden ? 'on' : '');
  if (fsClip) add('clipboard', 'Paste (' + fsClip.paths.length + ')', pasteHere, 'on');
}

let cwd = HOME, termCwd = HOME, items = [], parentDir = '/', selected = new Set(), selMode = false, fsClip = null, selectedItem = null;
const dirCache = new Map();
let renderLimit = 120, loadSeq = 0;
function sortItems(arr) {
  const k = S.sort;
  return arr.slice().sort((a, b) => {
    if (a.is_dir !== b.is_dir) return a.is_dir ? -1 : 1;
    if (k === 'size' && !a.is_dir) return b.size - a.size;
    if (k === 'date') return b.mtime - a.mtime;
    return a.name.localeCompare(b.name, undefined, {numeric: true, sensitivity: 'base'});
  });
}
async function loadDir(path, anim, fresh) {
  const seq = ++loadSeq;
  if (tab !== 'files') switchTab('files');
  const key = path + '|' + (S.hidden ? 1 : 0);
  const cached = dirCache.get(key);
  if (anim === undefined) anim = (path.startsWith(cwd + '/') || cwd === '/' && path !== '/') ? 'push' : (cwd.startsWith(path + '/') || path === '/') ? 'pop' : 'none';
  if (path === cwd) anim = 'none';
  if (cached && !fresh) applyDir(cached, anim); else if (!items.length || path !== cwd) showSkeleton();
  const d = await api('/api/list?path=' + enc(path) + '&hidden=' + (S.hidden ? 1 : 0));
  if (seq !== loadSeq) return;
  if (d.error) { toast(d.error, true); if (!cached) applyDir({path: cwd, parent: parentDir, items: items, thumbs: CAP}, 'none'); return; }
  const same = cached && cached.path === d.path && JSON.stringify(cached.items) === JSON.stringify(d.items);
  dirCache.set(key, d); if (dirCache.size > 40) dirCache.delete(dirCache.keys().next().value);
  if (!same || !cached) applyDir(d, cached && !fresh ? 'none' : anim);
  statsPill(d);
}
function statsPill(d) { if (d.disk_free) $('sysStats').textContent = d.disk_free + ' free, CPU ' + Math.round(d.cpu) + '%' + (d.bat != null ? ', ' + d.bat + '%' : ''); }
function refresh(manual) { dirCache.clear(); loadDir(cwd, 'none', true); if (manual) hap(8); }
function showSkeleton() { const l = $('fileList'); l.className = 'list'; l.innerHTML = '<div class="skel"></div>'.repeat(7); }
function applyDir(d, anim) {
  cwd = d.path; termCwd = cwd; parentDir = d.parent; items = sortItems(d.items); if (d.thumbs) CAP = d.thumbs; renderLimit = 120;
  renderBreadcrumbs(); renderList(anim); renderQuick();
  $('quickFilter').value = '';
}
function renderBreadcrumbs() {
  const box = $('breadcrumbs'); box.innerHTML = '';
  const mk = (txt, target, curr) => { const c = document.createElement('span'); c.className = 'crumb' + (curr ? ' curr' : ''); c.textContent = txt; c.onclick = () => { hap(6); loadDir(target); }; return c; };
  box.appendChild(mk('/', '/', cwd === '/'));
  if (cwd !== '/') {
    const parts = cwd.split('/').filter(Boolean); let acc = '';
    parts.forEach((p, i) => { acc += '/' + p; const s = document.createElement('span'); s.className = 'sep'; s.textContent = '>'; box.appendChild(s); box.appendChild(mk(p, acc, i === parts.length - 1)); });
  }
  box.scrollLeft = box.scrollWidth;
}
function renderList(anim) {
  const list = $('fileList'); const grid = S.view === 'grid';
  list.className = 'list' + (grid ? ' grid' : '');
  list.innerHTML = '';
  if (anim === 'push' || anim === 'pop') { void list.offsetWidth; list.classList.add(anim); }
  const frag = document.createDocumentFragment();
  if (cwd !== '/') {
    const up = document.createElement('div'); up.className = grid ? 'tile' : 'swrap';
    up.innerHTML = grid ? '<div class="thumb ic-dir">' + ic('up') + '</div><div class="tn">..</div>' : '<div class="row"><div class="row-main"><div class="ico ic-dir">' + ic('up') + '</div><div class="meta"><div class="fname">..</div><div class="fsub">Parent folder</div></div></div></div>';
    up.onclick = () => { hap(6); loadDir(parentDir, 'pop'); };
    frag.appendChild(up);
  }
  if (cwd === TRASH && items.length) {
    const eb = document.createElement('button'); eb.className = 'qbtn danger'; eb.style.cssText = 'grid-column:1/-1;justify-content:center;padding:11px';
    eb.innerHTML = ic('trash') + 'Empty Trash'; eb.onclick = () => confirmSheet('Empty Trash?', 'All items will be deleted forever.', 'Empty', async () => { const r = await api('/api/emptytrash', {}); toast(r.ok ? 'Trash emptied' : (r.error || 'Failed'), !r.ok); refresh(); });
    frag.appendChild(eb);
  }
  items.slice(0, renderLimit).forEach(it => frag.appendChild(grid ? mkTile(it) : mkRow(it)));
  if (items.length > renderLimit) { const mb = document.createElement('button'); mb.className = 'qbtn'; mb.style.cssText = 'grid-column:1/-1;margin:8px auto;padding:10px 18px'; mb.textContent = 'Show more (' + (items.length - renderLimit) + ' left)'; mb.onclick = () => { renderLimit += 200; renderList('none'); }; frag.appendChild(mb); }
  if (!items.length) { const e = document.createElement('div'); e.className = 'empty'; e.textContent = 'Empty folder. Tap + to upload or create.'; frag.appendChild(e); }
  list.appendChild(frag);
  if (selMode) markSel();
}
function mkRow(it) {
  const w = document.createElement('div'); w.className = 'swrap'; w.dataset.name = it.name.toLowerCase(); w.dataset.path = it.path;
  w.innerHTML = '<div class="row"><div class="chk"></div><div class="row-main"><div class="ico"></div><div class="meta"><div class="fname"></div><div class="fsub"></div></div></div><button class="dots" aria-label="More">' + ic('more') + '</button></div>';
  fillIco(w.querySelector('.ico'), it);
  w.querySelector('.fname').textContent = it.name;
  w.querySelector('.fsub').textContent = (it.is_dir ? 'Folder' : fmtSize(it.size)) + ' - ' + ago(it.mtime);
  w.querySelector('.dots').onclick = e => { e.stopPropagation(); openItemSheet(it); };
  bindGestures(w, it, true);
  return w;
}
function mkTile(it) {
  const w = document.createElement('div'); w.className = 'tile'; w.dataset.name = it.name.toLowerCase(); w.dataset.path = it.path;
  w.innerHTML = '<div class="thumb"></div><div class="tn"></div><div class="chk"></div><button class="dots" aria-label="More">' + ic('more') + '</button>';
  fillIco(w.querySelector('.thumb'), it);
  w.querySelector('.tn').textContent = it.name;
  w.querySelector('.dots').onclick = e => { e.stopPropagation(); openItemSheet(it); };
  bindGestures(w, it, false);
  return w;
}
function ensureAct(w, it) {
  if (w.querySelector('.swact')) return;
  const a = document.createElement('div'); a.className = 'swact';
  a.innerHTML = '<button class="sa sa-ren">Rename</button><button class="sa sa-del">Delete</button>';
  a.querySelector('.sa-ren').onclick = e => { e.stopPropagation(); closeOpenRow(); selectedItem = it; sheetRename(); };
  a.querySelector('.sa-del').onclick = e => { e.stopPropagation(); closeOpenRow(); askDelete([it.path], '"' + it.name + '"'); };
  w.appendChild(a);
}
let openRowEl = null;
function closeOpenRow() { if (openRowEl) { openRowEl.querySelector('.row').style.transform = ''; openRowEl = null; } }
let lastTouch = 0;
function bindGestures(w, it, swipe) {
  const row = swipe ? w.querySelector('.row') : null;
  let sx = 0, sy = 0, dx = 0, dir = '', lp = null, lpFired = false, swiped = false, base = 0;
  w.addEventListener('touchstart', e => {
    lastTouch = Date.now(); const t = e.touches[0]; sx = t.clientX; sy = t.clientY; dx = 0; dir = ''; lpFired = false; swiped = false;
    base = (openRowEl === w) ? -150 : 0;
    lp = setTimeout(() => { lpFired = true; hap(18); if (!selMode) enterSel(); toggleSel(it.path); }, 430);
  }, {passive: true});
  w.addEventListener('touchmove', e => {
    const t = e.touches[0]; dx = t.clientX - sx; const dy = t.clientY - sy;
    if (Math.abs(dx) > 9 || Math.abs(dy) > 9) clearTimeout(lp);
    if (!swipe || selMode) return;
    if (!dir && (Math.abs(dx) > 10 || Math.abs(dy) > 10)) dir = Math.abs(dx) > Math.abs(dy) ? 'h' : 'v';
    if (dir === 'h') {
      swiped = true; ensureAct(w, it); if (openRowEl && openRowEl !== w) closeOpenRow();
      row.classList.add('drag'); let x = base + dx; if (x > 0) x = x * .25; if (x < -150) x = -150 + (x + 150) * .3;
      row.style.transform = 'translateX(' + x + 'px)';
    }
  }, {passive: true});
  const end = () => {
    clearTimeout(lp);
    if (swipe && dir === 'h') {
      row.classList.remove('drag');
      if (base + dx < -60) { row.style.transform = 'translateX(-150px)'; openRowEl = w; hap(10); } else { row.style.transform = ''; if (openRowEl === w) openRowEl = null; }
    }
  };
  w.addEventListener('touchend', end); w.addEventListener('touchcancel', end);
  w.addEventListener('click', () => {
    if (lpFired) { lpFired = false; return; }
    if (swiped) { swiped = false; return; }
    if (openRowEl) { closeOpenRow(); return; }
    if (selMode) { toggleSel(it.path); hap(6); return; }
    hap(6); openItem(it);
  });
  w.addEventListener('contextmenu', e => { e.preventDefault(); if (Date.now() - lastTouch > 1500) openItemSheet(it); });
}
function openItem(it) {
  if (it.is_dir) { loadDir(it.path); return; }
  const k = kindOf(it.name);
  if (k === 'img' || k === 'vid' || k === 'aud') { openLB(it); return; }
  if (isText(it.name) && it.size < 1048576) { openEditor(it.path, it.name); return; }
  window.open('/view?path=' + enc(it.path), '_blank');
}
function toggleHidden() { S.hidden = !S.hidden; saveS(); applySettings(); dirCache.clear(); loadDir(cwd, 'none', true); hap(8); }
function toggleView() { S.view = S.view === 'grid' ? 'list' : 'grid'; saveS(); applySettings(); renderList('none'); hap(8); }
function cycleSort() { S.sort = ({name:'size', size:'date', date:'name'})[S.sort]; saveS(); applySettings(); items = sortItems(items); renderList('none'); hap(8); }
function filterRows() {
  const q = $('quickFilter').value.toLowerCase();
  if (q && items.length > renderLimit) { renderLimit = items.length; renderList('none'); }
  document.querySelectorAll('#fileList [data-name]').forEach(r => { r.style.display = r.dataset.name.includes(q) ? '' : 'none'; });
}

function enterSel() { selMode = true; document.body.classList.add('selmode'); closeOpenRow(); $('filesTools').style.display = 'none'; $('selTools').style.display = 'flex'; }
function exitSel() { selMode = false; selected.clear(); document.body.classList.remove('selmode'); markSel(); $('filesTools').style.display = 'block'; $('selTools').style.display = 'none'; }
function toggleSel(p) { if (selected.has(p)) selected.delete(p); else selected.add(p); markSel(); if (!selected.size) exitSel(); }
function selAll() { items.forEach(i => selected.add(i.path)); markSel(); hap(10); }
function markSel() {
  document.querySelectorAll('#fileList [data-path]').forEach(r => r.classList.toggle('sel', selected.has(r.dataset.path)));
  $('selCount').textContent = selected.size + ' selected';
}
function selClip(op) { fsClip = {op, paths: [...selected]}; toast((op === 'copy' ? 'Copied ' : 'Cut ') + fsClip.paths.length + ' item(s)'); exitSel(); renderQuick(); }
function selZip() { zipDownload([...selected]); exitSel(); }
function selDelete() { const p = [...selected]; askDelete(p, p.length + ' item(s)'); }
function zipDownload(paths) { toast('Preparing zip'); dl('/zip?' + paths.map(p => 'p=' + enc(p)).join('&')); }

function openItemSheet(it) {
  selectedItem = it; $('sheetTitle').textContent = it.name;
  $('sheetSub').textContent = (it.is_dir ? 'Folder' : fmtSize(it.size)) + ' - modified ' + ago(it.mtime);
  $('shOpenT').textContent = it.is_dir ? 'Open folder' : 'Open / preview';
  $('shEdit').style.display = !it.is_dir && it.size < 2097152 ? 'flex' : 'none';
  $('shShare').style.display = !it.is_dir && navigator.share ? 'flex' : 'none';
  $('shPin').style.display = it.is_dir ? 'flex' : 'none';
  $('shPinT').textContent = S.favs.includes(it.path) ? 'Unpin from quick bar' : 'Pin to quick bar';
  $('shDelT').textContent = inTrash(it.path) ? 'Delete forever' : 'Move to Trash';
  openSheet('itemSheet');
}
function sheetOpen() { const it = selectedItem; closeSheets(); if (it) openItem(it); }
function sheetEdit() { const it = selectedItem; closeSheets(); if (it) openEditor(it.path, it.name); }
function sheetDownload() { const it = selectedItem; closeSheets(); if (!it) return; if (it.is_dir) zipDownload([it.path]); else dl('/download?path=' + enc(it.path)); }
function sheetClip(op) { fsClip = {op, paths: [selectedItem.path]}; closeSheets(); toast((op === 'copy' ? 'Copied' : 'Cut') + '. Open target folder and Paste'); renderQuick(); }
function sheetPin() { const p = selectedItem.path; closeSheets(); if (S.favs.includes(p)) S.favs = S.favs.filter(f => f !== p); else S.favs.push(p); saveS(); renderQuick(); toast(S.favs.includes(p) ? 'Pinned' : 'Unpinned'); }
function sheetRename() { const it = selectedItem; openPrompt('Rename', 'New name', it.name, 'Rename', async n => { const d = await api('/api/rename', {path: it.path, name: n}); if (d.ok) { toast('Renamed'); refresh(); } else toast(d.error || 'Failed', true); }); }
function sheetDelete() { const it = selectedItem; closeSheets(); setTimeout(() => askDelete([it.path], '"' + it.name + '"'), 120); }
async function sheetSize() { const it = selectedItem; closeSheets(); toast('Calculating'); const d = await api('/api/du?path=' + enc(it.path)); toast(d.error || (it.name + ': ' + fmtSize(d.bytes)), !!d.error); }
function sheetTerm() { const it = selectedItem; closeSheets(); termCwd = it.is_dir ? it.path : cwd; termPendingCd = termCwd; switchTab('term'); }
function copyPath() { const p = selectedItem.path; closeSheets(); (navigator.clipboard ? navigator.clipboard.writeText(p) : Promise.reject()).then(() => toast('Path copied')).catch(() => toast(p)); }
async function sheetShare() {
  const it = selectedItem; closeSheets(); if (!it || it.is_dir || !navigator.share) return;
  if (it.size > 100 * 1048576) { toast('File too large to share (100 MB max)', true); return; }
  toast('Preparing');
  try {
    const b = await (await fetch('/view?path=' + enc(it.path))).blob(); const f = new File([b], it.name, {type: b.type});
    if (navigator.canShare && navigator.canShare({files: [f]})) await navigator.share({files: [f], title: it.name}); else toast('This file type cannot be shared', true);
  } catch (e) {}
}
function askDelete(paths, label) {
  const perm = paths.every(inTrash);
  confirmSheet(perm ? 'Delete ' + label + ' forever?' : 'Move ' + label + ' to Trash?', perm ? 'This is permanent and cannot be undone.' : 'You can restore it later from Trash.', perm ? 'Delete forever' : 'Move to Trash', async () => {
    const d = await api('/api/delete', {paths, perm}); if (d.ok) { toast(perm ? 'Deleted' : 'Moved to Trash'); hap(20); exitSel(); refresh(); } else toast(d.error || 'Delete failed', true);
  });
}
async function mk(type, name) { const d = await api(type === 'file' ? '/api/mkfile' : '/api/mkdir', {dir: cwd, name}); if (d.ok) { toast('Created ' + name); await loadDir(cwd, 'none', true); if (type === 'file') openEditor(d.path, name); } else toast(d.error || 'Failed', true); }
async function pasteHere() {
  if (!fsClip) return; toast('Working');
  const d = await api('/api/paste', {op: fsClip.op, paths: fsClip.paths, dest: cwd});
  if (d.ok) { toast((fsClip.op === 'copy' ? 'Pasted ' : 'Moved ') + d.count + ' item(s)'); if (fsClip.op === 'move') fsClip = null; refresh(); renderQuick(); } else toast(d.error || 'Failed', true);
}

function pickGallery() { closeFab(); $('galleryInput').click(); }
function pickAnyFile() { closeFab(); $('anyFileInput').click(); }
async function uploadFiles(fl) {
  const files = [...fl]; if (!files.length) return;
  openSheet('uploadSheet', true);
  const total = files.reduce((a, f) => a + f.size, 0) || 1; let before = 0; const t0 = performance.now(); let ok = 0;
  for (let n = 0; n < files.length; n++) {
    const f = files[n];
    $('upTitle').textContent = 'Uploading ' + (n + 1) + '/' + files.length + ' - ' + f.name;
    await new Promise(res => {
      const fd = new FormData(); fd.append('files', f, f.name);
      const x = new XMLHttpRequest(); x.open('POST', '/upload?path=' + enc(cwd)); x.setRequestHeader('X-Requested-With', 'x');
      x.upload.onprogress = e => {
        const sent = before + e.loaded; const pct = Math.min(100, Math.round(sent / total * 100)); const sp = sent / Math.max(.2, (performance.now() - t0) / 1000);
        $('upBar').style.width = pct + '%'; $('upStat').textContent = pct + '% - ' + fmtSize(sent) + ' / ' + fmtSize(total) + ' - ' + fmtRate(sp);
      };
      x.onload = () => { if (x.status === 200) ok++; res(); }; x.onerror = () => res(); x.send(fd);
    });
    before += f.size;
  }
  sheetLock = false; closeSheets(true); toast('Uploaded ' + ok + '/' + files.length, ok !== files.length); hap(20); refresh();
}
let dragDepth = 0;
addEventListener('dragenter', e => { if (tab === 'files' && e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { dragDepth++; $('dropzone').classList.add('show'); } });
addEventListener('dragleave', () => { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) $('dropzone').classList.remove('show'); });
addEventListener('dragover', e => e.preventDefault());
addEventListener('drop', e => { e.preventDefault(); dragDepth = 0; $('dropzone').classList.remove('show'); if (tab === 'files' && e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files); });

let editingPath = '', edFontSize = 13.5, edIsDirty = false;
async function openEditor(path, name) {
  const d = await api('/api/read?path=' + enc(path)); if (d.error) { toast(d.error, true); return; }
  editingPath = path; $('edFileName').textContent = name; $('edContent').value = d.content; edDirty(false); edPos();
  $('edInfo').textContent = fmtSize(d.content.length) + ' - ' + d.content.split('\n').length + ' lines';
  $('editorModal').classList.add('show');
}
function edDirty(v) { edIsDirty = v; $('edFileName').classList.toggle('dirty', v); }
function edPos() { const t = $('edContent'); const pre = t.value.slice(0, t.selectionStart); const ln = pre.split('\n'); $('edPos').textContent = 'Ln ' + ln.length + ', Col ' + (ln[ln.length - 1].length + 1); }
function edFont(d) { edFontSize = Math.max(10, Math.min(24, edFontSize + d)); $('edContent').style.fontSize = edFontSize + 'px'; }
function edKey(e) {
  if (e.key === 'Tab') { e.preventDefault(); const t = e.target, s = t.selectionStart; t.value = t.value.slice(0, s) + '  ' + t.value.slice(t.selectionEnd); t.selectionStart = t.selectionEnd = s + 2; edDirty(true); }
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') { e.preventDefault(); saveEditor(); }
}
function closeEditor() {
  const go = () => { $('editorModal').classList.remove('show'); editingPath = ''; };
  if (edIsDirty) confirmSheet('Discard changes?', 'You have unsaved edits.', 'Discard', go); else go();
}
async function saveEditor() {
  if (!editingPath) return; const d = await api('/api/save', {path: editingPath, content: $('edContent').value});
  if (d.ok) { toast('Saved'); hap(14); edDirty(false); refresh(); } else toast(d.error || 'Save failed', true);
}

let lbList = [], lbIdx = 0, lbZ = 1, lbTx = 0, lbTy = 0;
function openLB(it) {
  lbList = items.filter(i => !i.is_dir && ['img', 'vid', 'aud'].includes(kindOf(i.name)));
  lbIdx = lbList.findIndex(i => i.path === it.path); if (lbIdx < 0) { lbList = [it]; lbIdx = 0; }
  $('lb').classList.add('show'); $('lb').classList.remove('hideui'); lbShow();
}
function lbShow() {
  const it = lbList[lbIdx], st = $('lbStage'); st.innerHTML = ''; lbZ = 1; lbTx = lbTy = 0;
  const url = '/view?path=' + enc(it.path), k = kindOf(it.name); let el;
  if (k === 'img') { el = document.createElement('img'); el.src = url; el.draggable = false; el.decoding = 'async'; }
  else if (k === 'vid') { el = document.createElement('video'); el.src = url; el.controls = true; el.autoplay = true; el.playsInline = true; }
  else { el = document.createElement('audio'); el.src = url; el.controls = true; el.autoplay = true; }
  st.appendChild(el); $('lbName').textContent = it.name; $('lbCount').textContent = (lbIdx + 1) + ' / ' + lbList.length;
  const nx = lbList[lbIdx + 1]; if (nx && kindOf(nx.name) === 'img') { const p = new Image(); p.src = '/view?path=' + enc(nx.path); }
}
function lbStep(d) { const n = lbIdx + d; if (n < 0 || n >= lbList.length) { hap(5); return; } lbIdx = n; lbShow(); hap(8); }
function closeLB() { $('lb').classList.remove('show'); $('lbStage').innerHTML = ''; $('lbBg').style.opacity = ''; }
function lbDownload() { dl('/download?path=' + enc(lbList[lbIdx].path)); }
(function() {
  const lb = $('lb'), st = $('lbStage'); let mode = '', sx = 0, sy = 0, dx = 0, dy = 0, lastTap = 0, d0 = 0, z0 = 1, moved = false;
  const img = () => st.querySelector('img');
  const apply = anim => { const m = img(); if (!m) return; m.style.transition = anim ? 'transform .25s cubic-bezier(.2,.8,.2,1)' : 'none'; m.style.transform = 'translate(' + lbTx + 'px,' + lbTy + 'px) scale(' + lbZ + ')'; };
  lb.addEventListener('touchstart', e => {
    if (e.target.closest('.lb-top,.lb-bot,.lb-nav') || e.target.tagName === 'VIDEO' || e.target.tagName === 'AUDIO') { mode = 'skip'; return; }
    moved = false;
    if (e.touches.length === 2) { mode = 'pinch'; d0 = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY); z0 = lbZ; return; }
    const t = e.touches[0]; sx = t.clientX; sy = t.clientY; dx = dy = 0; mode = lbZ > 1 ? 'pan' : '';
  }, {passive: true});
  lb.addEventListener('touchmove', e => {
    if (mode === 'skip') return;
    if (mode === 'pinch' && e.touches.length === 2) { const d = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY); lbZ = Math.max(1, Math.min(5, z0 * d / d0)); apply(false); moved = true; return; }
    const t = e.touches[0]; dx = t.clientX - sx; dy = t.clientY - sy; if (Math.abs(dx) > 6 || Math.abs(dy) > 6) moved = true;
    if (mode === 'pan') { lbTx += dx; lbTy += dy; sx = t.clientX; sy = t.clientY; dx = dy = 0; apply(false); return; }
    if (!mode && (Math.abs(dx) > 10 || Math.abs(dy) > 10)) mode = Math.abs(dx) > Math.abs(dy) ? 'h' : 'v';
    const m = st.firstElementChild;
    if (mode === 'h' && m) { m.style.transition = 'none'; m.style.transform = 'translateX(' + dx + 'px)'; }
    if (mode === 'v' && m) { m.style.transition = 'none'; m.style.transform = 'translateY(' + dy + 'px) scale(' + Math.max(.6, 1 - Math.abs(dy) / 900) + ')'; $('lbBg').style.opacity = Math.max(.1, 1 - Math.abs(dy) / 400); }
  }, {passive: true});
  lb.addEventListener('touchend', () => {
    if (mode === 'skip') { mode = ''; return; }
    const m = st.firstElementChild, back = 'transform .25s cubic-bezier(.2,.8,.2,1)';
    if (mode === 'pinch') { if (lbZ < 1.05) { lbZ = 1; lbTx = lbTy = 0; } apply(true); mode = ''; return; }
    if (mode === 'h') { if (Math.abs(dx) > 70) lbStep(dx < 0 ? 1 : -1); else if (m) { m.style.transition = back; m.style.transform = ''; } }
    else if (mode === 'v') { if (Math.abs(dy) > 110) closeLB(); else if (m) { m.style.transition = back; m.style.transform = ''; } $('lbBg').style.opacity = ''; }
    else if (!moved && mode !== 'pan') {
      const now = Date.now();
      if (now - lastTap < 300 && img()) { if (lbZ > 1) { lbZ = 1; lbTx = lbTy = 0; } else { lbZ = 2.4; lbTx = -(sx - innerWidth / 2) * 1.2; lbTy = -(sy - innerHeight / 2) * 1.2; } apply(true); hap(10); lastTap = 0; }
      else { lastTap = now; setTimeout(() => { if (lastTap === now) lb.classList.toggle('hideui'); }, 310); }
    }
    mode = '';
  });
})();

let searchMode = 'name', searchAll = false, searchSeq = 0, liveT = 0;
function setSearchMode(m) {
  searchMode = m; hap(7);
  $('segInd').style.transform = 'translateX(' + (m === 'name' ? 0 : 100) + '%)';
  $('modeName').classList.toggle('active', m === 'name'); $('modeContent').classList.toggle('active', m === 'content');
  $('deepQuery').placeholder = m === 'name' ? 'Search filenames' : 'Search text inside files';
  if ($('deepQuery').value) runDeepSearch();
}
function toggleSearchScope() { searchAll = !searchAll; updateScopeLabel(); hap(7); if ($('deepQuery').value) runDeepSearch(); }
function updateScopeLabel() { $('searchScopeLabel').textContent = searchAll ? HOME : cwd; $('scopeToggleBtn').textContent = searchAll ? 'Use current folder' : 'Search Shared'; }
function liveSearch() { clearTimeout(liveT); if (searchMode === 'name') liveT = setTimeout(runDeepSearch, 280); }
function hl(el, text, q) {
  const i = q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1; if (i < 0) { el.textContent = text; return; }
  el.append(text.slice(0, i)); const m = document.createElement('mark'); m.textContent = text.slice(i, i + q.length); el.append(m, text.slice(i + q.length));
}
function renderHits(d, q, label) {
  const box = $('searchResults'); box.innerHTML = '';
  if (!d.results || !d.results.length) { box.innerHTML = '<div class="empty">No matches found.</div>'; return; }
  const h = document.createElement('div'); h.style.cssText = 'font-size:12px;color:#8a94a6;margin-bottom:8px'; h.textContent = label || (d.results.length + ' match(es) in ' + d.ms + ' ms - ' + d.engine); box.appendChild(h);
  d.results.forEach(hit => {
    const it = {name: hit.path.split('/').pop(), path: hit.path, is_dir: hit.is_dir, size: hit.size || 0, mtime: hit.mtime || 0};
    const c = document.createElement('div'); c.className = 'hit-card';
    c.innerHTML = '<div class="ico"></div><div class="hit-body"><div class="hit-path"></div></div>';
    fillIco(c.querySelector('.ico'), it);
    c.querySelector('.hit-path').textContent = hit.path + (hit.line ? ' : ' + hit.line : '') + (hit.mtime ? '  (' + ago(hit.mtime) + ')' : '');
    if (hit.snippet) { const s = document.createElement('div'); s.className = 'hit-snip'; hl(s, hit.snippet, q); c.querySelector('.hit-body').appendChild(s); }
    c.onclick = () => { hap(6); if (hit.is_dir) loadDir(hit.path); else openItem(it); };
    box.appendChild(c);
  });
}
async function runDeepSearch() {
  const q = $('deepQuery').value.trim(); const box = $('searchResults'); if (!q) { box.innerHTML = ''; return; }
  const seq = ++searchSeq; box.innerHTML = '<div class="skel" style="margin-bottom:8px"></div><div class="skel"></div>';
  const d = await api('/api/search?mode=' + searchMode + '&base=' + enc(searchAll ? HOME : cwd) + '&q=' + enc(q)); if (seq !== searchSeq) return;
  renderHits(d, q);
}
async function showRecent() {
  switchTab('search'); updateScopeLabel(); const box = $('searchResults'); box.innerHTML = '<div class="skel" style="margin-bottom:8px"></div><div class="skel"></div>';
  const seq = ++searchSeq; const d = await api('/api/search?mode=recent&base=' + enc(HOME)); if (seq !== searchSeq) return;
  renderHits(d, '', 'Recently changed files in Shared');
}

let termPendingCd = null, TS = [], TA = null, ctrlOn = false, altOn = false, tLibP = null, tvInit = false;
let TF = parseInt(localStorage.getItem('lapcloudfont')) || (innerWidth < 500 ? 9 : 13);
const XV = 'https://cdn.jsdelivr.net/npm/';
function loadCss(urls) { return new Promise(res => { let i = 0; (function n() { if (i >= urls.length) return res(); const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = urls[i++]; l.onload = res; l.onerror = () => { l.remove(); n(); }; document.head.appendChild(l); })(); }); }
function loadJs(urls) { return new Promise((res, rej) => { let i = 0; (function n() { if (i >= urls.length) return rej(new Error('load')); const s = document.createElement('script'); s.src = urls[i++]; s.onload = res; s.onerror = () => { s.remove(); n(); }; document.head.appendChild(s); })(); }); }
function termLib() {
  if (!tLibP) tLibP = Promise.all([loadCss(['/vendor/xterm.css', XV + '@xterm/xterm@5.5.0/css/xterm.css']),
    loadJs(['/vendor/xterm.js', XV + '@xterm/xterm@5.5.0/lib/xterm.js']).then(() => loadJs(['/vendor/addon-fit.js', XV + '@xterm/addon-fit@0.10.0/lib/addon-fit.js']))]).catch(e => { tLibP = null; throw e; });
  return tLibP;
}
const newSid = () => 't' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
const shq = p => "'" + p.replace(/'/g, "'\\''") + "'";
function persistSess() { try { localStorage.setItem('lapcloudterms', JSON.stringify(TS.map(s => s.sid))); } catch (e) {} }
function wsSend(s, o) { if (s.ws && s.ws.readyState === 1) s.ws.send(JSON.stringify(o)); }
function termSend(txt) { if (TA) wsSend(TA, {t: 'i', d: txt}); }
let fitT = 0;
function safeFit() { clearTimeout(fitT); fitT = setTimeout(() => { if (TA && tab === 'term' && TA.el.offsetWidth > 20) { try { TA.fit.fit(); TA.term.refresh(0, TA.term.rows - 1); } catch (e) {} } }, 60); }
function termLayout() {
  const w = $('termWrap'); if (!w || tab !== 'term') return;
  const vv = window.visualViewport, vh = vv ? vv.height : innerHeight, off = vv ? vv.offsetTop : 0;
  const bar = document.querySelector('.tab-bar'), kb = document.body.classList.contains('kb');
  const top = w.getBoundingClientRect().top - off, rsv = kb ? 4 : (bar ? bar.offsetHeight + 16 : 70);
  w.style.height = Math.max(180, vh - top - rsv) + 'px';
  safeFit();
}
if (window.visualViewport) { visualViewport.addEventListener('resize', termLayout); visualViewport.addEventListener('scroll', () => { if (tab === 'term') window.scrollTo(0, 0); }); }
addEventListener('resize', termLayout); addEventListener('orientationchange', () => setTimeout(termLayout, 250));
function paintTabs() {
  const b = $('termTabs'); b.innerHTML = '';
  TS.forEach((s, i) => {
    const t = document.createElement('div'); t.className = 'tt' + (s === TA ? ' on' : '');
    t.innerHTML = '<span class="dot ' + (s.up ? 'up' : 'wait') + '"></span>' + (i + 1) + (s === TA ? '<span class="x">&times;</span>' : '');
    t.onclick = e => { if (e.target.classList.contains('x')) { termClose(s); } else { termActivate(s); } };
    b.appendChild(t);
  });
  const p = document.createElement('div'); p.className = 'tt'; p.textContent = '+'; p.onclick = () => { if (TS.length >= 8) return toast('Max 8 sessions', true); termActivate(termOpen(newSid())); hap(8); }; b.appendChild(p);
}
function termActivate(s) {
  TA = s; TS.forEach(x => x.el.style.display = x === s ? 'block' : 'none'); paintTabs();
  requestAnimationFrame(() => { try { s.fit.fit(); } catch (e) {} s.term.focus(); });
}
function termClose(s) {
  wsSend(s, {t: 'k'}); s.closed = true; try { s.ws.close(); } catch (e) {} s.term.dispose(); s.el.remove();
  TS = TS.filter(x => x !== s); persistSess();
  if (!TS.length) termActivate(termOpen(newSid())); else termActivate(TS[Math.max(0, TS.length - 1)]);
}
function termOpen(sid) {
  $('termMsg').style.display = 'none';
  const el = document.createElement('div'); el.className = 'tscr'; $('termHost').appendChild(el);
  const term = new Terminal({fontSize: TF, fontFamily: 'ui-monospace, "SF Mono", Menlo, Consolas, "DejaVu Sans Mono", monospace', cursorBlink: true, scrollback: 5000, lineHeight: 1, letterSpacing: 0, allowProposedApi: true, macOptionIsMeta: true, convertEol: false,
    theme: {background: '#04060a', foreground: '#e2e8f0', cursor: '#38BDF8', selectionBackground: 'rgba(56,189,248,.35)', black: '#475569', red: '#ef4444', green: '#22c55e', yellow: '#eab308', blue: '#3b82f6', magenta: '#a855f7', cyan: '#06b6d4', white: '#e2e8f0', brightBlack: '#94a3b8', brightRed: '#f87171', brightGreen: '#4ade80', brightYellow: '#facc15', brightBlue: '#60a5fa', brightMagenta: '#c084fc', brightCyan: '#22d3ee', brightWhite: '#ffffff'}});
  const fit = new FitAddon.FitAddon(); term.loadAddon(fit); term.open(el);
  const ta = term.textarea; if (ta) { ta.setAttribute('autocorrect', 'off'); ta.setAttribute('autocapitalize', 'off'); ta.setAttribute('spellcheck', 'false'); ta.setAttribute('enterkeyhint', 'send'); }
  const s = {sid, el, term, fit, ws: null, tries: 0, up: false, closed: false, dead: false};
  term.onData(d => termInput(s, d));
  term.onResize(z => wsSend(s, {t: 'r', c: z.cols, r: z.rows}));
  term.attachCustomKeyEventHandler(e => {
    if (e.type === 'keydown' && e.ctrlKey && e.shiftKey && e.code === 'KeyC') { termCopy(); return false; }
    if (e.type === 'keydown' && e.ctrlKey && e.shiftKey && e.code === 'KeyV') { termPaste(); return false; }
    return true;
  });
  let pd = 0;
  el.addEventListener('touchstart', e => { if (e.touches.length === 2) pd = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY); }, {passive: true});
  el.addEventListener('touchmove', e => { if (e.touches.length === 2 && pd) { const d = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY); if (Math.abs(d - pd) > 28) { setFont(TF + (d > pd ? 1 : -1)); pd = d; } } }, {passive: true});
  el.addEventListener('touchend', () => { pd = 0; }, {passive: true});
  TS.push(s); persistSess(); termConnect(s); paintTabs(); return s;
}
function termConnect(s) {
  if (s.closed) return;
  const d = s.fit.proposeDimensions() || {cols: 80, rows: 24};
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/term?sid=' + s.sid + '&cols=' + d.cols + '&rows=' + d.rows + '&cwd=' + encodeURIComponent(termCwd));
  ws.binaryType = 'arraybuffer'; s.ws = ws;
  ws.onopen = () => { s.tries = 0; s.up = true; paintTabs(); if (s === TA) { try { s.fit.fit(); } catch (e) {} } wsSend(s, {t: 'r', c: s.term.cols, r: s.term.rows}); };
  ws.onmessage = ev => {
    if (typeof ev.data === 'string') {
      let m; try { m = JSON.parse(ev.data); } catch (e) { return; }
      if (m.t === 'ready') s.term.reset();
      else if (m.t === 'exit') { s.dead = true; s.term.write('\r\n\x1b[2m[shell exited (' + m.code + ') - tap x to close]\x1b[0m\r\n'); }
      else if (m.t === 'taken') { s.closed = true; s.term.write('\r\n\x1b[2m[session opened in another window]\x1b[0m\r\n'); }
    } else s.term.write(new Uint8Array(ev.data));
  };
  ws.onclose = () => {
    s.up = false; paintTabs(); if (s.dead || s.closed) return; s.tries++;
    if (s.tries === 3) fetch('/api/stats').then(r => { if (r.status === 401) location.reload(); }).catch(() => {});
    setTimeout(() => termConnect(s), Math.min(6000, 250 * s.tries * s.tries));
  };
}
function termInput(s, d) {
  if (ctrlOn && d.length === 1) { const c = d.toUpperCase().charCodeAt(0); if (c >= 64 && c <= 95) d = String.fromCharCode(c - 64); else if (d === ' ') d = '\0'; setMod('ctrl', false); }
  if (altOn) { d = '\x1b' + d; setMod('alt', false); }
  wsSend(s, {t: 'i', d});
}
function setMod(k, v) { if (k === 'ctrl') ctrlOn = v; else altOn = v; document.querySelectorAll('.tk[data-m="' + k + '"]').forEach(b => b.classList.toggle('on', v)); }
function setFont(n) { TF = Math.max(8, Math.min(24, n)); try { localStorage.setItem('lapcloudfont', TF); } catch (e) {} TS.forEach(s => { s.term.options.fontSize = TF; }); if (TA) try { TA.fit.fit(); } catch (e) {} }
function bufText(t) { const b = t.buffer.active, o = []; for (let i = Math.max(0, b.length - 200); i < b.length; i++) { const l = b.getLine(i); if (l) o.push(l.translateToString(true)); } return o.join('\n').replace(/\n+$/, ''); }
function termCopy() {
  if (!TA) return; const sel = TA.term.getSelection() || bufText(TA.term);
  (navigator.clipboard ? navigator.clipboard.writeText(sel) : Promise.reject()).then(() => toast('Copied'), () => { const a = document.createElement('textarea'); a.value = sel; document.body.appendChild(a); a.select(); try { document.execCommand('copy'); toast('Copied'); } catch (e) { toast('Copy failed', true); } a.remove(); });
}
function termPaste() { if (!TA) return; if (!navigator.clipboard || !navigator.clipboard.readText) return toast('Paste needs HTTPS', true); navigator.clipboard.readText().then(t => { if (t) TA.term.paste(t); TA.term.focus(); }, () => toast('Clipboard blocked', true)); }
const KEYS = [['Paste', 'a:paste', 1], ['Copy', 'a:copy', 1], ['Esc', '\x1b'], ['Tab', '\t'], ['Ctrl', 'm:ctrl'], ['Alt', 'm:alt'], ['\u2191', 'c:A'], ['\u2193', 'c:B'], ['\u2190', 'c:D'], ['\u2192', 'c:C'], ['Home', 'c:H'], ['End', 'c:F'], ['PgUp', '\x1b[5~'], ['PgDn', '\x1b[6~'], ['Del', '\x1b[3~'], ['|', '|'], ['~', '~'], ['/', '/'], ['-', '-'], ['_', '_'], ['$', '$'], ['&', '&'], ['*', '*'], ['\\', '\\'], ['"', '"'], ["'", "'"], ['sep', ''],
  ['A-', 'a:fm'], ['A+', 'a:fp'], ['Clear', 'a:clear'], ['Cmds', 'a:chips'], ['Kbd', 'a:kb']];
function keyPress(k) {
  if (!TA) return; const [kind, v] = k.includes(':') && k.length > 2 && /^[mca]:/.test(k) ? [k[0], k.slice(2)] : ['t', k];
  if (kind === 'm') { setMod(v, !(v === 'ctrl' ? ctrlOn : altOn)); return; }
  if (kind === 'c') { const app = TA.term.modes && TA.term.modes.applicationCursorKeysMode; termInput(TA, '\x1b' + (app ? 'O' : '[') + v); return; }
  if (kind === 'a') {
    if (v === 'paste') termPaste(); else if (v === 'copy') termCopy(); else if (v === 'fm') setFont(TF - 1); else if (v === 'fp') setFont(TF + 1);
    else if (v === 'clear') { TA.term.clear(); termSend('\x0c'); } else if (v === 'chips') { const c = $('termChips'); c.style.display = c.style.display === 'none' ? 'flex' : 'none'; termLayout(); }
    else if (v === 'kb') { if (document.activeElement === TA.term.textarea) TA.term.textarea.blur(); else TA.term.focus(); }
    return;
  }
  termInput(TA, v);
}
function termKeysInit() {
  const bar = $('termKeys'); let rep = null, repT = null;
  KEYS.forEach((k, i) => { const b = document.createElement('div'); if (k[0] === 'sep') { b.className = 'tk sep'; } else { b.className = 'tk' + (k[2] ? ' big' : ''); b.textContent = k[0]; b.dataset.i = i; if (k[1].startsWith('m:')) b.dataset.m = k[1].slice(2); } bar.appendChild(b); });
  const stop = () => { clearTimeout(repT); clearInterval(rep); };
  bar.addEventListener('pointerdown', e => {
    const b = e.target.closest('.tk[data-i]'); if (!b) return; e.preventDefault(); const k = KEYS[b.dataset.i][1]; hap(6); keyPress(k);
    if (/^c:[A-D]$/.test(k)) { repT = setTimeout(() => { rep = setInterval(() => keyPress(k), 55); }, 380); }
  });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach(ev => bar.addEventListener(ev, stop));
  bar.addEventListener('mousedown', e => e.preventDefault());
}
async function termShow() {
  document.body.classList.add('term-on'); window.scrollTo(0, 0);
  if (!tvInit) { tvInit = true; termKeysInit(); new ResizeObserver(safeFit).observe($('termHost')); }
  termLayout();
  try { await termLib(); } catch (e) { $('termMsg').style.display = 'block'; $('termMsg').textContent = 'Could not load xterm.js. Laptop needs internet once to download it (check: journalctl -u lapcloud).'; tLibP = null; return; }
  if (!TS.length) { let ids = []; try { ids = JSON.parse(localStorage.getItem('lapcloudterms') || '[]'); } catch (e) {} if (!ids.length) ids = [newSid()]; ids.slice(0, 8).forEach(termOpen); termActivate(TS[0]); }
  else if (TA) termActivate(TA);
  termLayout();
  if (termPendingCd !== null) { const p = termPendingCd; termPendingCd = null; setTimeout(() => termSend('cd ' + shq(p) + '\r'), 350); }
}
function termHide() { document.body.classList.remove('term-on'); const w = $('termWrap'); if (w) w.style.height = ''; dirCache.clear(); setTimeout(() => { if (tab === 'files') refresh(); }, 60); }
async function runCmd(cmd) {
  if (tab !== 'term') switchTab('term');
  for (let i = 0; i < 40 && !(TA && TA.up); i++) await new Promise(r => setTimeout(r, 100));
  if (TA && TA.up) termSend(cmd + '\r'); else toast('Terminal not connected', true);
}
function clearTerm() { if (TA) TA.term.clear(); }
document.addEventListener('visibilitychange', () => { if (!document.hidden) TS.forEach(s => { if (!s.up && !s.closed && !s.dead && (!s.ws || s.ws.readyState > 1)) { s.tries = 0; termConnect(s); } }); });

function setGauge(id, vid, pct) {
  const g = $(id); g.style.strokeDashoffset = (163.4 * (1 - Math.max(0, Math.min(100, pct)) / 100)).toFixed(1);
  g.style.stroke = pct > 88 ? '#ff453a' : pct > 70 ? '#ff9f0a' : ''; $(vid).textContent = Math.round(pct);
}
function spark(cv, series, color, max, fill) {
  const dpr = devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight; if (!w) return;
  if (cv.width !== Math.round(w * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const x = cv.getContext('2d'); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
  const m = max || Math.max(1, ...series), n = series.length; if (n < 2) return;
  const pts = series.map((v, i) => [i * (w / (n - 1)), h - 3 - (v / m) * (h - 8)]);
  x.beginPath(); x.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < n; i++) { const mx = (pts[i - 1][0] + pts[i][0]) / 2, my = (pts[i - 1][1] + pts[i][1]) / 2; x.quadraticCurveTo(pts[i - 1][0], pts[i - 1][1], mx, my); }
  x.lineTo(pts[n - 1][0], pts[n - 1][1]); x.strokeStyle = color; x.lineWidth = 2; x.stroke();
  x.lineTo(w, h); x.lineTo(0, h); x.closePath(); const gr = x.createLinearGradient(0, 0, 0, h); gr.addColorStop(0, fill); gr.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = gr; x.fill();
}
let lastSys = null;
function drawSys() {
  const d = lastSys; if (!d) return; const c = getComputedStyle(document.body).getPropertyValue('--ac').trim();
  setGauge('gCpu', 'vCpu', d.cpu); setGauge('gMem', 'vMem', d.mem); setGauge('gDisk', 'vDisk', d.disk_pct);
  $('cpuTxt').textContent = d.cpu.toFixed(0) + '%, load ' + d.load.map(v => v.toFixed(2)).join(' ');
  $('rxTxt').textContent = fmtRate(d.rx); $('txTxt').textContent = fmtRate(d.tx); $('hostLbl').textContent = d.host;
  spark($('spCpu'), d.hist.cpu, 'rgb(' + c + ')', 100, 'rgba(' + c + ',.3)');
  const nmax = Math.max(1024, ...d.hist.rx, ...d.hist.tx);
  spark($('spNet'), d.hist.rx, '#34D399', nmax, 'rgba(52,211,153,.2)');
  const cv = $('spNet'), x = cv.getContext('2d'); const w = cv.clientWidth, h = cv.clientHeight, n = d.hist.tx.length;
  x.beginPath(); d.hist.tx.forEach((v, i) => { const px = i * (w / (n - 1)), py = h - 3 - (v / nmax) * (h - 8); i ? x.lineTo(px, py) : x.moveTo(px, py); }); x.strokeStyle = '#F472B6'; x.lineWidth = 2; x.stroke();
  const up = d.uptime; const ut = Math.floor(up / 86400) + 'd ' + Math.floor(up % 86400 / 3600) + 'h ' + Math.floor(up % 3600 / 60) + 'm';
  const info = [['UPTIME', ut], ['TEMP', d.temp != null ? d.temp.toFixed(0) + ' C' : 'n/a'], ['BATTERY', d.bat != null ? d.bat + '% ' + (d.bat_state || '') : 'n/a'], ['CORES', d.cores],
    ['RAM', fmtSize(d.mem_used) + ' / ' + fmtSize(d.mem_total)], ['DISK FREE', fmtSize(d.disk_free)], ['KERNEL', d.kernel], ['LOCAL TIME', new Date().toLocaleTimeString()]];
  $('infoGrid').innerHTML = info.map(i => '<div class="ibox"><b>' + i[0] + '</b><span>' + i[1] + '</span></div>').join('');
  const pl = $('procList'); pl.innerHTML = '';
  (d.procs || []).forEach(p => {
    const r = document.createElement('div'); r.className = 'proc';
    r.innerHTML = '<span class="pn"></span><span class="pv"></span><span class="pv" style="color:#94A3B8"></span><button class="px" aria-label="Kill">' + ic('x') + '</button>';
    r.children[0].textContent = p.comm + ' (' + p.pid + ')'; r.children[1].textContent = p.cpu.toFixed(1) + '%'; r.children[2].textContent = p.mem.toFixed(1) + 'm';
    r.children[3].onclick = () => confirmSheet('Kill ' + p.comm + '?', 'PID ' + p.pid + ' will receive SIGTERM.', 'Kill', async () => { const k = await api('/api/killpid', {pid: p.pid}); toast(k.ok ? 'Signal sent' : (k.error || 'Failed'), !k.ok); });
    pl.appendChild(r);
  });
}
async function pollSys() { const d = await api('/api/stats?procs=1'); if (d.error) return; lastSys = d; if (tab === 'sys') drawSys(); }
let clipLoaded = false;
async function clipPull(silent) { const d = await api('/api/clip'); if (d.error) return; if (!silent || !clipLoaded) { $('clipText').value = d.text; clipLoaded = true; if (!silent) toast('Pulled from laptop'); } }
async function clipSend() { const d = await api('/api/clip', {text: $('clipText').value}); if (d.ok) { toast('Sent to laptop'); hap(12); } else toast(d.error || 'Failed', true); }
function clipCopy() { const v = $('clipText').value; (navigator.clipboard ? navigator.clipboard.writeText(v) : Promise.reject()).then(() => toast('Copied')).catch(() => { $('clipText').select(); document.execCommand('copy'); toast('Copied'); }); }
async function clipPaste() { try { $('clipText').value = await navigator.clipboard.readText(); toast('Pasted'); } catch (e) { toast('Long-press the field to paste', true); } }

let dOn = false, dGen = 0, dUrl = '', dDrag = false, dInit = false, dApps = null, xq = Promise.resolve();
const sleep = ms => new Promise(r => setTimeout(r, ms));
function xin(o) { xq = xq.then(() => api('/api/xinput', o)).then(r => { if (r && r.error) toast(r.error, true); }).catch(() => {}); return xq; }
function dMsg(t) { const m = $('dMsg'); m.style.display = t ? 'flex' : 'none'; if (t) m.textContent = t; }
async function deskLoop() {
  const g = ++dGen; dOn = true;
  while (dOn && g === dGen) {
    if (document.hidden) { await sleep(800); continue; }
    const t0 = performance.now();
    try {
      const r = await fetch('/api/screen?w=' + Math.min($('dScr').classList.contains('fs') ? 1600 : 1280, Math.round(innerWidth * (devicePixelRatio || 1))) + '&t=' + Date.now());
      if (r.status === 401) { location.reload(); return; }
      if (!r.ok) { const j = await r.json().catch(() => ({})); dMsg(j.error || 'Screen capture failed'); await sleep(2500); continue; }
      const u = URL.createObjectURL(await r.blob()), old = dUrl; dUrl = u; $('dImg').src = u; if (old) URL.revokeObjectURL(old); dMsg('');
    } catch (e) { dMsg('Network error'); await sleep(1500); }
    await sleep(Math.max(100, 260 - (performance.now() - t0)));
  }
}
const DKEYS = [['Esc','Escape'],['Tab','Tab'],['Bksp','BackSpace'],['Enter','Return'],['Up','Up'],['Down','Down'],['Left','Left'],['Right','Right'],['Ctrl+C','ctrl+c'],['Ctrl+V','ctrl+v'],['Ctrl+T','ctrl+t'],['Ctrl+W','ctrl+w'],['Ctrl+L','ctrl+l'],['Alt+Tab','alt+Tab'],['F5','F5'],['F11','F11'],['Win','super']];
function deskShow() {
  if (!dInit) {
    dInit = true; deskTouchInit();
    ['dKeys', 'dFsKeys'].forEach(cid => DKEYS.forEach(k => { const b = document.createElement('div'); b.className = 'tk'; b.style.cssText = 'height:34px;padding:0 12px;font-size:12px'; b.textContent = k[0]; b.onclick = () => { hap(6); xin({t: 'key', key: k[1]}); }; $(cid).appendChild(b); }));
  }
  deskLoop();
}
function deskHide() { dOn = false; dGen++; if ($('dScr').classList.contains('fs')) deskFull(false); }
function deskDragToggle() { dDrag = !dDrag; $('dDragBtn').classList.toggle('on', dDrag); $('dFsDrag').classList.toggle('on', dDrag); $('dDragBtn').lastChild.textContent = 'Drag: ' + (dDrag ? 'On' : 'Off'); hap(8); }
function deskSendText(enter, id) { const i = $(id || 'dType'), v = i.value; if (v) xin({t: 'type', text: v}); if (enter) xin({t: 'key', key: 'Return'}); i.value = ''; }
function deskTouchInit() {
  const el = $('dScr'); let st = null, lastTap = {t: 0, x: 0, y: 0}, tapT = 0, acc = 0, busy = false, mvT = 0;
  const fr = t => { const im = $('dImg'), r = im.getBoundingClientRect(), nw = im.naturalWidth || r.width || 1, nh = im.naturalHeight || r.height || 1, sc = Math.min(r.width / nw, r.height / nh) || 1, dw = nw * sc, dh = nh * sc, ox = r.left + (r.width - dw) / 2, oy = r.top + (r.height - dh) / 2; return [Math.max(0, Math.min(1, (t.clientX - ox) / (dw || 1))), Math.max(0, Math.min(1, (t.clientY - oy) / (dh || 1)))]; };
  el.addEventListener('touchstart', e => {
    if (e.target.closest('.dfsui')) { st = null; return; }
    e.preventDefault(); if (e.touches.length > 1) { if (st) clearTimeout(st.lpT); st = null; return; }
    const t = e.touches[0], p = fr(t);
    st = {x: t.clientX, y: t.clientY, ly: t.clientY, fx: p[0], fy: p[1], moved: false, lp: false, lpT: 0}; acc = 0;
    if (dDrag) xin({t: 'down', fx: p[0], fy: p[1]});
    else { const s = st; st.lpT = setTimeout(() => { if (st === s && !s.moved) { s.lp = true; hap(18); xin({t: 'rclick', fx: s.fx, fy: s.fy}); } }, 520); }
  }, {passive: false});
  el.addEventListener('touchmove', e => {
    if (e.target.closest('.dfsui')) return;
    e.preventDefault(); if (!st || e.touches.length > 1) return; const t = e.touches[0];
    if (Math.abs(t.clientX - st.x) > 8 || Math.abs(t.clientY - st.y) > 8) { st.moved = true; clearTimeout(st.lpT); }
    if (!st.moved) return;
    if (dDrag) { const n = Date.now(); if (n - mvT > 45) { mvT = n; const p = fr(t); xin({t: 'move', fx: p[0], fy: p[1]}); } return; }
    acc += st.ly - t.clientY; st.ly = t.clientY;
    const steps = Math.trunc(acc / 26);
    if (steps && !busy) { acc -= steps * 26; busy = true; xin({t: 'scroll', n: steps, fx: st.fx, fy: st.fy}).then(() => { busy = false; }); }
  }, {passive: false});
  const end = e => {
    if (e.target.closest('.dfsui')) return;
    e.preventDefault(); if (!st) return; clearTimeout(st.lpT); const s = st; st = null;
    if (dDrag) { const p = fr(e.changedTouches[0]); xin({t: 'up', fx: p[0], fy: p[1]}); return; }
    if (s.moved || s.lp) return;
    const now = Date.now();
    if (now - lastTap.t < 300 && Math.abs(s.x - lastTap.x) < 30 && Math.abs(s.y - lastTap.y) < 30) { clearTimeout(tapT); lastTap.t = 0; hap(10); xin({t: 'dbl', fx: s.fx, fy: s.fy}); return; }
    lastTap = {t: now, x: s.x, y: s.y}; clearTimeout(tapT); tapT = setTimeout(() => { hap(6); xin({t: 'click', fx: s.fx, fy: s.fy}); }, 240);
  };
  el.addEventListener('touchend', end, {passive: false}); el.addEventListener('touchcancel', end, {passive: false});
  el.addEventListener('click', e => { if (e.target.closest('.dfsui')) return; const p = fr(e); xin({t: 'click', fx: p[0], fy: p[1]}); });
  el.addEventListener('contextmenu', e => { e.preventDefault(); const p = fr(e); xin({t: 'rclick', fx: p[0], fy: p[1]}); });
}
let aWs = null, aCtx = null, aT = 0, aMute = false;
function paintSnd() {
  const on = !!aWs;
  $('dSnd').classList.toggle('on', on); $('dSnd').lastChild.textContent = 'Sound: ' + (on ? 'On' : 'Off');
  $('dMute').classList.toggle('on', aMute); $('dMute').lastChild.textContent = 'Mute laptop: ' + (aMute ? 'On' : 'Off');
  $('dFsSnd').classList.toggle('on', on);
}
function audioStop() { const w = aWs; aWs = null; if (w) { try { w.close(); } catch (e) {} } paintSnd(); }
async function deskSound() {
  if (aWs) { audioStop(); return; }
  const AC = window.AudioContext || window.webkitAudioContext; if (!AC) { toast('Audio not supported', true); return; }
  if (!aCtx) aCtx = new AC({latencyHint: 'interactive'});
  try { await aCtx.resume(); } catch (e) {}
  aT = 0;
  const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/audio?mute=' + (aMute ? 1 : 0));
  ws.binaryType = 'arraybuffer'; aWs = ws; paintSnd(); hap(8);
  ws.onmessage = ev => {
    if (typeof ev.data === 'string') { try { const m = JSON.parse(ev.data); if (m.error) toast(m.error, true); } catch (e) {} return; }
    const i16 = new Int16Array(ev.data), n = i16.length >> 1; if (!n) return;
    const buf = aCtx.createBuffer(2, n, 44100), L = buf.getChannelData(0), R = buf.getChannelData(1);
    for (let k = 0; k < n; k++) { L[k] = i16[2 * k] / 32768; R[k] = i16[2 * k + 1] / 32768; }
    const src = aCtx.createBufferSource(); src.buffer = buf; src.connect(aCtx.destination);
    const now = aCtx.currentTime;
    if (aT < now + 0.03) aT = now + 0.12;
    if (aT > now + 0.6) return;
    src.start(aT); aT += buf.duration;
  };
  ws.onclose = () => { if (aWs === ws) { aWs = null; paintSnd(); } };
}
function deskMuteToggle() { aMute = !aMute; paintSnd(); if (aWs) { audioStop(); setTimeout(deskSound, 400); } }
function deskPanel() { $('dPanel').classList.toggle('open'); }
async function deskFull(on) {
  const el = $('dScr');
  if (on === undefined) on = !el.classList.contains('fs');
  el.classList.toggle('fs', on); document.body.style.overflow = on ? 'hidden' : '';
  if (on) {
    try { if (el.requestFullscreen) await el.requestFullscreen({navigationUI: 'hide'}); } catch (e) {}
    try { if (screen.orientation && screen.orientation.lock) await screen.orientation.lock('landscape'); } catch (e) {}
  } else {
    $('dPanel').classList.remove('open');
    try { if (document.fullscreenElement) await document.exitFullscreen(); } catch (e) {}
    try { if (screen.orientation && screen.orientation.unlock) screen.orientation.unlock(); } catch (e) {}
  }
  hap(10);
}
document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement && $('dScr').classList.contains('fs')) deskFull(false); });
addEventListener('keydown', e => { if (e.key === 'Escape' && $('dScr').classList.contains('fs')) deskFull(false); });
async function deskApps() {
  openSheet('appSheet'); $('appFilter').value = '';
  if (!dApps) { $('appList').innerHTML = '<div class="skel"></div>'; const d = await api('/api/apps'); dApps = d.apps || []; }
  renderApps();
}
function renderApps() {
  const q = $('appFilter').value.toLowerCase(), box = $('appList'); box.innerHTML = '';
  (dApps || []).filter(a => a.name.toLowerCase().includes(q)).slice(0, 80).forEach(a => {
    const b = document.createElement('button'); b.className = 'sbtn'; b.innerHTML = ic('play'); const sp = document.createElement('span'); sp.textContent = a.name; b.appendChild(sp);
    b.onclick = async () => { closeSheets(); const r = await api('/api/launch', {id: a.id}); toast(r.ok ? 'Launching ' + a.name : (r.error || 'Failed'), !r.ok); };
    box.appendChild(b);
  });
  if (!box.children.length) box.innerHTML = '<div class="empty">No apps found</div>';
}
async function deskOpen(url) { const r = await api('/api/launch', {url}); toast(r.ok ? 'Opening on laptop' : (r.error || 'Failed'), !r.ok); }
function deskBrowser() { deskOpen('https://www.google.com'); }
function deskUrl() { openPrompt('Open in laptop browser', 'https://...', '', 'Open', deskOpen); }

let palSel = 0, palItems = [];
function palCommands() {
  const c = [
    ['folder', 'Go to Files', 'tab', () => switchTab('files')], ['search', 'Go to Search', 'tab', () => switchTab('search')], ['terminal', 'Go to Terminal', 'tab', () => switchTab('term')], ['pulse', 'Go to System monitor', 'tab', () => switchTab('sys')], ['grid', 'Go to Desktop', 'tab', () => switchTab('desk')],
    ['home', 'Open Shared', '', () => loadDir(HOME)], ['root', 'Open Root', '/', () => loadDir('/')], ['clock', 'Recent files', '', showRecent], ['trash', 'Open Trash', '', () => loadDir(TRASH)],
    ['refresh', 'Refresh folder', '', () => refresh(true)], ['eye', 'Toggle hidden files', '', toggleHidden], ['grid', 'Toggle grid / list view', '', toggleView], ['sort', 'Cycle sort', '', cycleSort],
    ['filenew', 'New file', '', () => openPrompt('New file', 'e.g. script.py', '', 'Create', n => mk('file', n))], ['foldernew', 'New folder', '', () => openPrompt('New folder', 'Folder name', '', 'Create', n => mk('folder', n))],
    ['upload', 'Upload files', '', () => { switchTab('files'); pickAnyFile(); }],
    ['settings', 'Theme: Blue', '', () => setTheme('ios')], ['settings', 'Theme: Green', '', () => setTheme('green')], ['settings', 'Theme: Violet', '', () => setTheme('violet')], ['settings', 'Theme: Amber', '', () => setTheme('orange')],
    ['settings', 'Settings', '', () => openSheet('settingsSheet')], ['logout', 'Logout', '', () => { location.href = '/logout'; }]
  ];
  if (fsClip) c.unshift(['clipboard', 'Paste ' + fsClip.paths.length + ' item(s) here', '', pasteHere]);
  return c;
}
function fuzzy(q, s) { q = q.toLowerCase(); s = s.toLowerCase(); let i = 0, score = 0, last = -2; for (let j = 0; j < s.length && i < q.length; j++) { if (s[j] === q[i]) { score += (j === last + 1 ? 3 : 1); last = j; i++; } } return i === q.length ? score : -1; }
function openPalette() { $('palette').classList.add('show'); $('palIn').value = ''; palRender(); hap(8); }
function closePalette() { $('palette').classList.remove('show'); }
function palRender() {
  const q = $('palIn').value.trim(); let list = palCommands().map(c => ({ico: c[0], label: c[1], tag: c[2], fn: c[3], s: q ? fuzzy(q, c[1]) : 1}));
  if (q) items.forEach(it => { const s = fuzzy(q, it.name); if (s >= 0) list.push({ico: badge(it)[1], label: it.name, tag: it.is_dir ? 'folder' : 'file', fn: () => openItem(it), s: s + 0.5}); });
  if (q.startsWith('>')) list = [{ico: 'terminal', label: 'Run: ' + q.slice(1).trim(), tag: 'shell', fn: () => { switchTab('term'); runCmd(q.slice(1).trim()); }, s: 99}];
  if (q) list = list.filter(x => x.s >= 0).sort((a, b) => b.s - a.s);
  palItems = list.slice(0, 40); palSel = 0; drawPal();
}
function drawPal() {
  const box = $('palList'); box.innerHTML = '';
  palItems.forEach((p, i) => { const d = document.createElement('div'); d.className = 'pal-item' + (i === palSel ? ' act' : ''); d.innerHTML = ic(p.ico) + '<span></span><small></small>'; d.children[1].textContent = p.label; d.children[2].textContent = p.tag || ''; d.onclick = () => palRun(i); box.appendChild(d); });
  if (!palItems.length) box.innerHTML = '<div class="empty" style="padding:24px">No results. Start with > to run a shell command.</div>';
}
function palRun(i) { const p = palItems[i]; if (!p) return; closePalette(); hap(10); setTimeout(p.fn, 60); }
function palKey(e) {
  if (e.key === 'ArrowDown') { e.preventDefault(); palSel = Math.min(palItems.length - 1, palSel + 1); drawPal(); const a = document.querySelector('.pal-item.act'); a && a.scrollIntoView({block: 'nearest'}); }
  else if (e.key === 'ArrowUp') { e.preventDefault(); palSel = Math.max(0, palSel - 1); drawPal(); const a = document.querySelector('.pal-item.act'); a && a.scrollIntoView({block: 'nearest'}); }
  else if (e.key === 'Enter') palRun(palSel); else if (e.key === 'Escape') closePalette();
}
addEventListener('keydown', e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); $('palette').classList.contains('show') ? closePalette() : openPalette(); }
  else if (e.key === 'Escape') { if ($('lb').classList.contains('show')) closeLB(); else closeSheets(true); }
  else if (e.key === '/' && tab === 'files' && !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); $('quickFilter').focus(); }
  else if (e.key === 'ArrowRight' && $('lb').classList.contains('show')) lbStep(1);
  else if (e.key === 'ArrowLeft' && $('lb').classList.contains('show')) lbStep(-1);
});

(function() {
  let y0 = 0, x0 = 0, ptr = false, edge = false, busy = false; const el = $('ptr');
  document.addEventListener('touchstart', e => { if (tab !== 'files' || overlayOpen() || selMode) { ptr = edge = false; return; } const t = e.touches[0]; y0 = t.clientY; x0 = t.clientX; ptr = window.scrollY <= 0; edge = t.clientX < 22; }, {passive: true});
  document.addEventListener('touchmove', e => {
    if (!ptr || busy) return; const t = e.touches[0]; const d = t.clientY - y0, dx = Math.abs(t.clientX - x0);
    if (d > 8 && dx < d) { const p = Math.min(d * .5, 80); el.style.opacity = Math.min(1, d / 100); el.style.transform = 'translate(-50%,' + (p + 8) + 'px)'; }
  }, {passive: true});
  document.addEventListener('touchend', e => {
    const t = e.changedTouches[0]; const d = t.clientY - y0, dx = t.clientX - x0;
    if (edge && dx > 90 && Math.abs(d) < 60 && cwd !== '/') { hap(12); loadDir(parentDir, 'pop'); }
    else if (ptr && !busy && d > 100 && Math.abs(dx) < d) { busy = true; hap(14); el.classList.add('spin'); el.style.opacity = 1; dirCache.clear(); loadDir(cwd, 'none', true).then(() => { setTimeout(() => { el.classList.remove('spin'); el.style.opacity = 0; el.style.transform = ''; busy = false; }, 200); }); return; }
    if (!busy) { el.style.opacity = 0; el.style.transform = ''; }
    ptr = edge = false;
  });
})();

let deferredInstall = null;
const standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
if (standalone) $('rowInstall').style.display = 'none';
addEventListener('beforeinstallprompt', e => { e.preventDefault(); deferredInstall = e; });
addEventListener('appinstalled', () => { $('rowInstall').style.display = 'none'; toast('Installed'); });
function installApp() {
  if (deferredInstall) { deferredInstall.prompt(); deferredInstall = null; closeSheets(); }
  else if (!window.isSecureContext) { if (CONF.tls) { toast('Opening HTTPS setup...'); setTimeout(() => { location.href = '/setup'; }, 500); } else toast('Needs HTTPS (openssl missing on laptop)', true); }
  else toast('Use browser menu: Install app / Add to Home screen', true);
}

applySettings();
$('tabInd').style.transform = 'translateX(0%)';
setSearchMode('name');
loadDir(HOME, 'none');
(function() { const h = location.hash.slice(1); if (['search', 'term', 'sys', 'desk'].includes(h)) switchTab(h); })();
setInterval(() => { if (!document.hidden && tab === 'files' && !overlayOpen() && !selMode && !openRowEl) loadDir(cwd, 'none', true); }, 8000);
history.replaceState({s: 0}, ''); history.pushState({s: 1}, '');
let exitWarn = 0;
addEventListener('popstate', () => {
  let acted = true;
  if ($('palette').classList.contains('show')) closePalette();
  else if ($('lb').classList.contains('show')) closeLB();
  else if ($('editorModal').classList.contains('show')) closeEditor();
  else if (document.querySelector('.sheet.show')) closeSheets(true);
  else if (selMode) exitSel();
  else if (tab !== 'files') switchTab('files');
  else if (cwd !== HOME && cwd !== '/') loadDir(parentDir, 'pop');
  else if (cwd === '/') loadDir(HOME, 'push');
  else acted = false;
  if (acted) history.pushState({s: 1}, '');
  else if (Date.now() - exitWarn > 2000) { exitWarn = Date.now(); toast('Press back again to exit'); history.pushState({s: 1}, ''); }
  else history.back();
});
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
</script>
</body>
</html>"""

APP_BYTES = APP_HTML.replace("__CONF_JSON__", json.dumps({"root": DEFAULT_ROOT, "trash": TRASH, "tls": TLS_PORT if TLS_ON else 0})).encode("utf-8")
APP_GZ = gzip.compress(APP_BYTES, 6)

HIST_LEN = 60
LAST_STATS = [0.0]
STATS = {"cpu": 0.0, "mem": 0.0, "rx": 0.0, "tx": 0.0, "temp": None, "bat": None, "bat_state": None}
HIST = {k: collections.deque([0] * HIST_LEN, maxlen=HIST_LEN) for k in ("cpu", "mem", "rx", "tx")}

def _read_cpu():
    with open("/proc/stat") as f:
        p = f.readline().split()[1:]
    v = list(map(int, p[:8]))
    return v[3] + v[4], sum(v)

def _read_net():
    rx = tx = 0
    try:
        with open("/proc/net/dev") as f:
            for line in list(f)[2:]:
                name, data = line.split(":", 1)
                if name.strip() == "lo":
                    continue
                cols = data.split()
                rx += int(cols[0]); tx += int(cols[8])
    except Exception:
        pass
    return rx, tx

def _read_meminfo():
    info = {}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    info[parts[0].rstrip(":")] = int(parts[1]) * 1024
    except Exception:
        pass
    total = info.get("MemTotal", 1)
    return total, total - info.get("MemAvailable", total)

def _read_temp():
    best = None
    try:
        base = "/sys/class/thermal"
        for z in os.listdir(base):
            if z.startswith("thermal_zone"):
                try:
                    with open(os.path.join(base, z, "temp")) as f:
                        t = int(f.read().strip()) / 1000.0
                    if 0 < t < 130 and (best is None or t > best):
                        best = t
                except Exception:
                    pass
    except Exception:
        pass
    return best

def _read_bat():
    try:
        base = "/sys/class/power_supply"
        for b in os.listdir(base):
            if b.startswith("BAT"):
                with open(os.path.join(base, b, "capacity")) as f:
                    cap = int(f.read().strip())
                try:
                    with open(os.path.join(base, b, "status")) as f:
                        st = f.read().strip()
                except Exception:
                    st = ""
                return cap, st
    except Exception:
        pass
    return None, None

def sampler():
    pi, pt = _read_cpu()
    prx, ptx = _read_net()
    pt0 = time.time()
    n = 0
    while True:
        time.sleep(1 if time.time() - LAST_STATS[0] < 15 else 5)
        try:
            ci, ct = _read_cpu()
            di, dt = ci - pi, ct - pt
            cpu = 100.0 * (1 - di / dt) if dt > 0 else 0.0
            pi, pt = ci, ct
            rx, tx = _read_net()
            now = time.time()
            el = max(0.2, now - pt0)
            rxs, txs = max(0, (rx - prx) / el), max(0, (tx - ptx) / el)
            prx, ptx, pt0 = rx, tx, now
            total, used = _read_meminfo()
            STATS["cpu"] = max(0.0, min(100.0, cpu))
            STATS["mem"] = 100.0 * used / total
            STATS["rx"], STATS["tx"] = rxs, txs
            if n % 3 == 0:
                STATS["temp"] = _read_temp()
                STATS["bat"], STATS["bat_state"] = _read_bat()
            n += 1
            HIST["cpu"].append(round(STATS["cpu"], 1)); HIST["mem"].append(round(STATS["mem"], 1))
            HIST["rx"].append(int(rxs)); HIST["tx"].append(int(txs))
        except Exception:
            pass

threading.Thread(target=sampler, daemon=True).start()

def top_procs(n=8):
    try:
        out = subprocess.run(["ps", "-eo", "pid,pcpu,pmem,comm", "--sort=-pcpu"], capture_output=True, text=True, timeout=4).stdout
        res = []
        for line in out.splitlines()[1:n + 1]:
            p = line.split(None, 3)
            if len(p) == 4:
                res.append({"pid": int(p[0]), "cpu": float(p[1]), "mem": float(p[2]), "comm": p[3]})
        return res
    except Exception:
        return []

def fmt_size(b):
    for u in ["B", "KB", "MB", "GB", "TB"]:
        if b < 1024:
            return f"{b:.1f} {u}" if u != "B" else f"{b} B"
        b /= 1024
    return f"{b:.1f} PB"

FAILS = {}
FAIL_LOCK = threading.Lock()
PROCS = {}
TEXT_FORCE = {".txt", ".py", ".sh", ".log", ".md", ".json", ".conf", ".cfg", ".ini", ".yml", ".yaml", ".toml", ".csv", ".c", ".cpp", ".h", ".rs", ".go", ".java", ".ts", ".service", ".env", ".sql"}
SANDBOX_TYPES = ("text/html", "image/svg+xml", "application/xhtml+xml", "text/xml", "application/xml", "text/javascript", "application/javascript")

def guess_ctype(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXT_FORCE:
        return "application/json; charset=utf-8" if ext == ".json" else "text/plain; charset=utf-8"
    ct = mimetypes.guess_type(path)[0] or "application/octet-stream"
    if ct.startswith("text/") and "charset" not in ct:
        ct += "; charset=utf-8"
    return ct

def unique_path(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 1
    while os.path.exists(f"{base} ({i}){ext}"):
        i += 1
    return f"{base} ({i}){ext}"

def protected(target):
    t = os.path.realpath(target)
    keep = {os.path.realpath(DEFAULT_ROOT), os.path.realpath(os.path.expanduser("~")), os.path.realpath(TRASH)}
    if t == "/" or t in keep:
        return True
    return any(k.startswith(t.rstrip("/") + "/") for k in keep)

def in_trash(target):
    return os.path.realpath(target).startswith(os.path.realpath(TRASH) + os.sep)

def rm_any(target):
    if os.path.isdir(target) and not os.path.islink(target):
        shutil.rmtree(target)
    else:
        os.remove(target)

class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        import sys
        print("request error:", sys.exc_info()[1], flush=True)

import ssl, pty, fcntl, termios, base64, ipaddress, urllib.request

class TLSServer(ThreadingHTTPServer):
    ctx = None
    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(10)
            request = self.ctx.wrap_socket(request, server_side=True)
            request.settimeout(None)
        except Exception:
            try:
                request.close()
            except Exception:
                pass
            return
        super().process_request_thread(request, client_address)

def _host_ids():
    names, ips = {"localhost"}, {"127.0.0.1"}
    try:
        h = socket.gethostname()
        names.update({h, h + ".local"})
    except Exception:
        pass
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=5).stdout
        for x in out.split():
            try:
                if isinstance(ipaddress.ip_address(x), ipaddress.IPv4Address):
                    ips.add(x)
            except ValueError:
                pass
    except Exception:
        pass
    return sorted(names), sorted(ips)

def ensure_tls():
    if not shutil.which("openssl"):
        return None
    os.makedirs(TLS_DIR, exist_ok=True)
    os.chmod(TLS_DIR, 0o700)
    j = lambda n: os.path.join(TLS_DIR, n)
    run = lambda *a: subprocess.run(a, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    if not (os.path.exists(j("ca.crt")) and os.path.exists(j("ca.key"))):
        run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", j("ca.key"), "-out", j("ca.crt"),
            "-days", "3650", "-subj", "/CN=LapCloud Local CA", "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        os.chmod(j("ca.key"), 0o600)
    names, ips = _host_ids()
    sig = json.dumps([names, ips])
    try:
        same = open(j("server.ids")).read() == sig and os.path.exists(j("server.crt")) and os.path.exists(j("server.key"))
    except OSError:
        same = False
    if not same:
        san = ",".join(["DNS:" + n for n in names] + ["IP:" + i for i in ips])
        with open(j("ext.cnf"), "w") as f:
            f.write("subjectAltName=%s\nextendedKeyUsage=serverAuth\nkeyUsage=digitalSignature,keyEncipherment\nbasicConstraints=CA:FALSE\n" % san)
        run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-keyout", j("server.key"), "-out", j("server.csr"), "-subj", "/CN=" + names[-1])
        run("openssl", "x509", "-req", "-in", j("server.csr"), "-CA", j("ca.crt"), "-CAkey", j("ca.key"), "-CAcreateserial",
            "-out", j("server.crt"), "-days", "800", "-sha256", "-extfile", j("ext.cnf"))
        os.chmod(j("server.key"), 0o600)
        with open(j("server.ids"), "w") as f:
            f.write(sig)
    if os.path.exists(j("ts.crt")) and os.path.exists(j("ts.key")):
        return j("ts.crt"), j("ts.key")
    return j("server.crt"), j("server.key")

def ensure_vendor():
    os.makedirs(VENDOR_DIR, exist_ok=True)
    for name, url in VENDOR.items():
        p = os.path.join(VENDOR_DIR, name)
        if os.path.exists(p) and os.path.getsize(p) > 1000:
            continue
        try:
            data = urllib.request.urlopen(url, timeout=40).read()
            with open(p + ".tmp", "wb") as f:
                f.write(data)
            os.replace(p + ".tmp", p)
            print("vendor ok:", name, flush=True)
        except Exception as e:
            print("vendor download failed:", name, e, flush=True)

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

class WSConn:
    def __init__(self, sock):
        self.sock = sock
        self.out = bytearray()
        self.lock = threading.Lock()
        self.alive = True
        self.r, self.w = os.pipe()
        os.set_blocking(self.r, False)
        os.set_blocking(self.w, False)

    def send(self, op, data=b""):
        n = len(data)
        if n < 126:
            hdr = bytes([0x80 | op, n])
        elif n < 65536:
            hdr = bytes([0x80 | op, 126]) + struct.pack(">H", n)
        else:
            hdr = bytes([0x80 | op, 127]) + struct.pack(">Q", n)
        with self.lock:
            if not self.alive:
                return False
            if len(self.out) < (8 << 20):
                self.out += hdr + data
        try:
            os.write(self.w, b"x")
        except OSError:
            pass
        return True

    def stop(self):
        self.alive = False
        try:
            os.write(self.w, b"x")
        except OSError:
            pass

    def run(self, on_msg):
        sock = self.sock
        sock.setblocking(False)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 30)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 10)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except Exception:
            pass
        inbuf, frag, fop = bytearray(), bytearray(), 1
        try:
            while self.alive:
                with self.lock:
                    want_w = bool(self.out)
                try:
                    r, w, _ = select.select([sock, self.r], [sock] if want_w else [], [], 25)
                except (OSError, ValueError):
                    break
                if not r and not w:
                    self.send(9, b"")
                    continue
                if self.r in r:
                    try:
                        os.read(self.r, 4096)
                    except OSError:
                        pass
                if w:
                    with self.lock:
                        chunk = bytes(self.out[:65536])
                    if chunk:
                        try:
                            n = sock.send(chunk)
                        except (BlockingIOError, ssl.SSLWantWriteError, ssl.SSLWantReadError):
                            n = 0
                        except OSError:
                            break
                        with self.lock:
                            del self.out[:n]
                if sock in r:
                    eof = False
                    try:
                        while True:
                            d = sock.recv(65536)
                            if not d:
                                eof = True
                                break
                            inbuf += d
                    except (BlockingIOError, ssl.SSLWantReadError):
                        pass
                    except OSError:
                        break
                    while len(inbuf) >= 2:
                        b1, b2 = inbuf[0], inbuf[1]
                        n, off = b2 & 127, 2
                        if n == 126:
                            if len(inbuf) < 4:
                                break
                            n, off = struct.unpack(">H", bytes(inbuf[2:4]))[0], 4
                        elif n == 127:
                            if len(inbuf) < 10:
                                break
                            n, off = struct.unpack(">Q", bytes(inbuf[2:10]))[0], 10
                        if n > (4 << 20):
                            self.alive = False
                            break
                        mask = b""
                        if b2 & 128:
                            mask = bytes(inbuf[off:off + 4])
                            off += 4
                        if len(inbuf) < off + n:
                            break
                        pl = bytes(inbuf[off:off + n])
                        del inbuf[:off + n]
                        if mask and n:
                            pl = (int.from_bytes(pl, "big") ^ int.from_bytes((mask * (n // 4 + 1))[:n], "big")).to_bytes(n, "big")
                        op, fin = b1 & 15, b1 & 128
                        if op == 8:
                            self.alive = False
                            break
                        if op == 9:
                            self.send(10, pl)
                        elif op in (1, 2, 0):
                            if op:
                                fop, frag = op, bytearray(pl)
                            else:
                                frag += pl
                            if fin:
                                on_msg(fop, bytes(frag))
                    if eof:
                        break
        finally:
            self.alive = False
            for fd in (self.r, self.w):
                try:
                    os.close(fd)
                except OSError:
                    pass

TERM_SESS = {}
TERM_LOCK = threading.Lock()

class TermSession:
    def __init__(self, sid, cwd, cols, rows):
        self.sid, self.buf, self.client, self.dead = sid, bytearray(), None, False
        self.lock = threading.Lock()
        self.last = time.time()
        master, slave = pty.openpty()
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        env = dict(os.environ)
        env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor", "CLOUD_OS": "1"})
        if "UTF-8" not in env.get("LANG", "").upper().replace("UTF8", "UTF-8"):
            env["LANG"] = "C.UTF-8"
        shell = os.environ.get("SHELL") or "/bin/bash"
        if not os.path.exists(shell):
            shell = "/bin/sh"
        self.p = subprocess.Popen([shell, "-i"], stdin=slave, stdout=slave, stderr=slave, cwd=cwd, env=env,
                                  start_new_session=True, close_fds=True,
                                  preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(slave)
        self.fd = master
        threading.Thread(target=self.pump, daemon=True).start()

    def pump(self):
        while True:
            try:
                r, _, _ = select.select([self.fd], [], [], 1.0)
            except (OSError, ValueError):
                break
            if r:
                try:
                    d = os.read(self.fd, 65536)
                except OSError:
                    break
                if not d:
                    break
                with self.lock:
                    self.buf += d
                    if len(self.buf) > 262144:
                        del self.buf[:len(self.buf) - 262144]
                    c = self.client
                self.last = time.time()
                if c:
                    c.send(2, d)
            elif self.p.poll() is not None:
                break
        self.dead = True
        try:
            code = self.p.wait(timeout=2)
        except Exception:
            code = -1
        with self.lock:
            c = self.client
        if c:
            c.send(1, json.dumps({"t": "exit", "code": code}).encode())
        with TERM_LOCK:
            if TERM_SESS.get(self.sid) is self:
                TERM_SESS.pop(self.sid, None)
        try:
            os.close(self.fd)
        except OSError:
            pass

    def resize(self, cols, rows):
        try:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        except OSError:
            pass

    def write(self, data):
        try:
            os.write(self.fd, data)
        except OSError:
            pass

    def kill(self):
        for sig in (signal.SIGHUP, signal.SIGKILL):
            try:
                os.killpg(self.p.pid, sig)
            except Exception:
                pass

def _term_reaper():
    while True:
        time.sleep(120)
        now = time.time()
        with TERM_LOCK:
            old = [s for s in TERM_SESS.values() if s.client is None and now - s.last > 12 * 3600]
        for s in old:
            s.kill()

SETUP_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#000"><title>Install LapCloud</title><style>
body{margin:0;background:#000;color:#f5f7fa;font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;padding:22px;max-width:560px;margin:auto}
h1{font-size:24px;margin:8px 0 4px}h2{font-size:15px;color:#38BDF8;margin:22px 0 6px}p,li{color:#b6bfce}
a.b{display:block;text-align:center;background:#0A84FF;color:#fff;text-decoration:none;font-weight:700;padding:14px;border-radius:14px;margin:10px 0}
a.g{background:#161a23;border:1px solid #2a3140}code{background:#161a23;padding:2px 6px;border-radius:6px;color:#e2e8f0;word-break:break-all}</style></head><body>
<h1>Install as app</h1><p>Chrome only allows install over HTTPS. This takes ~1 minute, once.</p>
<h2>1. Trust the laptop certificate</h2><a class="b" href="/ca.crt">Download certificate</a>
<p><b>Android:</b> Settings, Security, Encryption and credentials, Install a certificate, CA certificate, pick <code>ca.crt</code>.<br>
<b>iPhone:</b> open it, install the profile, then Settings, General, About, Certificate Trust Settings, enable it.</p>
<h2>2. Open the secure address</h2><a class="b g" href="__HTTPS__">__HTTPS__</a>
<p>Then Chrome menu, <b>Install app</b> (or the in-app Settings, Install as app).</p>
<a class="b g" href="/pwa-check">Check why install fails</a><h2>No certificate? Quick alternative (Android Chrome)</h2>
<p>Open <code>chrome://flags/#unsafely-treat-insecure-origin-as-secure</code>, add <code>__HTTP__</code>, set Enabled, relaunch Chrome.</p>
</body></html>"""

PWACHECK_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="manifest" href="/manifest.json"><meta name="theme-color" content="#000"><title>PWA check</title><style>
body{margin:0;background:#000;color:#f5f7fa;font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;padding:18px;max-width:560px;margin:auto}
.r{padding:8px 0;border-bottom:1px solid #1d2330}.ok{color:#30d158}.no{color:#ff453a}.w{color:#ff9f0a}
button{width:100%;margin:14px 0;background:#0A84FF;color:#fff;border:0;border-radius:14px;padding:14px;font-size:16px;font-weight:700;display:none}
#fix{background:#161a23;border-radius:12px;padding:12px;margin-top:12px;color:#e2e8f0}a{color:#38BDF8}</style></head><body>
<h2>PWA install check</h2><div id="o"></div><button id="ib">Install app now</button><div id="fix"></div>
<script>
var o=document.getElementById('o'),fix=document.getElementById('fix'),dp=null,bad=[];
function L(ok,t,m){o.insertAdjacentHTML('beforeend','<div class="r"><span class="'+(ok===true?'ok':ok===false?'no':'w')+'">'+(ok===true?'OK':ok===false?'FAIL':'WAIT')+'</span> '+t+(m?'<br><small>'+m+'</small>':'')+'</div>');if(ok===false)bad.push(t)}
addEventListener('beforeinstallprompt',function(e){e.preventDefault();dp=e;var b=document.getElementById('ib');b.style.display='block';b.onclick=function(){dp.prompt()}});
(async function(){
 var sc=window.isSecureContext;L(sc,'Secure context ('+location.protocol+'//'+location.host+')',sc?'':'This page is plain HTTP. Chrome will NOT install it.');
 L(true,'Phone time: '+new Date().toString(),'Must be correct, otherwise the certificate looks expired.');
 if(matchMedia('(display-mode: standalone)').matches){L(true,'Already running as installed app');}
 if(sc&&'serviceWorker'in navigator){try{var r=await navigator.serviceWorker.register('/sw.js');await navigator.serviceWorker.ready;L(true,'Service worker active');}catch(e){L(false,'Service worker failed',String(e))}}
 else L(false,'Service worker unavailable');
 try{var m=await (await fetch('/manifest.json')).json();L(true,'Manifest loaded: '+m.name);
  for(var i=0;i<m.icons.length&&i<2;i++){var x=await fetch(m.icons[i].src);L(x.ok,'Icon '+m.icons[i].sizes)}}catch(e){L(false,'Manifest failed',String(e))}
 setTimeout(function(){
  if(dp)L(true,'Browser says: installable');
  else if(matchMedia('(display-mode: standalone)').matches)L(true,'Installed');
  else L(null,'Install prompt not offered','Chrome menu (3 dots) may still show Install app / Add to Home screen.');
  var f='';
  if(!sc)f='Open the <b>https://</b> address instead (see <a href="/setup">/setup</a>). If you see a certificate warning, the certificate is NOT installed yet: do step 1 on /setup. Do not tap "Proceed anyway": install does not work after that.';
  else if(bad.length)f='Fix the FAIL items above. If the service worker failed with a certificate error, install ca.crt as a <b>CA certificate</b> (not VPN/app cert) and fully restart Chrome.';
  else if(!dp)f='Everything is fine. If Chrome already installed this app before, uninstall it first. Otherwise use Chrome menu, Install app. On Samsung Internet use menu, Add page to, Home screen.';
  else f='Tap the blue button.';
  fix.innerHTML=f;},2500);
})();
</script></body></html>"""

X_LOCK = threading.Lock()
_GEO = [0, 0, 0]
_APPS = [0, []]

_XENV = [0, {}]

def _x_session_env():
    if time.time() - _XENV[0] < 60 and _XENV[1]:
        return _XENV[1]
    best, fallback = {}, {}
    try:
        pids = sorted((p for p in os.listdir("/proc") if p.isdigit()), key=int)
    except OSError:
        pids = []
    for pid in pids:
        try:
            with open("/proc/%s/environ" % pid, "rb") as f:
                raw = f.read()
        except OSError:
            continue
        v = {}
        for item in raw.split(b"\0"):
            if b"=" in item:
                k, val = item.split(b"=", 1)
                if k in (b"DISPLAY", b"XAUTHORITY"):
                    v[k.decode()] = val.decode("utf-8", "replace")
        d = v.get("DISPLAY", "")
        if not d.startswith(":"):
            continue
        if v.get("XAUTHORITY") and os.path.exists(v["XAUTHORITY"]):
            best = v
            break
        if not fallback:
            fallback = v
    res = best or fallback
    _XENV[0], _XENV[1] = time.time(), res
    return res

def x_env():
    env = dict(os.environ)
    uid = os.getuid()
    env.update(_x_session_env())
    env.setdefault("DISPLAY", ":0")
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % uid)
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    if not env.get("XAUTHORITY"):
        import glob
        for c in [os.path.expanduser("~/.Xauthority")] + glob.glob("/run/user/%d/gdm/Xauthority" % uid) + glob.glob("/run/user/%d/.mutter-Xwaylandauth.*" % uid):
            if os.path.exists(c):
                env["XAUTHORITY"] = c
                break
    return env

def x_geo():
    if time.time() - _GEO[0] < 30 and _GEO[1]:
        return _GEO[1], _GEO[2]
    out = subprocess.run(["xdotool", "getdisplaygeometry"], env=x_env(), capture_output=True, text=True, timeout=4).stdout.split()
    _GEO[0], _GEO[1], _GEO[2] = time.time(), int(out[0]), int(out[1])
    return _GEO[1], _GEO[2]

def x_screen(width):
    f = os.path.join(tempfile.gettempdir(), "lapcloud_%d_%d.jpg" % (os.getpid(), threading.get_ident()))
    env = x_env()
    cmds = [["scrot", "-p", "-o", "-q", "60", f], ["scrot", "-o", "-q", "60", f], ["maim", "-f", "jpg", f],
            ["import", "-window", "root", "-quality", "60", f], ["gnome-screenshot", "-f", f], ["grim", "-t", "jpeg", "-q", "60", f],
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "x11grab", "-i", env.get("DISPLAY", ":0"), "-frames:v", "1", f]]
    ok = False
    with X_LOCK:
        for c in cmds:
            if not shutil.which(c[0]):
                continue
            try:
                try:
                    os.remove(f)
                except OSError:
                    pass
                subprocess.run(c, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
                if os.path.exists(f) and os.path.getsize(f) > 0:
                    ok = True
                    break
            except Exception:
                pass
    if not ok:
        return None
    try:
        if HAS_PIL:
            from PIL import Image
            im = Image.open(f)
            if im.width > width:
                im = im.resize((width, max(1, int(im.height * width / im.width))), Image.BILINEAR)
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=55)
            return buf.getvalue()
        with open(f, "rb") as fh:
            return fh.read()
    finally:
        try:
            os.remove(f)
        except OSError:
            pass

def x_input(d):
    t = d.get("t")
    env = x_env()
    def X(*a):
        subprocess.run(["xdotool"] + [str(x) for x in a], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=6, check=False)
    pos = ()
    if "fx" in d:
        w, h = x_geo()
        pos = (int(max(0.0, min(1.0, float(d["fx"]))) * (w - 1)), int(max(0.0, min(1.0, float(d["fy"]))) * (h - 1)))
    if t == "move":
        X("mousemove", *pos)
    elif t == "down":
        X("mousemove", *pos, "mousedown", 1)
    elif t == "up":
        X("mousemove", *pos, "mouseup", 1)
    elif t == "click":
        X("mousemove", *pos, "click", 1)
    elif t == "rclick":
        X("mousemove", *pos, "click", 3)
    elif t == "dbl":
        X("mousemove", *pos, "click", "--repeat", 2, "--delay", 60, 1)
    elif t == "scroll":
        n = max(-30, min(30, int(d.get("n", 0))))
        if n:
            X("mousemove", *pos, "click", "--repeat", abs(n), "--delay", 8, 5 if n > 0 else 4)
    elif t == "type":
        txt = str(d.get("text", ""))[:2000]
        if txt:
            X("type", "--delay", 8, "--", txt)
    elif t == "key":
        k = str(d.get("key", ""))
        if re.fullmatch(r"[A-Za-z0-9_+]+", k):
            X("key", "--", k)
    else:
        return False
    return True

def list_apps():
    if time.time() - _APPS[0] < 60 and _APPS[1]:
        return _APPS[1]
    dirs = ["/usr/share/applications", os.path.expanduser("~/.local/share/applications"),
            "/var/lib/flatpak/exports/share/applications", "/var/lib/snapd/desktop/applications"]
    seen, out = set(), []
    for dd in dirs:
        try:
            names = sorted(os.listdir(dd))
        except OSError:
            continue
        for fn in names:
            if not fn.endswith(".desktop") or fn in seen:
                continue
            name = ex = ""
            skip = sec = False
            try:
                with open(os.path.join(dd, fn), encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("["):
                            sec = line == "[Desktop Entry]"
                            continue
                        if not sec:
                            continue
                        if line.startswith("Name=") and not name:
                            name = line[5:]
                        elif line.startswith("Exec=") and not ex:
                            ex = line[5:]
                        elif line in ("NoDisplay=true", "Hidden=true", "Terminal=true"):
                            skip = True
                        elif line.startswith("Type=") and line != "Type=Application":
                            skip = True
            except OSError:
                continue
            if skip or not name or not ex:
                continue
            seen.add(fn)
            out.append({"id": fn, "name": name, "exec": re.sub(r"\s*%[a-zA-Z%]", "", ex)})
    out.sort(key=lambda a: a["name"].lower())
    _APPS[0], _APPS[1] = time.time(), out
    return out

def x_launch(d):
    if d.get("id"):
        app = next((a for a in list_apps() if a["id"] == d["id"]), None)
        if not app:
            return "App not found"
        cmd = ["bash", "-c", "exec " + app["exec"]]
    elif d.get("url"):
        u = str(d["url"]).strip()
        if not re.match(r"^https?://", u, re.I):
            u = "https://" + u
        opener = next((b for b in ("xdg-open", "firefox", "google-chrome", "chromium", "chromium-browser", "brave-browser") if shutil.which(b)), None)
        if not opener:
            return "No browser found on laptop"
        cmd = [opener, u]
    else:
        return "Nothing to launch"
    try:
        p = subprocess.Popen(cmd, env=x_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        threading.Thread(target=p.wait, daemon=True).start()
    except Exception as e:
        return str(e)
    return None

AUDIO_LOCK = threading.Lock()
AUDIO = {"n": 0, "mod": None, "old": None}

def _pa_env():
    import glob
    env = x_env()
    own = "/run/user/%d/pulse/native" % os.getuid()
    socks = sorted(glob.glob("/run/user/*/pulse/native"))
    sock = own if os.path.exists(own) else (socks[0] if socks else None)
    if sock:
        env["PULSE_SERVER"] = "unix:" + sock
        env["XDG_RUNTIME_DIR"] = os.path.dirname(os.path.dirname(sock))
    return env

def _pactl(*a):
    try:
        return subprocess.run(["pactl"] + list(a), env=_pa_env(), capture_output=True, text=True, timeout=6, stdin=subprocess.DEVNULL).stdout.strip()
    except Exception:
        return ""

def _move_inputs(sink):
    for line in _pactl("list", "short", "sink-inputs").splitlines():
        if line.split():
            _pactl("move-sink-input", line.split()[0], sink)

def audio_route(on):
    with AUDIO_LOCK:
        if on:
            AUDIO["n"] += 1
            if AUDIO["n"] == 1:
                for line in _pactl("list", "short", "modules").splitlines():
                    if "cloud_stream" in line and line.split():
                        _pactl("unload-module", line.split()[0])
                AUDIO["old"] = _pactl("get-default-sink")
                mod = _pactl("load-module", "module-null-sink", "sink_name=cloud_stream", "sink_properties=device.description=CloudStream")
                AUDIO["mod"] = mod if mod.isdigit() else None
                if AUDIO["mod"]:
                    _pactl("set-default-sink", "cloud_stream")
                    _move_inputs("cloud_stream")
        else:
            AUDIO["n"] = max(0, AUDIO["n"] - 1)
            if AUDIO["n"] == 0 and AUDIO["mod"]:
                if AUDIO["old"]:
                    _pactl("set-default-sink", AUDIO["old"])
                    _move_inputs(AUDIO["old"])
                _pactl("unload-module", AUDIO["mod"])
                AUDIO["mod"] = None

class CloudHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 120
    server_version = "LapCloud"
    sys_version = ""

    def log_message(self, format, *args):
        pass

    def handle(self):
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError, socket.timeout, ConnectionAbortedError):
            pass

    def send_bytes(self, data, ctype, status=200, cache="no-store", gz=None, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        if gz is not None and "gzip" in self.headers.get("Accept-Encoding", ""):
            data = gz
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, status=200, close=False):
        data = json.dumps(obj).encode("utf-8")
        gz = gzip.compress(data, 3) if len(data) > 2048 else None
        extra = {"Connection": "close"} if close else None
        self.send_bytes(data, "application/json; charset=utf-8", status, gz=gz, extra=extra)

    def redirect(self, loc, cookie=None):
        self.send_response(303)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Location", loc)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def is_authenticated(self):
        token = ""
        for part in self.headers.get("Cookie", "").split(";"):
            part = part.strip()
            if part.startswith(COOKIE_NAME + "="):
                token = part.split("=", 1)[1]
                break
        if ":" in token:
            ts, sig = token.split(":", 1)
            try:
                if time.time() - int(ts) > SESSION_TTL:
                    return False
            except ValueError:
                return False
            expected = hmac.new(SECRET.encode(), f"{USER}:{ts}".encode(), hashlib.sha256).hexdigest()
            return hmac.compare_digest(sig, expected)
        return False

    def render_login(self, err="", status=200):
        block = f'<div class="err">{html.escape(err)}</div>' if err else ""
        self.send_bytes(LOGIN_HTML.replace("__ERR__", block).encode("utf-8"), "text/html; charset=utf-8", status)

    def serve_file(self, target, attach=False):
        try:
            size = os.path.getsize(target)
            fh = open(target, "rb")
        except OSError:
            self.send_error(404, "File not found")
            return
        with fh:
            ctype = "application/octet-stream" if attach else guess_ctype(target)
            start, end, status = 0, size - 1, 200
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes=") and size > 0:
                try:
                    a, b = rng[6:].split(",")[0].strip().split("-")
                    if a == "":
                        start = max(0, size - int(b))
                    else:
                        start = int(a)
                        end = int(b) if b else size - 1
                    end = min(end, size - 1)
                    if start > end or start >= size:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    status = 206
                except ValueError:
                    start, end, status = 0, size - 1, 200
            length = max(0, end - start + 1)
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "private, max-age=120")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if attach:
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(os.path.basename(target)))
            elif ctype.split(";")[0] in SANDBOX_TYPES:
                self.send_header("Content-Security-Policy", "sandbox")
            self.end_headers()
            fh.seek(start)
            left = length
            while left > 0:
                chunk = fh.read(min(262144, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def send_zip(self, paths):
        tmp = tempfile.SpooledTemporaryFile(max_size=64 * 1024 * 1024)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True) as z:
            for p in paths:
                p = os.path.abspath(p)
                if not os.path.exists(p):
                    continue
                base = os.path.dirname(p)
                if os.path.isdir(p):
                    for root, dirs, files in os.walk(p):
                        if not files and not dirs:
                            z.write(root, os.path.relpath(root, base) + "/")
                        for fn in files:
                            fp = os.path.join(root, fn)
                            try:
                                z.write(fp, os.path.relpath(fp, base))
                            except OSError:
                                pass
                else:
                    try:
                        z.write(p, os.path.basename(p))
                    except OSError:
                        pass
        size = tmp.tell()
        tmp.seek(0)
        name = (os.path.basename(paths[0].rstrip("/")) if len(paths) == 1 else "download") or "download"
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(name + ".zip"))
        self.end_headers()
        shutil.copyfileobj(tmp, self.wfile, 262144)
        tmp.close()

    def send_thumb(self, target):
        ext = os.path.splitext(target)[1].lower()
        try:
            st = os.stat(target)
            key = hashlib.md5(f"{target}|{st.st_mtime}|{st.st_size}".encode()).hexdigest()
            cached = os.path.join(THUMB_DIR, key + ".jpg")
            if not os.path.exists(cached):
                os.makedirs(THUMB_DIR, exist_ok=True)
                tmp = cached + ".part.jpg"
                with THUMB_SEM:
                    if not os.path.exists(cached):
                        if ext in VID_EXT:
                            if not HAS_FFMPEG:
                                raise RuntimeError("no ffmpeg")
                            for ss in ("1", "0"):
                                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", ss, "-i", target, "-frames:v", "1",
                                                "-vf", "scale=320:-2", tmp], stdin=subprocess.DEVNULL, timeout=12,
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                                if os.path.exists(tmp) and os.path.getsize(tmp) > 0:
                                    break
                            if not os.path.exists(tmp):
                                raise RuntimeError("ffmpeg failed")
                            os.replace(tmp, cached)
                        else:
                            from PIL import Image, ImageOps
                            im = Image.open(target)
                            try:
                                im.draft("RGB", (640, 640))
                            except Exception:
                                pass
                            im = ImageOps.exif_transpose(im)
                            im.thumbnail((320, 320))
                            im.convert("RGB").save(tmp, "JPEG", quality=74)
                            os.replace(tmp, cached)
            with open(cached, "rb") as f:
                data = f.read()
            self.send_bytes(data, "image/jpeg", cache="private, max-age=31536000, immutable")
        except Exception:
            if ext not in VID_EXT and os.path.isfile(target) and os.path.getsize(target) < 5 * 1024 * 1024:
                self.serve_file(target)
            else:
                self.send_error(404, "No thumbnail")

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)

        if self.serve_pre_auth(path):
            return
        if path == "/manifest.json":
            return self.send_bytes(MANIFEST_JSON, "application/manifest+json", cache="public, max-age=3600")
        if path == "/icon.svg":
            return self.send_bytes(ICON_SVG.encode(), "image/svg+xml", cache="public, max-age=86400")
        m = re.match(r"^/icon-(\d+)\.png$", path)
        if m and int(m.group(1)) in (180, 192, 512):
            return self.send_bytes(make_icon(int(m.group(1))), "image/png", cache="public, max-age=86400")
        if path == "/sw.js":
            return self.send_bytes(SW_JS, "application/javascript", extra={"Service-Worker-Allowed": "/"})
        if path == "/logout":
            return self.redirect("/", f"{COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict")

        if not self.is_authenticated():
            if path.startswith("/api/"):
                return self.send_json({"error": "Unauthorized"}, 401)
            return self.render_login()

        if path == "/ws/term":
            return self.handle_ws_term(params)
        if path == "/ws/audio":
            return self.handle_ws_audio(params)
        if path in ("/", "/login", "/index.html"):
            return self.send_bytes(APP_BYTES, "text/html; charset=utf-8", gz=APP_GZ)

        if path == "/api/list":
            target = os.path.abspath(params.get("path", [DEFAULT_ROOT])[0])
            show_hidden = params.get("hidden", ["0"])[0] == "1"
            if not os.path.isdir(target):
                target = DEFAULT_ROOT
            try:
                entries = list(os.scandir(target))
            except PermissionError:
                return self.send_json({"error": "Permission Denied"}, 403)
            except OSError as e:
                return self.send_json({"error": str(e)}, 500)
            out = []
            for entry in entries:
                if not show_hidden and entry.name.startswith("."):
                    continue
                try:
                    is_dir = entry.is_dir()
                    st = entry.stat()
                except OSError:
                    continue
                out.append({"name": entry.name, "path": entry.path, "is_dir": is_dir,
                            "size": 0 if is_dir else st.st_size, "mtime": int(st.st_mtime)})
            try:
                disk_free = fmt_size(shutil.disk_usage(target).free)
            except Exception:
                disk_free = "OK"
            return self.send_json({"path": target, "parent": os.path.dirname(target) or "/", "disk_free": disk_free,
                                   "cpu": STATS["cpu"], "bat": STATS["bat"],
                                   "thumbs": {"img": HAS_PIL, "vid": HAS_FFMPEG}, "items": out})

        if path == "/api/stats":
            LAST_STATS[0] = time.time()
            try:
                du = shutil.disk_usage(DEFAULT_ROOT)
                dpct, dfree = 100.0 * du.used / du.total, du.free
            except Exception:
                dpct, dfree = 0, 0
            total, used = _read_meminfo()
            try:
                with open("/proc/uptime") as f:
                    up = float(f.read().split()[0])
            except Exception:
                up = 0
            try:
                load = list(os.getloadavg())
            except Exception:
                load = [0, 0, 0]
            d = dict(STATS)
            d.update({"disk_pct": dpct, "disk_free": dfree, "mem_total": total, "mem_used": used, "uptime": up, "load": load,
                      "cores": os.cpu_count() or 1, "host": platform.node(), "kernel": platform.release(),
                      "hist": {k: list(v) for k, v in HIST.items()}})
            if params.get("procs", ["0"])[0] == "1":
                d["procs"] = top_procs()
            return self.send_json(d)

        if path == "/api/read":
            target = os.path.abspath(params.get("path", [""])[0])
            if not os.path.isfile(target):
                return self.send_json({"error": "File not found"}, 404)
            if os.path.getsize(target) > 2 * 1024 * 1024:
                return self.send_json({"error": "File too large (>2MB) for text editor"}, 400)
            try:
                with open(target, "r", encoding="utf-8", errors="replace") as f:
                    return self.send_json({"content": f.read()})
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)

        if path == "/api/clip":
            try:
                with open(CLIP_PATH, "r", encoding="utf-8") as f:
                    return self.send_json({"text": f.read()})
            except FileNotFoundError:
                return self.send_json({"text": ""})

        if path == "/api/du":
            target = os.path.abspath(params.get("path", [""])[0])
            try:
                if os.path.isfile(target):
                    return self.send_json({"bytes": os.path.getsize(target)})
                out = subprocess.run(["du", "-sb", target], capture_output=True, text=True, timeout=25).stdout
                return self.send_json({"bytes": int(out.split()[0])})
            except subprocess.TimeoutExpired:
                return self.send_json({"error": "Too big, timed out"})
            except Exception as e:
                return self.send_json({"error": str(e)})

        if path == "/api/search":
            return self.handle_search(params)

        if path == "/api/apps":
            return self.send_json({"apps": [{"id": a["id"], "name": a["name"]} for a in list_apps()]})

        if path == "/api/screen":
            try:
                w = max(320, min(1920, int(params.get("w", ["900"])[0])))
            except ValueError:
                w = 900
            data = x_screen(w)
            if data is None:
                return self.send_json({"error": "Cannot capture screen. Install scrot + xdotool (Arch: sudo pacman -S scrot xdotool; laptop must be logged in on an X11 session, not Wayland)"}, 500)
            return self.send_bytes(data, "image/jpeg")

        if path in ("/download", "/view", "/thumb"):
            target = os.path.abspath(params.get("path", [""])[0])
            if not os.path.isfile(target):
                return self.send_error(404, "File not found")
            if path == "/thumb":
                return self.send_thumb(target)
            return self.serve_file(target, attach=(path == "/download"))

        if path == "/zip":
            paths = [p for p in params.get("p", []) if p]
            if paths:
                return self.send_zip(paths)
            return self.send_error(400, "No paths")

        self.send_error(404, "Not found")

    def handle_search(self, params):
        t0 = time.time()
        mode = params.get("mode", ["name"])[0]
        base = os.path.abspath(params.get("base", [DEFAULT_ROOT])[0])
        query = params.get("q", [""])[0].strip()
        q_low = query.lower()
        results, limit, engine = [], 80, "python"
        if (not query and mode != "recent") or not os.path.isdir(base):
            return self.send_json({"results": [], "ms": 0, "engine": engine})

        if mode == "recent":
            engine = "find"
            cmd = ["find", base, "-xdev", "(", "-name", ".*", "-o", "-name", "node_modules", "-o", "-name", "__pycache__", ")", "-prune",
                   "-o", "-type", "f", "-printf", "%T@\t%s\t%p\n"]
            try:
                out = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=15).stdout
            except Exception as e:
                out = getattr(e, "stdout", "") or ""
                if isinstance(out, bytes):
                    out = out.decode("utf-8", "replace")
            rows = []
            for line in out.splitlines():
                p = line.split("\t", 2)
                if len(p) == 3:
                    try:
                        rows.append((float(p[0]), int(p[1]), p[2]))
                    except ValueError:
                        pass
            for mt, sz, pth in heapq.nlargest(60, rows):
                results.append({"path": pth, "is_dir": False, "size": sz, "mtime": int(mt)})
        elif mode == "content":
            engine = "grep"
            cmd = ["grep", "-rIiFns", "-m1"]
            for d in SKIP_DIRS:
                cmd.append("--exclude-dir=" + d)
            if not os.path.basename(base).startswith("."):
                cmd.append("--exclude-dir=.*")
            cmd += ["--", query, base]
            try:
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
                deadline = time.time() + 20
                for line in p.stdout:
                    mm = re.match(r"^(.*?):(\d+):(.*)$", line.rstrip("\n"))
                    if mm:
                        try:
                            sz = os.path.getsize(mm.group(1))
                        except OSError:
                            sz = 0
                        results.append({"path": mm.group(1), "is_dir": False, "size": sz, "line": int(mm.group(2)), "snippet": mm.group(3).strip()[:180]})
                    if len(results) >= limit or time.time() > deadline:
                        break
                p.kill()
                p.wait()
            except Exception:
                pass
        else:
            stack = [base]
            while stack and len(results) < limit:
                curr = stack.pop()
                try:
                    it = os.scandir(curr)
                except OSError:
                    continue
                with it:
                    for entry in it:
                        if len(results) >= limit:
                            break
                        name = entry.name
                        if name.startswith(".") or name in SKIP_DIRS:
                            continue
                        try:
                            is_dir = entry.is_dir(follow_symlinks=False)
                        except OSError:
                            continue
                        if is_dir:
                            stack.append(entry.path)
                        if q_low in name.lower():
                            sz, mt = 0, 0
                            try:
                                stt = entry.stat()
                                sz, mt = (0 if is_dir else stt.st_size), int(stt.st_mtime)
                            except OSError:
                                pass
                            results.append({"path": entry.path, "is_dir": is_dir, "size": sz, "mtime": mt})
        self.send_json({"results": results, "ms": int((time.time() - t0) * 1000), "engine": engine})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)

        if path == "/login":
            ip = self.client_address[0]
            now = time.time()
            with FAIL_LOCK:
                rec = FAILS.get(ip, [0, 0])
                locked = rec[1] > now
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(min(length, 10000)).decode("utf-8", errors="replace")
            if locked:
                return self.render_login(f"Too many attempts. Wait {int(rec[1] - now)}s.", 429)
            form = urllib.parse.parse_qs(body)
            u = form.get("username", [""])[0]
            p = form.get("password", [""])[0]
            if hmac.compare_digest(u.encode(), USER.encode()) and hmac.compare_digest(p.encode(), PASS.encode()):
                with FAIL_LOCK:
                    FAILS.pop(ip, None)
                ts = str(int(time.time()))
                sig = hmac.new(SECRET.encode(), f"{USER}:{ts}".encode(), hashlib.sha256).hexdigest()
                return self.redirect("/", f"{COOKIE_NAME}={ts}:{sig}; Path=/; Max-Age={SESSION_TTL}; HttpOnly; SameSite=Strict" + ("; Secure" if self.is_tls else ""))
            with FAIL_LOCK:
                rec[0] += 1
                if rec[0] >= 5:
                    rec[1] = now + 60
                    rec[0] = 0
                FAILS[ip] = rec
            time.sleep(0.6)
            return self.render_login("Wrong username or password")

        if not self.is_authenticated():
            return self.send_json({"error": "Unauthorized"}, 401, close=True)

        if path == "/upload":
            return self.handle_upload(params)

        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
        except Exception:
            return self.send_json({"error": "Invalid JSON"}, 400)

        if path == "/api/mkdir":
            d = os.path.abspath(data.get("dir", DEFAULT_ROOT))
            name = os.path.basename(data.get("name", "").strip())
            if not name:
                return self.send_json({"error": "Invalid name"}, 400)
            full = os.path.join(d, name)
            try:
                os.makedirs(full, exist_ok=True)
            except OSError as e:
                return self.send_json({"error": str(e)}, 500)
            return self.send_json({"ok": True, "path": full})

        if path == "/api/mkfile":
            d = os.path.abspath(data.get("dir", DEFAULT_ROOT))
            name = os.path.basename(data.get("name", "").strip())
            if not name:
                return self.send_json({"error": "Invalid name"}, 400)
            full = os.path.join(d, name)
            try:
                if not os.path.exists(full):
                    open(full, "w", encoding="utf-8").close()
            except OSError as e:
                return self.send_json({"error": str(e)}, 500)
            return self.send_json({"ok": True, "path": full})

        if path == "/api/save":
            target = os.path.abspath(data.get("path", ""))
            try:
                with open(target, "w", encoding="utf-8", newline="") as f:
                    f.write(data.get("content", ""))
                return self.send_json({"ok": True})
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)

        if path == "/api/delete":
            paths = data.get("paths") or ([data["path"]] if data.get("path") else [])
            perm = bool(data.get("perm"))
            if not paths:
                return self.send_json({"error": "Nothing to delete"}, 400)
            for p in paths:
                target = os.path.abspath(p)
                if not os.path.lexists(target) or protected(target):
                    return self.send_json({"error": "Refusing to delete: " + target}, 400)
                try:
                    if perm or in_trash(target):
                        rm_any(target)
                    else:
                        os.makedirs(TRASH, exist_ok=True)
                        shutil.move(target, unique_path(os.path.join(TRASH, os.path.basename(target))))
                except Exception as e:
                    return self.send_json({"error": str(e)}, 500)
            return self.send_json({"ok": True})

        if path == "/api/emptytrash":
            try:
                if os.path.isdir(TRASH):
                    for n in os.listdir(TRASH):
                        rm_any(os.path.join(TRASH, n))
                return self.send_json({"ok": True})
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)

        if path == "/api/rename":
            src = os.path.abspath(data.get("path", ""))
            name = os.path.basename(data.get("name", "").strip())
            if not name or not os.path.lexists(src) or protected(src):
                return self.send_json({"error": "Invalid rename"}, 400)
            dst = os.path.join(os.path.dirname(src), name)
            if os.path.exists(dst):
                return self.send_json({"error": "Name already exists"}, 400)
            try:
                os.rename(src, dst)
                return self.send_json({"ok": True, "path": dst})
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)

        if path == "/api/paste":
            op = data.get("op", "copy")
            dest = os.path.abspath(data.get("dest", DEFAULT_ROOT))
            count = 0
            if not os.path.isdir(dest):
                return self.send_json({"error": "Destination not a folder"}, 400)
            for p in data.get("paths", []):
                src = os.path.abspath(p)
                if not os.path.lexists(src):
                    continue
                real_src = os.path.realpath(src)
                if os.path.isdir(src) and (os.path.realpath(dest) + "/").startswith(real_src.rstrip("/") + "/"):
                    return self.send_json({"error": "Can't put a folder inside itself"}, 400)
                dst = os.path.join(dest, os.path.basename(src))
                if op == "move" and os.path.abspath(dst) == src:
                    continue
                dst = unique_path(dst)
                try:
                    if op == "move":
                        if protected(src):
                            return self.send_json({"error": "Refusing to move " + src}, 400)
                        shutil.move(src, dst)
                    elif os.path.isdir(src):
                        shutil.copytree(src, dst, symlinks=True)
                    else:
                        shutil.copy2(src, dst)
                    count += 1
                except Exception as e:
                    return self.send_json({"error": str(e)}, 500)
            return self.send_json({"ok": True, "count": count})

        if path == "/api/clip":
            try:
                with open(CLIP_PATH, "w", encoding="utf-8") as f:
                    f.write(data.get("text", ""))
                os.chmod(CLIP_PATH, 0o600)
                return self.send_json({"ok": True})
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)

        if path == "/api/killpid":
            try:
                pid = int(data.get("pid"))
                if pid <= 1 or pid == os.getpid():
                    return self.send_json({"error": "Refused"}, 400)
                os.kill(pid, signal.SIGTERM)
                return self.send_json({"ok": True})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        if path == "/api/kill":
            p = PROCS.get(data.get("id"))
            if p and p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                    threading.Timer(2.0, lambda: p.poll() is None and os.killpg(p.pid, signal.SIGKILL)).start()
                except Exception:
                    pass
            return self.send_json({"ok": True})

        if path == "/api/xinput":
            if not shutil.which("xdotool"):
                return self.send_json({"error": "Install xdotool (Arch: sudo pacman -S xdotool)"}, 500)
            try:
                return self.send_json({"ok": x_input(data)})
            except Exception as e:
                return self.send_json({"error": str(e)}, 500)

        if path == "/api/launch":
            err = x_launch(data)
            return self.send_json({"ok": True} if not err else {"error": err}, 200 if not err else 400)

        if path == "/api/exec_stream":
            return self.handle_exec(data)

        self.send_json({"error": "Unknown endpoint"}, 404)

    @property
    def is_tls(self):
        return isinstance(self.connection, ssl.SSLSocket)

    def _hostname(self):
        h = self.headers.get("Host", "localhost")
        return h.rsplit(":", 1)[0] if not h.startswith("[") else h.split("]")[0] + "]"

    def serve_pre_auth(self, path):
        if path == "/ca.crt":
            try:
                data = open(os.path.join(TLS_DIR, "ca.crt"), "rb").read()
            except OSError:
                self.send_error(404, "TLS not ready (openssl missing?)")
                return True
            self.send_bytes(data, "application/x-x509-ca-cert", extra={"Content-Disposition": 'attachment; filename="cloud-os-ca.crt"'})
            return True
        if path == "/pwa-check":
            try:
                nm, ips = json.load(open(os.path.join(TLS_DIR, "server.ids")))
                info = "Visiting host: %s<br>Certificate covers IPs: %s<br>Names: %s<br>%s" % (
                    html.escape(self._hostname()), ", ".join(ips), ", ".join(nm),
                    "<b class=ok>Host IS in certificate</b>" if self._hostname() in ips + nm else "<b class=no>Host is NOT in certificate: restart service: sudo systemctl restart lapcloud</b>")
            except Exception as e:
                info = "No certificate info (%s)" % html.escape(str(e))
            self.send_bytes(PWACHECK_HTML.replace("<h2>PWA install check</h2>", "<h2>PWA install check</h2><div class=r>" + info + "</div>").encode(), "text/html; charset=utf-8")
            return True
        if path == "/setup":
            h = self._hostname()
            page = SETUP_HTML.replace("__HTTPS__", "https://%s:%d" % (h, TLS_PORT)).replace("__HTTP__", "http://%s:%d" % (h, PORT))
            self.send_bytes(page.encode(), "text/html; charset=utf-8")
            return True
        if path.startswith("/vendor/"):
            name = path[8:]
            fp = os.path.join(VENDOR_DIR, name)
            if name in VENDOR and os.path.isfile(fp):
                ct = "text/css" if name.endswith(".css") else "application/javascript"
                self.send_bytes(open(fp, "rb").read(), ct, cache="public, max-age=86400")
            else:
                self.send_error(404)
            return True
        return False

    def handle_ws_term(self, params):
        key = self.headers.get("Sec-WebSocket-Key", "")
        origin = self.headers.get("Origin", "")
        if "websocket" not in self.headers.get("Upgrade", "").lower() or not key:
            return self.send_error(400)
        if origin and urllib.parse.urlparse(origin).netloc != self.headers.get("Host", ""):
            return self.send_error(403)
        sid = re.sub(r"[^A-Za-z0-9_-]", "", params.get("sid", [""])[0])[:40] or ("t" + os.urandom(4).hex())
        def num(k, d, lo, hi):
            try:
                return max(lo, min(hi, int(params.get(k, [d])[0])))
            except ValueError:
                return d
        cols, rows = num("cols", 80, 10, 500), num("rows", 24, 2, 300)
        cwd = os.path.abspath(params.get("cwd", [""])[0] or os.path.expanduser("~"))
        if not os.path.isdir(cwd):
            cwd = os.path.expanduser("~")
        with TERM_LOCK:
            sess = TERM_SESS.get(sid)
            if sess is None or sess.dead:
                if len(TERM_SESS) >= 8:
                    return self.send_error(429, "Too many sessions")
                try:
                    sess = TermSession(sid, cwd, cols, rows)
                except Exception as e:
                    print("pty spawn failed:", e, flush=True)
                    return self.send_error(500, "pty failed")
                TERM_SESS[sid] = sess
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        self.close_connection = True
        self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          "Sec-WebSocket-Accept: %s\r\n\r\n" % accept).encode())
        self.wfile.flush()
        ws = WSConn(self.connection)
        ws.send(1, json.dumps({"t": "ready", "sid": sid}).encode())
        with sess.lock:
            if sess.buf:
                ws.send(2, bytes(sess.buf))
            old, sess.client = sess.client, ws
        if old:
            old.send(1, b'{"t":"taken"}')
            old.stop()
        sess.resize(cols, rows)

        def on_msg(op, data):
            sess.last = time.time()
            if op == 2:
                return sess.write(data)
            try:
                m = json.loads(data.decode("utf-8", "replace"))
            except ValueError:
                return
            t = m.get("t")
            if t == "i":
                sess.write(str(m.get("d", "")).encode("utf-8", "replace"))
            elif t == "r":
                try:
                    sess.resize(max(10, min(500, int(m["c"]))), max(2, min(300, int(m["r"]))))
                except (KeyError, ValueError, TypeError):
                    pass
            elif t == "p":
                ws.send(1, b'{"t":"pong"}')
            elif t == "k":
                sess.kill()
                ws.stop()
        try:
            ws.run(on_msg)
        finally:
            with sess.lock:
                if sess.client is ws:
                    sess.client = None
            sess.last = time.time()

    def handle_ws_audio(self, params):
        key = self.headers.get("Sec-WebSocket-Key", "")
        origin = self.headers.get("Origin", "")
        if "websocket" not in self.headers.get("Upgrade", "").lower() or not key:
            return self.send_error(400)
        if origin and urllib.parse.urlparse(origin).netloc != self.headers.get("Host", ""):
            return self.send_error(403)
        mute = params.get("mute", ["0"])[0] == "1"
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        self.close_connection = True
        self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          "Sec-WebSocket-Accept: %s\r\n\r\n" % accept).encode())
        self.wfile.flush()
        ws = WSConn(self.connection)
        routed = False
        proc = None
        try:
            if mute:
                audio_route(True)
                routed = True
                time.sleep(0.3)
            src = "cloud_stream.monitor" if mute else ((_pactl("get-default-sink") + ".monitor") if _pactl("get-default-sink") else "@DEFAULT_MONITOR@")
            cmds = []
            if shutil.which("parec"):
                cmds.append(["parec", "-d", src, "--format=s16le", "--rate=44100", "--channels=2", "--latency-msec=40"])
            if shutil.which("ffmpeg"):
                cmds.append(["ffmpeg", "-loglevel", "error", "-f", "pulse", "-i", src, "-f", "s16le", "-ar", "44100", "-ac", "2", "-"])
            if not cmds:
                ws.send(1, json.dumps({"error": "Install libpulse (Arch: sudo pacman -S libpulse)"}).encode())
            else:
                proc = subprocess.Popen(cmds[0], env=_pa_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                def pump():
                    carry = b""
                    fd = proc.stdout.fileno()
                    while ws.alive:
                        try:
                            r, _, _ = select.select([fd], [], [], 1.0)
                        except (OSError, ValueError):
                            break
                        if not r:
                            continue
                        try:
                            d = os.read(fd, 8192)
                        except OSError:
                            break
                        if not d:
                            break
                        d = carry + d
                        k = len(d) - (len(d) % 4)
                        carry, d = d[k:], d[:k]
                        if d and len(ws.out) < 262144:
                            ws.send(2, d)
                    if ws.alive:
                        ws.send(1, json.dumps({"error": "Audio capture stopped (is PipeWire/PulseAudio running?)"}).encode())
                        time.sleep(0.4)
                        ws.stop()
                threading.Thread(target=pump, daemon=True).start()
            ws.run(lambda op, data: None)
        finally:
            ws.alive = False
            if proc:
                try:
                    proc.kill()
                    proc.wait(timeout=3)
                except Exception:
                    pass
            if routed:
                audio_route(False)

    def handle_exec(self, data):
        cmd = data.get("cmd", "").strip()
        sid = str(data.get("id", ""))
        cwd = os.path.abspath(data.get("cwd", DEFAULT_ROOT))
        if not os.path.isdir(cwd):
            cwd = DEFAULT_ROOT
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        wrapped = cmd + "\n__ec=$?\nprintf '\\n\\x1eCWD:%s\\x1e' \"$PWD\"\nexit $__ec\n"
        env = dict(os.environ)
        env.update({"TERM": "xterm-256color", "FORCE_COLOR": "1", "PYTHONUNBUFFERED": "1"})
        try:
            p = subprocess.Popen(["bash", "-c", wrapped], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, start_new_session=True, env=env)
        except Exception as e:
            self.wfile.write(f"{e}\n\x1eEXIT:1\x1e".encode())
            return
        PROCS[sid] = p
        fd = p.stdout.fileno()
        t0 = time.time()
        try:
            while True:
                r, _, _ = select.select([fd], [], [], 0.4)
                if r:
                    chunk = os.read(fd, 8192)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
                elif p.poll() is not None:
                    break
                if time.time() - t0 > EXEC_TIMEOUT:
                    os.killpg(p.pid, signal.SIGKILL)
                    self.wfile.write(b"\n[killed: exceeded time limit]\n")
                    break
            p.wait(timeout=3)
        except (BrokenPipeError, ConnectionResetError):
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                pass
        except Exception:
            pass
        finally:
            PROCS.pop(sid, None)
        try:
            code = p.returncode if p.returncode is not None else 1
            self.wfile.write(f"\n\x1eEXIT:{code}\x1e".encode())
            self.wfile.flush()
        except Exception:
            pass

    def handle_upload(self, params):
        target_dir = os.path.abspath(params.get("path", [DEFAULT_ROOT])[0])
        ctype = self.headers.get("Content-Type", "")
        total_len = int(self.headers.get("Content-Length", 0))
        if "boundary=" not in ctype or not os.path.isdir(target_dir):
            self.close_connection = True
            return self.send_json({"error": "Bad upload"}, 400, close=True)
        boundary = ctype.split("boundary=")[1].strip().strip('"').encode()
        delim = b"\r\n--" + boundary
        first_delim = b"--" + boundary + b"\r\n"
        remaining, buf, out_file, state = total_len, b"", None, "INIT"
        keep = len(boundary) + 8
        saved = []
        try:
            while remaining > 0 or buf:
                if remaining > 0:
                    chunk = self.rfile.read(min(262144, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    buf += chunk
                if state == "INIT":
                    if buf.startswith(first_delim):
                        buf = buf[len(first_delim):]
                        state = "HEADERS"
                    elif remaining == 0:
                        break
                elif state == "HEADERS":
                    he = buf.find(b"\r\n\r\n")
                    if he != -1:
                        raw_hdr = buf[:he].decode("utf-8", errors="replace")
                        buf = buf[he + 4:]
                        fname = None
                        for line in raw_hdr.split("\r\n"):
                            if "filename=" in line:
                                fname = os.path.basename(line.split("filename=")[1].strip().strip('"'))
                        if fname:
                            fp = unique_path(os.path.join(target_dir, fname))
                            out_file = open(fp, "wb")
                            saved.append(fp)
                        state = "BODY"
                    elif remaining == 0:
                        break
                elif state == "BODY":
                    idx = buf.find(delim)
                    if idx != -1:
                        if out_file:
                            out_file.write(buf[:idx])
                            out_file.close()
                            out_file = None
                        buf = buf[idx + len(delim):]
                        if buf.startswith(b"--"):
                            break
                        if buf.startswith(b"\r\n"):
                            buf = buf[2:]
                        state = "HEADERS"
                    elif remaining > 0 and len(buf) > keep:
                        if out_file:
                            out_file.write(buf[:-keep])
                        buf = buf[-keep:]
                    elif remaining == 0:
                        if out_file:
                            out_file.write(buf)
                        buf = b""
                        break
        finally:
            if out_file:
                out_file.close()
        while remaining > 0:
            c = self.rfile.read(min(262144, remaining))
            if not c:
                break
            remaining -= len(c)
        self.send_json({"ok": True, "saved": saved})

if __name__ == "__main__":
    server = None
    for p in [PORT] * 3 + list(range(PORT + 1, PORT + 60)):
        try:
            server = ThreadingHTTPServer(("0.0.0.0", p), CloudHandler)
            if p != PORT:
                print("port %s busy, using %s instead" % (PORT, p), flush=True)
            PORT = p
            break
        except OSError as e:
            print("bind failed on %s: %s" % (p, e), flush=True)
            if p == PORT:
                time.sleep(1)
    if server is None:
        raise SystemExit("cannot bind any port near %s" % PORT)
    tls = None
    if TLS_ON:
        try:
            pair = ensure_tls()
            if pair:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                ctx.load_cert_chain(*pair)
                tls = None
                for tp in [TLS_PORT] + list(range(TLS_PORT + 1, TLS_PORT + 30)):
                    try:
                        tls = TLSServer(("0.0.0.0", tp), CloudHandler)
                        TLS_PORT = tp
                        break
                    except OSError:
                        continue
                if tls is None:
                    raise OSError("no free HTTPS port")
                tls.ctx = ctx
                def _tls_watch():
                    last = os.path.getmtime(pair[0])
                    while True:
                        time.sleep(15)
                        try:
                            np = ensure_tls()
                            m = os.path.getmtime(np[0])
                            if m != last:
                                ctx.load_cert_chain(*np)
                                last = m
                                print("TLS cert reloaded (IP changed)", flush=True)
                        except Exception as e:
                            print("tls watch:", e, flush=True)
                threading.Thread(target=_tls_watch, daemon=True).start()
                threading.Thread(target=tls.serve_forever, daemon=True).start()
                print(f"HTTPS on port {TLS_PORT}", flush=True)
        except Exception as e:
            print("HTTPS disabled:", e, flush=True)
    threading.Thread(target=ensure_vendor, daemon=True).start()
    threading.Thread(target=_term_reaper, daemon=True).start()
    try:
        with open(os.path.expanduser("~/.config/lapcloud.port"), "w") as f:
            json.dump({"port": PORT, "tls": TLS_PORT if tls else 0}, f)
    except OSError:
        pass
    print(f"LapCloud running on port {PORT}", flush=True)
    server.serve_forever()
