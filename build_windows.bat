@echo off
REM Builds dist\UnifiedPrinterStudio\UnifiedPrinterStudio.exe  (needs Python 3.10-3.12 from python.org, "Add to PATH" ticked)
setlocal
cd /d "%~dp0"
python -m venv .venv || goto :fail
call .venv\Scripts\activate.bat || goto :fail
python -m pip install --upgrade pip || goto :fail
python -m pip install -r requirements-dev.txt || goto :fail
set PYTHONPATH=src
set QT_QPA_PLATFORM=offscreen
python -m pytest -q || goto :fail
set QT_QPA_PLATFORM=
python -m PyInstaller --noconfirm --clean --windowed --name UnifiedPrinterStudio --paths src --collect-submodules studio packaging\launcher.py || goto :fail
echo.
echo BUILD OK:  dist\UnifiedPrinterStudio\UnifiedPrinterStudio.exe
exit /b 0
:fail
echo.
echo BUILD FAILED - see messages above.
exit /b 1
