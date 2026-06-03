param(
    [switch]$Dev
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$RuntimeRequirements = Join-Path $Root "requirements-runtime.txt"
$SourceDir = Join-Path $Root "src"
Set-Location $Root

function Resolve-PythonCommand {
    $candidates = @(
        [pscustomobject]@{ File = "python"; Args = @() },
        [pscustomobject]@{ File = "py"; Args = @("-3.12") },
        [pscustomobject]@{ File = "py"; Args = @("-3.11") },
        [pscustomobject]@{ File = "py"; Args = @("-3") }
    )

    foreach ($candidate in $candidates) {
        $probeArgs = @($candidate.Args) + @(
            "-c",
            "import sys; raise SystemExit(0 if (sys.version_info >= (3, 11) and sys.version_info < (3, 13)) else 1)"
        )

        try {
            & $candidate.File @probeArgs *> $null
            if ($LASTEXITCODE -eq 0) {
                return $candidate
            }
        }
        catch {
        }
    }

    throw "Python 3.11 or 3.12 is required. Install Python and enable Add python.exe to PATH."
}

function Get-VenvSitePackages {
    $sitePackages = & $VenvPython -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"
    if ($LASTEXITCODE -ne 0 -or -not $sitePackages) {
        throw "Unable to resolve venv site-packages path."
    }

    return $sitePackages.Trim()
}

function Install-RuntimeImportPath {
    $sitePackages = Get-VenvSitePackages
    New-Item -ItemType Directory -Force -Path $sitePackages | Out-Null

    Set-Content `
        -LiteralPath (Join-Path $sitePackages "pdf_text_editor_src.pth") `
        -Value $SourceDir `
        -Encoding UTF8

    $siteCustomize = @'
from pathlib import Path
import sys

_SITE_PACKAGES = Path(__file__).resolve().parent
_ROOT = _SITE_PACKAGES.parent.parent.parent
_SRC = _ROOT / "src"

for _path in (str(_SITE_PACKAGES), str(_SRC)):
    if _path in sys.path:
        sys.path.remove(_path)
    sys.path.insert(0, _path)
'@

    Set-Content `
        -LiteralPath (Join-Path $sitePackages "sitecustomize.py") `
        -Value $siteCustomize `
        -Encoding UTF8
}

$env:PYTHONUTF8 = "1"
$env:PYTHONNOUSERSITE = "1"
Remove-Item Env:\PYTHONPATH -ErrorAction SilentlyContinue

if (-not (Test-Path $VenvPython)) {
    $pythonCommand = Resolve-PythonCommand
    $venvArgs = @($pythonCommand.Args) + @("-m", "venv", ".venv")
    & $pythonCommand.File @venvArgs
}

if (-not (Test-Path $VenvPython)) {
    throw "Python venv was not created: $VenvPython"
}

& $VenvPython -m pip --version *> $null
if ($LASTEXITCODE -ne 0) {
    & $VenvPython -m ensurepip --upgrade
}

if ($Dev) {
    & $VenvPython -m pip install --disable-pip-version-check --ignore-installed -e ".[dev]"
    Install-RuntimeImportPath
}
elseif (Test-Path $RuntimeRequirements) {
    & $VenvPython -m pip install --disable-pip-version-check --ignore-installed --requirement $RuntimeRequirements
    Install-RuntimeImportPath
}
else {
    & $VenvPython -m pip install --disable-pip-version-check --ignore-installed -e "."
    Install-RuntimeImportPath
}

Write-Host "Bootstrap complete."
