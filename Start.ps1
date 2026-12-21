$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot 'runtime\python.exe'
if (Test-Path -LiteralPath $python) {
    & $python -B -m snc_assistant @args
    exit $LASTEXITCODE
}
# Source checkout only. Keep legacy environments and browser data untouched.
$envDir = Join-Path $PSScriptRoot '.local\python-3.15.3'
$python = Join-Path $envDir 'python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
        throw 'Install Python Install Manager from python.org or use the Windows portable release.'
    }
    New-Item -ItemType Directory -Path '.local' -Force | Out-Null
    & py install "--target=$envDir" 3.15.3
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.15.3 setup failed. Use the portable release or update Python Install Manager.' }
}
& $python -I -c "import sys; sys.exit(sys.version_info[:3] != (3,15,3) or sys.version_info.releaselevel != 'final')"
if ($LASTEXITCODE -ne 0) { throw 'Expected CPython 3.15.3 final.' }
$marker = Join-Path $envDir 'installed-requirements.sha256'
$hash = & $python -I -c "import hashlib, pathlib; print(hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest())"
if ($LASTEXITCODE -ne 0) { throw 'Dependency manifest check failed.' }
if (!(Test-Path -LiteralPath $marker) -or (Get-Content -LiteralPath $marker -Raw).Trim() -ne $hash) {
    & $python -I -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    & $python -I -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Dependency verification failed.' }
    Set-Content -LiteralPath $marker -Value $hash -Encoding ascii
}
& $python -E -s -m snc_assistant @args
exit $LASTEXITCODE
