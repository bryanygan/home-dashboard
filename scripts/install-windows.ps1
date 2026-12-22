# Run once from an administrator PowerShell. Safe to run again.
#Requires -RunAsAdministrator
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

if (-not (Test-Path "$root\venv\Scripts\python.exe")) { throw "Create the venv first (see README)." }
if (-not (Test-Path "$root\.env")) { throw "Copy .env.example to .env and fill it in first." }

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$root\scripts\run.ps1`"" `
    -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtStartup
# Runs as you, whether or not you are signed in, without storing your password
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName "SmartPanel" -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null

Remove-NetFirewallRule -DisplayName "SmartPanel" -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName "SmartPanel" -Direction Inbound -Protocol TCP -LocalPort 8100 `
    -Action Allow -Profile Private -RemoteAddress LocalSubnet | Out-Null

Start-ScheduledTask -TaskName "SmartPanel"
Write-Host "SmartPanel installed. Open http://<this PC's IP>:8100 on the iPad."
Write-Host "Your network must be set to 'Private' in Windows for the iPad to reach it."
