$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$versionCheck = 'import sys; raise SystemExit(sys.version_info < (3, 12))'

function Test-Python([string]$Executable, [string[]]$Flags) {
    # Windows PowerShell treats redirected native stderr as errors. A failed
    # candidate is expected here and must not prevent trying the next one.
    $ErrorActionPreference = 'Continue'
    & $Executable @Flags -c $versionCheck 2>$null
    return $LASTEXITCODE -eq 0
}
if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    $python = Get-Command python.exe -ErrorAction SilentlyContinue
    $source = $null
    $flags = @()
    if ($launcher -and (Test-Python $launcher.Source @('-3.12'))) {
        $source = $launcher.Source
        $flags = @('-3.12')
    } elseif ($python -and (Test-Python $python.Source @())) {
        $source = $python.Source
    }
    if (-not $source) {
        throw 'Install Python 3.12 from https://www.python.org/downloads/ and enable the Python launcher or Add python.exe to PATH.'
    }
    & $source @flags -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv.' }
}

& $venvPython -c $versionCheck
if ($LASTEXITCODE -ne 0) { throw 'The existing .venv is unusable or below Python 3.12. Rename it and run setup again.' }
& $venvPython -m pip install .
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& $venvPython -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw 'Chromium installation failed. Check network access and run setup again.' }
& $venvPython -m self_dl init
if ($LASTEXITCODE -ne 0) { throw 'Could not initialize local settings.' }
