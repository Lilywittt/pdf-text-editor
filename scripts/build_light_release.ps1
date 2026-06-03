$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$DistDir = Join-Path $Root "dist"
$StageDir = Join-Path $DistDir "pdf-text-editor"
$ZipPath = Join-Path $DistDir "pdf-text-editor-light.zip"

function Assert-ChildPath {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Parent
    )

    $fullPath = [System.IO.Path]::GetFullPath($Path)
    $fullParent = [System.IO.Path]::GetFullPath($Parent)
    $parentWithSlash = $fullParent.TrimEnd(
        [System.IO.Path]::DirectorySeparatorChar,
        [System.IO.Path]::AltDirectorySeparatorChar
    ) + [System.IO.Path]::DirectorySeparatorChar

    if ($fullPath -ne $fullParent -and
        -not $fullPath.StartsWith($parentWithSlash, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to operate outside release directory: $fullPath"
    }
}

New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
Assert-ChildPath -Path $StageDir -Parent $DistDir
Assert-ChildPath -Path $ZipPath -Parent $DistDir

if (Test-Path $StageDir) {
    Remove-Item -LiteralPath $StageDir -Recurse -Force
}

if (Test-Path $ZipPath) {
    Remove-Item -LiteralPath $ZipPath -Force
}

New-Item -ItemType Directory -Force -Path $StageDir | Out-Null

$files = @(
    "pyproject.toml",
    "requirements-runtime.txt",
    "README.md",
    ".env.example"
)

foreach ($file in $files) {
    Copy-Item -LiteralPath (Join-Path $Root $file) -Destination (Join-Path $StageDir $file)
}

$launcher = Join-Path $Root "Start PDF Editor.cmd"
if (-not (Test-Path $launcher)) {
    throw "Launcher not found: $launcher"
}

Copy-Item -LiteralPath $launcher -Destination (Join-Path $StageDir "Start PDF Editor.cmd")

New-Item -ItemType Directory -Force -Path (Join-Path $StageDir "scripts") | Out-Null
Copy-Item -LiteralPath (Join-Path $Root "scripts\bootstrap.ps1") -Destination (Join-Path $StageDir "scripts\bootstrap.ps1")
Copy-Item -LiteralPath (Join-Path $Root "scripts\start_pdf_editor.ps1") -Destination (Join-Path $StageDir "scripts\start_pdf_editor.ps1")

New-Item -ItemType Directory -Force -Path (Join-Path $StageDir "src") | Out-Null
Copy-Item `
    -LiteralPath (Join-Path $Root "src\pdf_text_editor") `
    -Destination (Join-Path $StageDir "src\pdf_text_editor") `
    -Recurse

Get-ChildItem -LiteralPath $StageDir -Recurse -Force -Directory |
    Where-Object { $_.Name -in @("__pycache__", ".pytest_cache", ".ruff_cache") } |
    Remove-Item -Recurse -Force

Get-ChildItem -LiteralPath $StageDir -Recurse -Force -File |
    Where-Object { $_.Extension -in @(".pyc", ".pyo") } |
    Remove-Item -Force

$releaseDirs = @(
    "documents\original",
    "outputs\working",
    "outputs\final",
    "tmp"
)

foreach ($dir in $releaseDirs) {
    $target = Join-Path $StageDir $dir
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    New-Item -ItemType File -Force -Path (Join-Path $target ".gitkeep") | Out-Null
}

Compress-Archive -Path $StageDir -DestinationPath $ZipPath -CompressionLevel Optimal

$zipInfo = Get-Item -LiteralPath $ZipPath
$stageBytes = (
    Get-ChildItem -LiteralPath $StageDir -Recurse -File |
    Measure-Object -Property Length -Sum
).Sum

Write-Host ("Release directory: {0}" -f $StageDir)
Write-Host ("Release zip: {0}" -f $ZipPath)
Write-Host ("Zip size: {0:N2} MB" -f ($zipInfo.Length / 1MB))
Write-Host ("Unpacked size without runtime: {0:N2} MB" -f ($stageBytes / 1MB))
