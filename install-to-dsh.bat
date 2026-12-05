@echo off
chcp 65001 >nul
echo ============================================================
echo   DSH Auto-Trade Pro - Plug-and-Play Installer & Update Guard
echo ============================================================
echo.
node "%~dp0bin\install-to-dsh.mjs" --mode link %*
echo.
echo Done! User data is safely isolated in %%USERPROFILE%%\.dsh\auto-trade-data
pause
