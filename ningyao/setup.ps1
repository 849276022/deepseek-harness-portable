# NingYao Harness - Windows setup

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Find-Python {
    $candidates = @(
        (Join-Path $PSScriptRoot "runtime\python\python.exe"),
        (Join-Path $PSScriptRoot "python.exe")
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) { return $py.Source + " -3" }
    return $null
}

Write-Host ""
Write-Host "  NingYao Harness setup"
Write-Host "  ---------------------"
Write-Host ""

$py = Find-Python
if (-not $py) {
    Write-Host "  [X] Python not found."
    Write-Host "      Install Python 3.10+ from https://www.python.org/downloads/"
    Write-Host "      or place a portable runtime at: runtime\python\python.exe"
    Write-Host ""
    Read-Host "Press Enter to exit"
    exit 1
}

Write-Host "  Using: $py"
Write-Host ""

$pyArgs = @("setup.py")
if ($args.Count -gt 0) { $pyArgs += $args }

if ($py -like "* -3") {
    & py -3 $pyArgs
} else {
    & $py $pyArgs
}

Write-Host ""
Read-Host "Press Enter to exit"
