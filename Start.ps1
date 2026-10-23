$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$runtimeDir = Join-Path $PSScriptRoot '.local'
$tempDir = Join-Path $runtimeDir 'tmp'
New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
$env:TEMP = $tempDir
$env:TMP = $tempDir
$pythonExe = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) {
    $basePython = $null
    $uvPythons = Join-Path $env:APPDATA 'uv\python'
    if (Test-Path -LiteralPath $uvPythons) {
        $basePython = Get-ChildItem -LiteralPath $uvPythons -Directory |
            Where-Object { $_.Name -like 'cpython-3.12*' } |
            ForEach-Object { Join-Path $_.FullName 'python.exe' } |
            Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    }
    if ($basePython) {
        & $basePython -m venv .venv
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -m venv .venv
    } else {
        throw 'Please install Python 3.12, then run Start.cmd again.'
    }
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment.' }
}
& $pythonExe -c "import openpyxl, playwright"
if ($LASTEXITCODE -ne 0) {
    & $pythonExe -m ensurepip --upgrade
    if ($LASTEXITCODE -ne 0) { throw 'Could not initialize pip.' }
    & $pythonExe -m pip install --disable-pip-version-check --cache-dir (Join-Path $runtimeDir 'pip-cache') -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check your internet connection.' }
}
& $pythonExe -m snc_assistant
if ($LASTEXITCODE -ne 0) { throw 'SNC Assistant stopped with an error.' }
