@echo off
rem Lance l'interface graphique du téléchargeur YouTube
cd /d "%~dp0"
py gui.py 2>nul || python gui.py
pause
