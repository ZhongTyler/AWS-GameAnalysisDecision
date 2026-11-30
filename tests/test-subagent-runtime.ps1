[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$candidates = @()
if ($env:GAD_PYTHON) { $candidates += ,@($env:GAD_PYTHON) }
$candidates += ,@('python'); $candidates += ,@('python3'); $candidates += ,@('py', '-3')
foreach ($candidate in $candidates) {
    if (-not (Get-Command $candidate[0] -ErrorAction SilentlyContinue)) { continue }
    $exe = $candidate[0]
    $prefix = @($candidate | Select-Object -Skip 1)
    & $exe @prefix -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' 2>$null
    if ($LASTEXITCODE -ne 0) { continue }
    & $exe @prefix -X utf8 -B (Join-Path $PSScriptRoot 'test-subagent-runtime.py')
    exit $LASTEXITCODE
}
throw 'Python 3.11+ is required for the optional native runtime checks; set process-local GAD_PYTHON to an existing interpreter.'
