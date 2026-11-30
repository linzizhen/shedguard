@echo off
rem 演示启动入口：绕过 PowerShell 执行策略，直接调用同目录的 ps1。
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0serve-demo.ps1" %*
