#!/usr/bin/env python3
"""Interface web locale du téléchargeur YouTube.

Serveur de la bibliothèque standard uniquement (aucune dépendance ajoutée).
Réutilise le moteur de downloader.py. Écoute uniquement sur 127.0.0.1.
Lancez : python3 webapp.py puis ouvrez http://127.0.0.1:8765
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

jobs = {}
jobs_lock = threading.Lock()


class Job:
    def __init__(self, url: str, height: int):
        self.id = uuid.uuid4().hex[:12]
        self.url = url
        self.height = height
        self.percent = 0.0
        self.message = "Démarrage…"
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
            download(self.url, self.height, OUTDIR, cb=self.cb, state=self)
            self.status, self.percent, self.message = "done", 100.0, "✅ Téléchargement terminé."
        except Cancelled:
            self.status, self.message = "cancelled", "⛔ Annulé."
        except Exception as e:
            self.status, self.message = "error", f"❌ {e}"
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
    files = [f for f in OUTDIR.iterdir() if f.is_file() and f.suffix.lower() in {".mp4", ".mkv", ".webm"}]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"name": f.name, "size": f.stat().st_size} for f in files]


def start_job(url, quality_label):
    height = QUALITY_BY_LABEL.get(quality_label)
    if not height or not url.strip():
        return None
    job = Job(url.strip(), height)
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
<title>Téléchargeur YouTube</title>
<style>
  :root { --bg:#0f1420; --card:#1a2233; --accent:#ff4d4d; --ok:#2ecc71; --txt:#e8ecf4; --muted:#8b96ab; }
  * { box-sizing:border-box; margin:0; }
  body { background:var(--bg); color:var(--txt); font-family:'Segoe UI',system-ui,sans-serif; min-height:100vh; display:flex; justify-content:center; padding:32px 16px; }
  .app { width:100%; max-width:720px; }
  h1 { font-size:1.5rem; margin-bottom:4px; }
  h1 span { color:var(--accent); }
  .sub { color:var(--muted); font-size:.9rem; margin-bottom:24px; }
  .card { background:var(--card); border-radius:14px; padding:22px; margin-bottom:18px; box-shadow:0 4px 20px rgba(0,0,0,.35); }
  label { display:block; font-size:.85rem; color:var(--muted); margin:12px 0 6px; }
  input[type=text], select { width:100%; padding:11px 13px; border-radius:9px; border:1px solid #2c3a50; background:#0d1220; color:var(--txt); font-size:1rem; outline:none; }
  input[type=text]:focus, select:focus { border-color:var(--accent); }
  .row { display:flex; gap:12px; }
  .row > div { flex:1; }
  button { cursor:pointer; border:none; border-radius:9px; padding:12px 20px; font-size:1rem; font-weight:600; color:#fff; transition:filter .15s; }
  button:hover { filter:brightness(1.15); }
  button:disabled { opacity:.45; cursor:not-allowed; }
  .go { background:var(--accent); width:100%; margin-top:18px; font-size:1.05rem; }
  .cancel { background:#3a4358; }
  .bar { height:12px; background:#0d1220; border-radius:7px; overflow:hidden; margin-top:14px; }
  .bar > div { height:100%; width:0%; background:linear-gradient(90deg,var(--accent),#ff8a5c); transition:width .4s; border-radius:7px; }
  .status { font-size:.9rem; color:var(--muted); margin-top:8px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .log { font-family:ui-monospace,Consolas,monospace; font-size:.78rem; color:var(--muted); background:#0d1220; border-radius:9px; padding:12px; max-height:140px; overflow-y:auto; margin-top:12px; line-height:1.5; }
  table { width:100%; border-collapse:collapse; font-size:.88rem; }
  td { padding:9px 6px; border-bottom:1px solid #232c40; }
  td a { color:#6cb6ff; text-decoration:none; font-weight:600; }
  td.size { color:var(--muted); text-align:right; white-space:nowrap; }
  .empty { color:var(--muted); font-size:.88rem; text-align:center; padding:14px; }
  .done td a { color:var(--ok); }
</style>
</head>
<body>
<div class="app">
  <h1>📥 Téléchargeur <span>YouTube</span></h1>
  <div class="sub">240p → 2160p · 60 fps prioritaire · MP4 · serveur local 127.0.0.1</div>

  <div class="card">
    <label>URL de la vidéo</label>
    <input type="text" id="url" placeholder="https://www.youtube.com/watch?v=…" autocomplete="off">
    <div class="row">
      <div>
        <label>Qualité</label>
        <select id="quality">__QUALITIES__</select>
      </div>
    </div>
    <button class="go" id="go">⬇ Télécharger</button>
    <button class="cancel" id="cancel" disabled>Annuler</button>
    <div class="bar"><div id="fill"></div></div>
    <div class="status" id="status">Prêt.</div>
    <div class="log" id="log" hidden></div>
  </div>

  <div class="card">
    <label style="margin-top:0">Fichiers téléchargés (dossier downloads/)</label>
    <div id="files" class="empty">Aucun fichier pour l'instant.</div>
  </div>
</div>

<script>
let jobId = null, timer = null;
const $ = id => document.getElementById(id);
const esc = s => { const d = document.createElement('div'); d.textContent = s; return d.innerHTML; };

$('go').onclick = async () => {
  const url = $('url').value.trim();
  if (!url) { $('status').textContent = 'Collez d'+"'"+'une URL.'; return; }
  const r = await fetch('/api/start', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({url, quality: $('quality').value})});
  const d = await r.json();
  if (!d.id) { $('status').textContent = 'Requête invalide.'; return; }
  jobId = d.id;
  $('go').disabled = true; $('cancel').disabled = false;
  $('log').hidden = false; $('log').innerHTML = '';
  $('fill').style.width = '0%';
  $('status').textContent = 'Démarrage…';
  timer = setInterval(poll, 800);
};

$('cancel').onclick = async () => {
  if (!jobId) return;
  await fetch('/api/cancel', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({id: jobId})});
};

async function poll() {
  if (!jobId) return;
  const r = await fetch('/api/status?id=' + jobId);
  if (!r.ok) { clearInterval(timer); return; }
  const d = await r.json();
  $('fill').style.width = d.percent + '%';
  $('status').textContent = d.message;
  $('log').innerHTML = d.log.map(esc).join('<br>');
  $('log').scrollTop = $('log').scrollHeight;
  if (d.status !== 'running') {
    clearInterval(timer); timer = null;
    $('go').disabled = false; $('cancel').disabled = true;
    jobId = null;
    refreshFiles();
  }
}

async function refreshFiles() {
  const r = await fetch('/api/files');
  const files = await r.json();
  if (!files.length) { $('files').className = 'empty'; $('files').textContent = "Aucun fichier pour l'instant."; return; }
  $('files').className = '';
  $('files').innerHTML = '<table>' + files.map(f =>
    '<tr class="done"><td><a href="/api/file?name=' + encodeURIComponent(f.name) + '">⬇ ' + esc(f.name) + '</a></td>' +
    '<td class="size">' + (f.size/1048576).toFixed(1) + ' Mo</td></tr>').join('') + '</table>';
}
refreshFiles();
</script>
</body>
</html>
"""


def render_page():
    options = "".join(
        f'<option value="{label}"{" selected" if label == "1080p" else ""}>{label}</option>'
        for label in QUALITY_BY_LABEL
    )
    return PAGE.replace("__QUALITIES__", options)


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
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "video/mp4")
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
            jid = start_job(str(body.get("url", "")), str(body.get("quality", "")))
            self._json({"id": jid}, 400 if not jid else 200)
        elif route == "/api/cancel":
            job = jobs.get(str(body.get("id", "")))
            if job:
                job.cancel = True
                job.message = "Annulation…"
            self._json({"ok": bool(job)})
        else:
            self._json({"error": "not found"}, 404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    OUTDIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"🌐 Interface web : http://{HOST}:{PORT}  (Ctrl+C pour arrêter)")
    threading.Timer(0.8, webbrowser.open, args=(f"http://{HOST}:{PORT}",)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrêté.")
