$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

. ".venv/Scripts/Activate.ps1"
$env:PYTHONUTF8 = "1"
python -m pip install -U pip
python -m pip install -e ".[dev]"

Write-Host "Bootstrap complete."
