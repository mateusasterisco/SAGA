@echo off
setlocal
pushd "%~dp0desktop" || goto pasta
if not exist "escolher_python.py" goto extrair
set "PYTHONUTF8=1"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_ALWAYS_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
if not defined VIRTUAL_ENV if exist "..\.venv\Scripts\python.exe" set "VIRTUAL_ENV=%CD%\..\.venv"
if defined VIRTUAL_ENV if exist "%VIRTUAL_ENV%\Scripts\python.exe" goto local
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" goto p313
for /d %%P in ("%LOCALAPPDATA%\Programs\Python\Python*" "%ProgramFiles%\Python*") do if exist "%%~fP\python.exe" (
  set "saga_boot=%%~fP\python.exe"
  goto detectado
)
where.exe py.exe >nul 2>nul
if not errorlevel 1 goto launcher
where.exe python.exe >nul 2>nul
if errorlevel 1 goto nenhum
python.exe -B "escolher_python.py" diagnostico
goto fim
:launcher
py.exe -B "escolher_python.py" diagnostico
goto fim
:local
"%VIRTUAL_ENV%\Scripts\python.exe" -B "escolher_python.py" diagnostico
goto fim
:detectado
"%saga_boot%" -B "escolher_python.py" diagnostico
goto fim
:p313
"%LocalAppData%\Programs\Python\Python313\python.exe" -B "escolher_python.py" diagnostico
goto fim
:pasta
echo Nao foi possivel abrir a pasta do SAGA. Extraia o ZIP numa pasta local.
pause
exit /b 1
:extrair
echo Extraia todo o ZIP antes de executar este comando.
pause
popd
exit /b 1
:nenhum
echo Python nao localizado. Nenhum software foi instalado.
pause
popd
exit /b 1
:fim
set "resultado=%errorlevel%"
if not "%resultado%"=="0" pause
if "%resultado%"=="0" pause
popd
exit /b %resultado%
