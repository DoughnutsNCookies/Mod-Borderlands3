@echo off
rem Opens the save picker. Quit Borderlands 3 first.
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0Restore-BL3Save.ps1"
