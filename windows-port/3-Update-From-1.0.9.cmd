@echo off
setlocal
set "CB_UPGRADE_SOURCE=%~dp0"
if not exist "%CB_UPGRADE_SOURCE%toolchain\python\python.exe" (
  echo First run 1-Setup-Windows.cmd in this new folder, then open this updater again.
  pause
  exit /b 1
)
powershell.exe -NoLogo -NoProfile -Sta -Command "$ErrorActionPreference='Stop'; try { Add-Type -AssemblyName System.Windows.Forms; $d=New-Object Windows.Forms.FolderBrowserDialog; $d.Description='Select the OLD Country-Box 1.0.9 folder containing country-box-launcher.exe'; $d.ShowNewFolderButton=$false; try { if ($d.ShowDialog() -ne 'OK') { Write-Host 'Cancelled. Nothing was changed.'; exit 0 }; $old=$d.SelectedPath } finally { $d.Dispose() }; $msg='Update this program folder and its sibling Country-Box-data to 1.0.10? Your old folders will be kept as a backup. Close all Country-Box games and launchers first.' + [Environment]::NewLine + [Environment]::NewLine + $old; if ([Windows.Forms.MessageBox]::Show($msg,'Country-Box 1.0.10 Update','YesNo','Question','Button2') -ne 'Yes') { Write-Host 'Cancelled. Nothing was changed.'; exit 0 }; & (Join-Path $env:CB_UPGRADE_SOURCE 'toolchain\python\python.exe') -I -B (Join-Path $env:CB_UPGRADE_SOURCE 'upgrade-windows.py') $old; exit $LASTEXITCODE } catch { Write-Host $_ -ForegroundColor Red; exit 1 }"
set "CB_UPGRADE_STATUS=%ERRORLEVEL%"
pause
exit /b %CB_UPGRADE_STATUS%
