@echo off
rem Lance l'interface web du téléchargeur YouTube
cd /d "%~dp0"
py webapp.py 2>nul || python webapp.py
pause
