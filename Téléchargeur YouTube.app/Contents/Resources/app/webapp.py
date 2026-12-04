#!/usr/bin/env python3
"""Interface web locale du téléchargeur YouTube (serveur : bibliothèque standard).

Lancez : python3 webapp.py puis ouvrez http://127.0.0.1:8765
Écoute uniquement sur 127.0.0.1.
"""

import json
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from downloader import QUALITY_BY_LABEL, Cancelled, download

HOST = "127.0.0.1"
PORT = 8765
OUTDIR = Path(__file__).resolve().parent / "downloads"
MAX_LOG = 60
MEDIA_EXT = {".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".opus"}

CONTAINERS = ["mp4", "mkv", "webm"]
AUDIO_CODECS = ["mp3", "m4a", "opus"]
SUB_LANGS = ["", "fr", "en", "es", "de", "all"]

jobs = {}
jobs_lock = threading.Lock()


class Job:
    def __init__(self, url: str, height, options: dict):
        self.id = uuid.uuid4().hex[:12]
        self.url = url
        self.height = height
        self.options = options
        self.percent = 0.0
        self.message = "Demarrage..."
        self.status = "running"
        self.cancel = False
        self._last_msg = None
        self.log = []
        self.thread = threading.Thread(target=self._run, daemon=True)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def cb(self, pct, msg):
        if pct is not None:
            self.percent = pct
        if msg != self._last_msg:
            self._last_msg = msg
            self.log.append(msg)
            if len(self.log) > MAX_LOG:
                del self.log[: len(self.log) - MAX_LOG]
        self.message = msg

    def _run(self):
        try:
            download(self.url, self.height, OUTDIR, cb=self.cb, state=self, options=self.options)
            self.status, self.percent, self.message = "done", 100.0, "Termine."
        except Cancelled:
            self.status, self.message = "cancelled", "Annule."
        except Exception as e:
            self.status, self.message = "error", f"Erreur : {e}"
        self.log.append(self.message)

    def to_dict(self):
        return {
            "id": self.id, "url": self.url, "height": self.height,
            "percent": round(self.percent, 1), "message": self.message,
            "status": self.status, "log": self.log,
        }


def list_files():
    if not OUTDIR.is_dir():
        return []
    files = [f for f in OUTDIR.iterdir() if f.is_file() and f.suffix.lower() in MEDIA_EXT]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"name": f.name, "size": f.stat().st_size} for f in files]


def sanitize_options(body: dict) -> dict:
    o = {}
    if body.get("container") in CONTAINERS:
        o["container"] = body["container"]
    if body.get("audio") in AUDIO_CODECS:
        o["audio"] = body["audio"]
    if body.get("subs") in SUB_LANGS and body.get("subs"):
        o["subs"] = body["subs"]
    o["playlist"] = bool(body.get("playlist"))
    o["embed"] = bool(body.get("embed"))
    try:
        if float(body.get("rate") or 0) > 0:
            o["rate"] = float(body["rate"])
    except (TypeError, ValueError):
        pass
    return o


def start_job(url: str, quality_label: str, options: dict):
    if not url.strip():
        return None
    if quality_label not in QUALITY_BY_LABEL:
        return None
    job = Job(url.strip(), QUALITY_BY_LABEL[quality_label], options)
    with jobs_lock:
        jobs[job.id] = job
    OUTDIR.mkdir(parents=True, exist_ok=True)
    job.thread.start()
    return job.id


PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Telechargeur YouTube</title>
<style>
  * { box-sizing:border-box; margin:0; }
  body { font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;
         background:#fff; color:#111; padding:40px 16px; display:flex; justify-content:center; }
  .app { width:100%; max-width:560px; }
  h1 { font-size:1.15rem; font-weight:600; letter-spacing:-.01em; }
  .sub { color:#777; font-size:.82rem; margin:4px 0 24px; }
  .banner { border:1px solid #ddd; border-radius:6px; padding:10px 12px; font-size:.82rem; color:#555; margin-bottom:20px; }
  .banner.ok { border-color:#bbb; color:#333; }
  .banner code { background:#f4f4f4; padding:1px 5px; border-radius:4px; font-size:.78rem; }
  label { display:block; font-size:.78rem; color:#777; margin:14px 0 5px; text-transform:uppercase; letter-spacing:.04em; }
  input[type=text], select { width:100%; padding:9px 10px; border:1px solid #ccc; border-radius:6px;
         font-size:.95rem; background:#fff; color:#111; outline:none; }
  input[type=text]:focus, select:focus { border-color:#111; }
  button { cursor:pointer; border:1px solid #111; background:#111; color:#fff; border-radius:6px;
           padding:10px 18px; font-size:.9rem; }
  button:hover { background:#333; }
  button:disabled { opacity:.4; cursor:not-allowed; }
  button.ghost { background:#fff; color:#111; }
  button.ghost:hover { background:#f2f2f2; }
  .go { width:100%; margin-top:20px; }
  .cancel { width:100%; margin-top:8px; }
  .bar { height:4px; background:#eee; border-radius:2px; overflow:hidden; margin-top:16px; }
  .bar > div { height:100%; width:0%; background:#111; transition:width .4s; }
  .status { font-size:.8rem; color:#777; margin-top:8px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .log { font-family:ui-monospace,Menlo,monospace; font-size:.72rem; color:#888; background:#fafafa;
         border:1px solid #eee; border-radius:6px; padding:10px; max-height:120px; overflow-y:auto;
         margin-top:10px; line-height:1.5; }
  details { margin-top:18px; border-top:1px solid #eee; padding-top:4px; }
  summary { cursor:pointer; font-size:.82rem; color:#777; padding:8px 0; user-select:none; }
  summary:hover { color:#111; }
  .grid { display:grid; grid-template-columns:1fr 1fr; gap:0 14px; }
  .hint { font-size:.72rem; color:#999; margin-top:3px; }
  table { width:100%; border-collapse:collapse; font-size:.85rem; }
  td { padding:8px 4px; border-bottom:1px solid #eee; }
  td a { color:#111; text-decoration:underline; text-underline-offset:2px; }
  td.size { color:#999; text-align:right; white-space:nowrap; font-variant-numeric:tabular-nums; }
  .empty { color:#999; font-size:.85rem; text-align:center; padding:12px; }
  h2 { font-size:.78rem; color:#777; text-transform:uppercase; letter-spacing:.04em; margin:26px 0 4px; }
  .chk { display:flex; align-items:center; gap:8px; text-transform:none; letter-spacing:0; font-size:.85rem; color:#111; }
  .chk input { width:auto; }
</style>
</head>
<body>
<div class="app">
  <h1>Telechargeur YouTube</h1>
  <div class="sub">240p - 2160p, 60 fps prioritaire. Serveur local 127.0.0.1.</div>

  <div class="banner" id="banner">Verification du serveur...</div>

  <label>URL</label>
  <input type="text" id="url" placeholder="https://www.youtube.com/watch?v=..." autocomplete="off">

  <label>Qualite</label>
  <select id="quality">
    <option>240p</option><option>360p</option><option>480p</option><option>720p</option>
    <option selected>1080p</option><option>1440p</option><option>2160p</option><option>max</option>
  </select>

  <details>
    <summary>Plus d'options</summary>
    <div class="grid">
      <div>
        <label>Conteneur</label>
        <select id="container"><option>mp4</option><option>mkv</option><option>webm</option></select>
      </div>
      <div>
        <label>Audio seul</label>
        <select id="audio"><option value="">non</option><option>mp3</option><option>m4a</option><option>opus</option></select>
      </div>
      <div>
        <label>Sous-titres</label>
        <select id="subs"><option value="">aucun</option><option>fr</option><option>en</option><option>es</option><option>de</option><option value="all">toutes</option></select>
      </div>
      <div>
        <label>Vitesse max (Mo/s)</label>
        <input type="text" id="rate" placeholder="illimite">
      </div>
    </div>
    <label class="chk"><input type="checkbox" id="playlist"> Telecharger toute la playlist</label>
    <label class="chk"><input type="checkbox" id="embed"> Integrer metadonnees et miniature</label>
  </details>

  <button class="go" id="go">Telecharger</button>
  <button class="cancel ghost" id="cancel" disabled>Annuler</button>

  <div class="bar"><div id="fill"></div></div>
  <div class="status" id="status">Pret.</div>
  <div class="log" id="log" hidden></div>

  <h2>Fichiers telecharges</h2>
  <div id="files" class="empty">Aucun fichier.</div>
</div>

<script>
const LOCAL = "http://127.0.0.1:8765";
const API = ((location.protocol === "http:" || location.protocol === "https:")
  && (location.port === "8765" || location.hostname === "localhost")) ? "" : LOCAL;

const $ = id => document.getElementById(id);
const esc = s => { const d = document.createElement('div'); d.textContent = s; return d.innerHTML; };
let jobId = null, timer = null;

async function ping() {
  try {
    const r = await fetch(API + "/api/files");
    if (!r.ok) throw 0;
    $("banner").className = "banner ok";
    $("banner").textContent = "Serveur local connecte.";
    refreshFiles();
  } catch (e) {
    $("banner").className = "banner";
    $("banner").innerHTML = "Serveur local non lance. Dans un terminal :<br>" +
      "<code>cd ~/Downloads/telechargeur-main</code><br><code>python3 webapp.py</code>";
  }
}

function readOptions() {
  return {
    container: $("container").value,
    audio: $("audio").value || null,
    subs: $("subs").value || null,
    rate: parseFloat($("rate").value) || null,
    playlist: $("playlist").checked,
    embed: $("embed").checked,
  };
}

$("go").onclick = async () => {
  const url = $("url").value.trim();
  if (!url) { $("status").textContent = "Collez une URL."; return; }
  try {
    const r = await fetch(API + "/api/start", {method:"POST",
      headers:{"Content-Type":"application/json"},
      body: JSON.stringify({url, quality: $("quality").value, ...readOptions()})});
    const d = await r.json();
    if (!d.id) { $("status").textContent = "Requete invalide."; return; }
    jobId = d.id;
    $("go").disabled = true; $("cancel").disabled = false;
    $("log").hidden = false; $("log").innerHTML = "";
    $("fill").style.width = "0%";
    $("status").textContent = "Demarrage...";
    timer = setInterval(poll, 800);
  } catch (e) { $("status").textContent = "Serveur inaccessible."; }
};

$("cancel").onclick = async () => {
  if (!jobId) return;
  try {
    await fetch(API + "/api/cancel", {method:"POST",
      headers:{"Content-Type":"application/json"}, body: JSON.stringify({id: jobId})});
  } catch (e) {}
};

async function poll() {
  if (!jobId) return;
  const r = await fetch(API + "/api/status?id=" + jobId);
  if (!r.ok) { clearInterval(timer); return; }
  const d = await r.json();
  $("fill").style.width = d.percent + "%";
  $("status").textContent = d.message;
  $("log").innerHTML = d.log.map(esc).join("<br>");
  $("log").scrollTop = $("log").scrollHeight;
  if (d.status !== "running") {
    clearInterval(timer); timer = null;
    $("go").disabled = false; $("cancel").disabled = true;
    jobId = null;
    refreshFiles();
  }
}

async function refreshFiles() {
  try {
    const r = await fetch(API + "/api/files");
    const files = await r.json();
    if (!files.length) { $("files").className = "empty"; $("files").textContent = "Aucun fichier."; return; }
    $("files").className = "";
    $("files").innerHTML = "<table>" + files.map(f =>
      '<tr><td><a href="' + API + '/api/file?name=' + encodeURIComponent(f.name) + '">' + esc(f.name) + '</a></td>' +
      '<td class="size">' + (f.size/1048576).toFixed(1) + ' Mo</td></tr>').join("") + "</table>";
  } catch (e) {}
}

ping();
</script>
</body>
</html>
"""


def render_page():
    return PAGE


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _json(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0 or length > 8192:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode())
        except (ValueError, UnicodeDecodeError):
            return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        route = parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        if route == "/":
            page = render_page().encode()
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
        elif route == "/api/status":
            job = jobs.get(query.get("id", ""))
            self._json(job.to_dict() if job else {"error": "unknown job"}, 404 if not job else 200)
        elif route == "/api/files":
            self._json(list_files())
        elif route == "/api/file":
            name = Path(unquote(query.get("name", ""))).name
            path = OUTDIR / name
            if not path.is_file() or path.parent != OUTDIR:
                self._json({"error": "not found"}, 404)
                return
            ctype = {"mp3": "audio/mpeg", "m4a": "audio/mp4", "opus": "audio/ogg",
                     "mkv": "video/x-matroska", "webm": "video/webm"}.get(path.suffix.lstrip("."), "video/mp4")
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition", f'attachment; filename="{name}"'.encode("ascii", "ignore").decode())
            self.send_header("Content-Length", str(path.stat().st_size))
            self.end_headers()
            with path.open("rb") as f:
                while chunk := f.read(65536):
                    self.wfile.write(chunk)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        route = urlparse(self.path).path
        body = self._read_body()
        if route == "/api/start":
            jid = start_job(str(body.get("url", "")), str(body.get("quality", "")),
                            sanitize_options(body))
            self._json({"id": jid}, 400 if not jid else 200)
        elif route == "/api/cancel":
            job = jobs.get(str(body.get("id", "")))
            if job:
                job.cancel = True
                job.message = "Annulation..."
            self._json({"ok": bool(job)})
        else:
            self._json({"error": "not found"}, 404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    OUTDIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Interface web : http://{HOST}:{PORT}  (Ctrl+C pour arreter)")
    threading.Timer(0.8, webbrowser.open, args=(f"http://{HOST}:{PORT}",)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrete.")
