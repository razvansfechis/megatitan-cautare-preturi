@echo off
rem Pornește aplicația. Prima dată instalează tot ce trebuie (durează un minut).
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
  echo Prima pornire: instalez programul, dureaza un minut...
  python -m venv .venv || goto :eroare
)

rem Instalează pachetele doar dacă lista lor s-a schimbat de la ultima pornire.
fc /b requirements.txt .venv\instalat.txt >nul 2>&1
if errorlevel 1 (
  .venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt || goto :eroare
  copy /y requirements.txt .venv\instalat.txt >nul
)

.venv\Scripts\python -m streamlit run app.py
goto :eof

:eroare
echo.
echo Instalarea nu a reusit. Verifica daca Python este instalat (python.org, bifat "Add Python to PATH").
pause
