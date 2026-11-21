@echo off
cd /d "%~dp0"
echo Instalando/verificando PyInstaller...
python -m pip install --quiet pyinstaller
echo Compilando GPR-Updater.exe...
python -m PyInstaller --noconfirm --onefile --windowed --name "GPR-Updater" gpr_updater.py
echo.
echo Pronto! Executavel gerado em: dist\GPR-Updater.exe
pause
