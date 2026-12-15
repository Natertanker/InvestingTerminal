@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Making the Python environment...
  python -m venv .venv || goto fail
)

echo Installing the pinned libraries...
".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip || goto fail
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || goto fail

echo Packing the exe...
".venv\Scripts\pyinstaller.exe" --onefile --windowed --splash splash.png --name InvestingTerminal --noconfirm app.py || goto fail

echo.
echo Built: dist\InvestingTerminal.exe
echo Check: dist\InvestingTerminal.exe --selftest
exit /b 0

:fail
echo.
echo Build failed. Read the message above.
exit /b 1
