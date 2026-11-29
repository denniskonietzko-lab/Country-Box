@echo off
"%~dp0toolchain\python\python.exe" -I "%~dp0Codec-von-Cisco.py"
if errorlevel 1 echo Der Codec wurde nicht installiert. Bitte die Meldung oben lesen.
pause
