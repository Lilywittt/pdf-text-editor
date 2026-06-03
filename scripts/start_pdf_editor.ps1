$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Port = 8768
$Url = "http://127.0.0.1:$Port/pdf-editor"
$HealthUrl = "http://127.0.0.1:$Port/health"
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$TmpDir = Join-Path $Root "tmp"
$StdoutLog = Join-Path $TmpDir "pdf_editor_server.out.log"
$StderrLog = Join-Path $TmpDir "pdf_editor_server.err.log"

$env:PYTHONUTF8 = "1"
$env:PYTHONNOUSERSITE = "1"
Remove-Item Env:\PYTHONPATH -ErrorAction SilentlyContinue

function Test-AgentHealth {
    try {
        $response = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 2
        return $response.status -eq "ok"
    }
    catch {
        return $false
    }
}

function Test-EditorRuntime {
    if (-not (Test-Path $Python)) {
        return $false
    }

    & $Python -c "import fastapi, fitz, pdf_text_editor" *> $null
    return $LASTEXITCODE -eq 0
}

Set-Location $Root
New-Item -ItemType Directory -Force -Path $TmpDir | Out-Null

if (-not (Test-EditorRuntime)) {
    Write-Host "Preparing Python environment..."
    & (Join-Path $PSScriptRoot "bootstrap.ps1")
}

if (-not (Test-EditorRuntime)) {
    Write-Host "Python environment is not ready: $Python"
    exit 1
}

if (Test-AgentHealth) {
    Start-Process $Url
    exit 0
}

$listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1

if ($listener) {
    Write-Host "Port $Port is already in use by process $($listener.OwningProcess)."
    Write-Host "Close that process or change the port in scripts\start_pdf_editor.ps1."
    exit 1
}

$env:WORKSPACE_DIR = $Root
$env:PDF_ORIGINAL_DIR = Join-Path $Root "documents\original"
$env:PDF_WORKING_DIR = Join-Path $Root "outputs\working"
$env:PDF_FINAL_DIR = Join-Path $Root "outputs\final"
$env:TMP_DIR = $TmpDir

$process = Start-Process `
    -FilePath $Python `
    -ArgumentList @("-m", "uvicorn", "pdf_text_editor.api:app", "--host", "127.0.0.1", "--port", "$Port") `
    -WorkingDirectory $Root `
    -WindowStyle Hidden `
    -RedirectStandardOutput $StdoutLog `
    -RedirectStandardError $StderrLog `
    -PassThru

$ready = $false
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    if (Test-AgentHealth) {
        $ready = $true
        break
    }

    if ($process.HasExited) {
        break
    }

    Start-Sleep -Milliseconds 500
}

if (-not $ready) {
    Write-Host "PDF editor failed to start."
    Write-Host "stdout: $StdoutLog"
    Write-Host "stderr: $StderrLog"
    exit 1
}

Start-Process $Url
