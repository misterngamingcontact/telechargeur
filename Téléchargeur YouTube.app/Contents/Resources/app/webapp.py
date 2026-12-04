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


FALLBACK = """<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Telechargeur YouTube</title></head><body style="font-family:sans-serif;background:#0b0d10;color:#e8eaed;padding:40px"><h1>Telechargeur YouTube</h1><p>Le fichier site.html est introuvable a cote de webapp.py. Reinstallez depuis le depot GitHub.</p></body></html>"""


def render_page():
    p = Path(__file__).resolve().parent / "site.html"
    if p.exists():
        return p.read_text(encoding="utf-8")
    return FALLBACK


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
