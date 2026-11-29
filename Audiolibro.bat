@echo off
rem Abre la app Audiolibro. Requiere haber ejecutado la instalacion (ver README.md).
cd /d "%~dp0"
where uv >nul 2>nul && (uv run audiolibro %*) || (python -m uv run audiolibro %*)
