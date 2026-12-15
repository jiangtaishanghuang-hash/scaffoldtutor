param(
    [string]$Root = $PSScriptRoot,
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path -LiteralPath $Root).Path
Set-Location -LiteralPath $Root

if (-not (Test-Path -LiteralPath (Join-Path $Root "requirements-dev.txt"))) {
    throw "requirements-dev.txt not found under $Root"
}

$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "Creating .venv under $Root ..."
    & python -m venv (Join-Path $Root ".venv")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if (-not $SkipInstall) {
    Write-Host "Installing requirements-dev.txt ..."
    & $venvPython -m pip install --disable-pip-version-check -r (Join-Path $Root "requirements-dev.txt")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$base = Join-Path $Root ".pytest-tmp-full-$stamp"
$log = Join-Path $Root "full-test-$stamp.log"

Write-Host "Running full pytest ..."
Write-Host "log=$log"
Write-Host "basetemp=$base"

$oldPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $venvPython -m pytest -q -p no:cacheprovider --basetemp $base 2>&1 | Tee-Object -FilePath $log
$code = $LASTEXITCODE
$ErrorActionPreference = $oldPreference

Write-Host "pytest exit=$code"
exit $code
