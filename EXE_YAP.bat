@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Klasor Listeleyici v3.0 - EXE hazirlaniyor...
where python >nul 2>nul || (echo. & echo Bu bilgisayarda Python yok. Claude ile konusun. & pause & exit /b 1)
python -m pip install --upgrade -r gereksinimler.txt
python -m PyInstaller --noconfirm --onefile --windowed --name KlasorListeleyici_v3.0 --paths src src\arayuz.py
if exist dist\KlasorListeleyici_v3.0.exe (copy /y dist\KlasorListeleyici_v3.0.exe . >nul & echo. & echo TAMAM: KlasorListeleyici_v3.0.exe bu klasorde hazir.) else (echo HATA: EXE olusmadi, ekrandaki yaziyi Claudea gonderin.)
pause
