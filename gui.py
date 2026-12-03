#!/usr/bin/env python3
"""Interface graphique du téléchargeur YouTube (tkinter)."""

import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from downloader import Cancelled, QUALITY_BY_LABEL, download, _FFMPEG


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Téléchargeur YouTube — 240p → 2160p (60 fps)")
        self.geometry("720x520")
        self.minsize(640, 460)

        self.state = {"cancel": False}
        self.worker = None

        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}
        main = ttk.Frame(self)
        main.pack(fill="both", expand=True, **pad)

        form = ttk.LabelFrame(main, text="Vidéo")
        form.pack(fill="x", **pad)

        ttk.Label(form, text="URL :").grid(row=0, column=0, sticky="w", padx=8, pady=8)
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(form, textvariable=self.url_var)
        self.url_entry.grid(row=0, column=1, sticky="ew", padx=8, pady=8)
        form.columnconfigure(1, weight=1)

        ttk.Label(form, text="Qualité :").grid(row=1, column=0, sticky="w", padx=8, pady=4)
        self.quality_var = tk.StringVar(value="1080p")
        self.quality_box = ttk.Combobox(
            form, textvariable=self.quality_var, state="readonly",
            values=list(QUALITY_BY_LABEL), width=10,
        )
        self.quality_box.grid(row=1, column=1, sticky="w", padx=8, pady=4)

        ttk.Label(form, text="Dossier :").grid(row=2, column=0, sticky="w", padx=8, pady=8)
        row2 = ttk.Frame(form)
        row2.grid(row=2, column=1, sticky="ew", padx=8, pady=8)
        self.out_var = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Downloads"))
        ttk.Entry(row2, textvariable=self.out_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row2, text="Parcourir…", command=self.pick_folder).pack(side="left", padx=(8, 0))

        buttons = ttk.Frame(main)
        buttons.pack(fill="x", **pad)
        self.go_btn = ttk.Button(buttons, text="⬇ Télécharger", command=self.start)
        self.go_btn.pack(side="left")
        self.cancel_btn = ttk.Button(buttons, text="Annuler", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=8)
        self.open_btn = ttk.Button(buttons, text="Ouvrir le dossier", command=self.open_folder)
        self.open_btn.pack(side="right")

        self.progress = ttk.Progressbar(main, mode="determinate", maximum=100)
        self.progress.pack(fill="x", **pad)

        self.status_var = tk.StringVar(value="Prêt.")
        ttk.Label(main, textvariable=self.status_var, anchor="w").pack(fill="x", padx=10)

        log_frame = ttk.LabelFrame(main, text="Journal")
        log_frame.pack(fill="both", expand=True, **pad)
        self.log = tk.Text(log_frame, height=8, state="disabled", wrap="word")
        self.log.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        scroll = ttk.Scrollbar(log_frame, command=self.log.yview)
        scroll.pack(side="right", fill="y", pady=6, padx=(0, 6))
        self.log.configure(yscrollcommand=scroll.set)

    def log_line(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def pick_folder(self):
        folder = filedialog.askdirectory(initialdir=self.out_var.get() or os.path.expanduser("~"))
        if folder:
            self.out_var.set(folder)

    def open_folder(self):
        folder = self.out_var.get()
        if not os.path.isdir(folder):
            messagebox.showinfo("Dossier", "Le dossier n'existe pas encore.")
            return
        if sys.platform == "win32":
            os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])

    def start(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("URL manquante", "Collez d'abord l'URL de la vidéo.")
            return
        if shutil.which("ffmpeg") is None and _FFMPEG == "ffmpeg":
            self.log_line("⚠ ffmpeg introuvable — pip install -r requirements.txt le fournira.")

        height = QUALITY_BY_LABEL[self.quality_var.get()]
        outdir = self.out_var.get().strip() or "downloads"

        self.state = {"cancel": False}
        self.go_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress.configure(value=0)
        self.status_var.set(f"Téléchargement {height}p en cours…")
        self.log_line(f"▶ {url} — {height}p → {outdir}")

        self.worker = threading.Thread(
            target=self._run, args=(url, height, outdir), daemon=True
        )
        self.worker.start()

    def _run(self, url, height, outdir):
        def cb(pct, msg):
            self.after(0, self._on_progress, pct, msg)

        try:
            download(url, height, outdir, cb=cb, state=self.state)
        except Cancelled:
            self.after(0, self._on_done, "⛔ Annulé.", False)
        except Exception as e:
            self.after(0, self._on_done, f"❌ Erreur : {e}", True)
        else:
            self.after(0, self._on_done, "✅ Téléchargement terminé.", False)

    def _on_progress(self, pct, msg):
        if pct is not None:
            self.progress.configure(value=pct)
            self.status_var.set(f"{pct:.0f} % — {msg}")
        else:
            self.status_var.set(msg)

    def _on_done(self, message, error):
        self.go_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status_var.set(message)
        self.log_line(message)
        if error:
            messagebox.showerror("Erreur", message)

    def cancel(self):
        self.state["cancel"] = True
        self.cancel_btn.configure(state="disabled")
        self.status_var.set("Annulation…")


if __name__ == "__main__":
    App().mainloop()
