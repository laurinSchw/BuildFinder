@echo off
title Build finder
cd /d "%~dp0"
py -3 -m buildfinder serve
if errorlevel 1 pause
