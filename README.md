# 📥 Téléchargeur YouTube (240p → 2160p, 60 fps)

Logiciel de bureau avec interface graphique + ligne de commande. Télécharge une vidéo YouTube à la qualité de votre choix : **240p, 360p, 480p, 720p, 1080p, 1440p ou 2160p**, en privilégiant le **60 fps**. La vidéo et l'audio sont téléchargés séparément puis fusionnés en **MP4** avec ffmpeg.

## Installation

```bash
pip install -r requirements.txt
```

> ffmpeg est fourni automatiquement via `imageio-ffmpeg` ; s'il est déjà installé sur le système, il est utilisé en priorité. L'interface graphique utilise tkinter, inclus avec Python (sur Linux : `sudo apt install python3-tk` si absent).

## 🌐 Interface web

```bash
python3 webapp.py
```
Puis ouvrez **http://127.0.0.1:8765** dans votre navigateur (Windows : double-clic sur `start_web_windows.bat`).

- Aucune dépendance supplémentaire : serveur 100 % bibliothèque standard Python
- URL, menu de qualité, barre de progression en direct, journal, bouton Annuler
- Liste des fichiers téléchargés avec liens de récupération
- **Sécurité** : le serveur n'écoute que sur `127.0.0.1` (blocage des accès depuis d'autres machines), aucune traversal de dossier possible, aucune donnée collectée

## 🖥️ Interface graphique (bureau)

Lancez le logiciel selon votre système :

- **Windows** : double-cliquez sur `start_windows.bat`
- **macOS / Linux** : `sh start_mac_linux.sh` ou `python3 gui.py`

Puis dans la fenêtre :
1. Collez l'URL de la vidéo
2. Choisissez la qualité (240p → 2160p)
3. Vérifiez le dossier de destination (« Parcourir… »)
4. Cliquez sur **⬇ Télécharger** — barre de progression en direct, journal détaillé, bouton **Annuler** et « Ouvrir le dossier » à la fin

## ⌨️ Ligne de commande

### Menu interactif
```bash
python3 downloader.py
```
1. Collez l'URL de la vidéo
2. Choisissez la qualité (1 à 7)
3. Le fichier est enregistré dans `downloads/`

### Ligne de commande
```bash
python3 downloader.py "https://www.youtube.com/watch?v=XXXX" -q 1080p
python3 downloader.py "URL" -q 2160p -o mes_videos
```

| Qualité | Option |
|---------|--------|
| 240p    | `-q 240p`  |
| 360p    | `-q 360p`  |
| 480p    | `-q 480p`  |
| 720p    | `-q 720p`  |
| 1080p   | `-q 1080p` |
| 1440p   | `-q 1440p` |
| 2160p (4K) | `-q 2160p` |

## Fonctionnement

- Sélecteur de flux : `bestvideo[height<=H][fps<=60]+bestaudio` → retombe automatiquement sur la meilleure variante disponible si le 60 fps ou la hauteur exacte n'existe pas.
- Fusion vidéo + audio en conteneur MP4 via ffmpeg.
- Nom du fichier : `Titre [720p60fps].mp4`.

## Remarques

- Au-delà de 720p, YouTube ne fournit pas de flux vidéo+audio unique : la fusion avec ffmpeg est indispensable (gérée automatiquement).
- La qualité réelle dépend de ce que la vidéo propose (une vidéo filmée en 30 fps restera en 30 fps).
- À utiliser uniquement pour du contenu dont vous détenez les droits ou autorisé par YouTube (usage personnel).
