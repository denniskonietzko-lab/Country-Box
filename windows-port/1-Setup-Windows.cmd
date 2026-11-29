@echo off
setlocal
set "CB_SETUP_DIR=%~dp0"
if exist "%CB_SETUP_DIR%toolchain\python\python.exe" (
  echo Setup already completed. Open country-box-launcher.exe.
  pause
  exit /b 0
)
powershell.exe -NoLogo -NoProfile -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $d=Join-Path ([IO.Path]::GetTempPath()) ('country-box-'+[Guid]::NewGuid().ToString('N')); try { New-Item -ItemType Directory -Path $d | Out-Null; $z=Join-Path $d 'python.zip'; Write-Host 'Downloading temporary setup Python from python.org...'; Invoke-WebRequest -UseBasicParsing -TimeoutSec 120 -Uri 'https://www.python.org/ftp/python/3.14.9/python-3.14.9-embed-amd64.zip' -OutFile $z; if ((Get-FileHash -LiteralPath $z -Algorithm SHA256).Hash -ne '3c01d7cfc666f746a6f064f60fb2156ab0ec464d3d738ab796371a46a9bb24a2') { throw 'Python download SHA-256 does not match' }; $p=Join-Path $d 'python'; Expand-Archive -LiteralPath $z -DestinationPath $p; & (Join-Path $p 'python.exe') -I -B (Join-Path $env:CB_SETUP_DIR 'setup-windows.py'); if ($LASTEXITCODE -ne 0) { throw ('Setup exited with code '+$LASTEXITCODE) } } catch { Write-Host $_ -ForegroundColor Red; exit 1 } finally { if (Test-Path -LiteralPath $d) { Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue } }"
set "CB_SETUP_STATUS=%ERRORLEVEL%"
pause
exit /b %CB_SETUP_STATUS%
