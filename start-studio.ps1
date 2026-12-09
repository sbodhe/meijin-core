# One-click launcher for Meijin Studio on Windows
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

$Url = "http://127.0.0.1:8420"
Write-Host "Starting Meijin Studio at $Url ..."
Start-Process $Url
py -m uv run meijin studio --host 127.0.0.1 --port 8420
