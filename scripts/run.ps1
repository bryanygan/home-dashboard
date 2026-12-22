# Starts the hub and appends its output to logs\smartpanel.log
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
New-Item -ItemType Directory -Force "$root\logs" | Out-Null
$log = "$root\logs\smartpanel.log"

# Restart here if the hub ever stops: Task Scheduler doesn't reliably do it for a failing script.
while ($true) {
    if ((Test-Path $log) -and (Get-Item $log).Length -gt 5MB) { Move-Item -Force $log "$log.old" }
    # cmd does the redirect: Windows PowerShell would treat each log line on stderr as an error
    cmd /c "`"$root\venv\Scripts\python.exe`" -m uvicorn app.main:app --host 0.0.0.0 --port 8100 --workers 1 --no-access-log >> `"$log`" 2>&1"
    Start-Sleep -Seconds 10
}
