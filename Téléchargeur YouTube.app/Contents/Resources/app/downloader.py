#!/usr/bin/env python3
"""Téléchargeur de vidéos YouTube (240p → 2160p, jusqu'à 60 fps).

Utilisable en bibliothèque (import download) ou en ligne de commande.
"""

import argparse
import sys
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    sys.exit("yt-dlp n'est pas installé. Lancez : pip install -r requirements.txt")

try:
    from imageio_ffmpeg import get_ffmpeg_exe

    _FFMPEG = get_ffmpeg_exe()
except ImportError:
    _FFMPEG = "ffmpeg"

QUALITIES = {
    "1": ("240p", 240),
    "2": ("360p", 360),
    "3": ("480p", 480),
    "4": ("720p", 720),
    "5": ("1080p", 1080),
    "6": ("1440p", 1440),
    "7": ("2160p", 2160),
}

QUALITY_BY_LABEL = {label: height for label, height in QUALITIES.values()}
QUALITY_BY_LABEL["max"] = None


class Cancelled(Exception):
    """Levée quand l'utilisateur annule le téléchargement."""


def format_selector(height: int) -> str:
    """Préfère la vidéo en 60 fps à la hauteur demandée, sinon la meilleure <= hauteur."""
    return (
        f"bestvideo[height<={height}][fps<=60]+bestaudio/"
        f"bestvideo[height<={height}]+bestaudio/"
        f"best[height<={height}]/best"
    )


def _human_speed(speed):
    if not speed:
        return "?"
    for unit in ("o/s", "Ko/s", "Mo/s", "Go/s"):
        if speed < 1024:
            return f"{speed:.1f}{unit}"
        speed /= 1024
    return f"{speed:.1f}To/s"


def _eta_str(eta):
    if eta is None:
        return "?"
    m, s = divmod(int(eta), 60)
    return f"{m:02d}:{s:02d}"


def make_hook(cb=None, state=None):
    """Crée un hook de progression yt-dlp ; cb(percent, message) si fourni."""

    def hook(d):
        if state and state.get("cancel"):
            raise Cancelled()
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes", 0)
            pct = (done / total * 100) if total else None
            msg = (
                f"{d.get('filename', '').rsplit('/', 1)[-1]} — "
                f"{_human_speed(d.get('speed'))} — ETA {_eta_str(d.get('eta'))}"
            )
            if cb:
                cb(pct, msg)
            else:
                p = f"{pct:.1f}%" if pct is not None else "…"
                print(f"\r  Téléchargement… {p} — {msg}   ", end="", flush=True)
        elif d["status"] == "finished":
            if cb:
                cb(100.0, "Fusion vidéo + audio (ffmpeg)…")
            else:
                print("\n  Fusion vidéo + audio (ffmpeg)…")

    return hook


def build_opts(height, outdir: Path, cb=None, state=None, options: dict = None) -> dict:
    o = options or {}
    opts = {
        "format": format_selector(height) if height else "bestvideo+bestaudio/best",
        "outtmpl": str(outdir / "%(title)s [%(height)sp%(fps)sfps].%(ext)s"),
        "merge_output_format": o.get("container", "mp4"),
        "ffmpeg_location": _FFMPEG,
        "restrictfilenames": True,
        "noprogress": cb is not None,
        "quiet": True,
        "no_warnings": False,
        "progress_hooks": [make_hook(cb, state)],
    }

    audio = o.get("audio")
    postprocessors = []
    if audio:
        opts["format"] = "bestaudio/best"
        opts["outtmpl"] = str(outdir / "%(title)s.%(ext)s")
        postprocessors.append({
            "key": "FFmpegExtractAudio",
            "preferredcodec": audio,
            "preferredquality": "0",
        })

    if not o.get("playlist", False):
        opts["noplaylist"] = True

    subs = o.get("subs")
    if subs:
        opts["writesubtitles"] = True
        opts["subtitleslangs"] = ["all"] if subs == "all" else [subs]

    if o.get("embed"):
        opts["writethumbnail"] = True
        postprocessors.append({"key": "FFmpegMetadata"})
        postprocessors.append({"key": "EmbedThumbnail"})

    rate = o.get("rate")
    if rate:
        try:
            opts["ratelimit"] = float(rate) * 1024 * 1024
        except (TypeError, ValueError):
            pass

    if postprocessors:
        opts["postprocessors"] = postprocessors
    return opts


def download(url: str, height, outdir: Path, cb=None, state=None, options: dict = None) -> Path:
    """Télécharge la vidéo ; renvoie le dossier de destination.

    cb(percent, message) est appelé pendant le téléchargement.
    Mettre state["cancel"] = True pour annuler.
    options : dict (container, audio, subs, playlist, embed, rate).
    """
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    try:
        with yt_dlp.YoutubeDL(build_opts(height, outdir, cb, state, options)) as ydl:
            ydl.download([url])
    except (Cancelled, yt_dlp.utils.DownloadError) as e:
        if state and state.get("cancel"):
            raise Cancelled() from e
        raise
    return outdir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Télécharge une vidéo YouTube en 240p, 360p, 480p, 720p, 1080p, 1440p ou 2160p (60 fps)."
    )
    parser.add_argument("url", nargs="?", help="URL de la vidéo YouTube")
    parser.add_argument(
        "-q", "--quality",
        choices=list(QUALITY_BY_LABEL),
        help="Qualité (si omis, menu interactif)",
    )
    parser.add_argument("-o", "--output", default="downloads", help="Dossier de destination (défaut : downloads)")
    args = parser.parse_args()

    url = args.url or input("URL de la vidéo YouTube : ").strip()
    if not url:
        sys.exit("Aucune URL fournie.")

    if args.quality:
        height = QUALITY_BY_LABEL[args.quality]
    else:
        print("\nQualités disponibles (60 fps max) :")
        for key, (label, _) in QUALITIES.items():
            print(f"  {key}. {label}")
        while True:
            choice = input("Choisissez la qualité [1-7] : ").strip()
            if choice in QUALITIES:
                height = QUALITIES[choice][1]
                break
            print("Choix invalide, réessayez.")

    print(f"\nCible : {url}\nQualité : {height}p (jusqu'à 60 fps)\nDossier : {args.output}\n")
    try:
        download(url, height, Path(args.output))
        print("\n✅ Téléchargement terminé.")
    except Cancelled:
        print("\nAnnulé.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nAnnulé.")
