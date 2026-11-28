param(
  [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "NingYaoHarness"),
  [string]$Tag = "",
  [switch]$NoShortcut,
  [switch]$SkipSetup
)

# NingYao Harness installer (ASCII only on purpose: PowerShell 5.1 mangles UTF-8 without BOM)
$ErrorActionPreference = "Stop"
$repo = "849276022/deepseek-harness-portable"
$appName = "NingYao Harness"

function Step($m) { Write-Host "  $m" -ForegroundColor Gray }
function Fail($m) { Write-Host ""; Write-Host "  [X] $m" -ForegroundColor Red; Write-Host ""; exit 1 }

Write-Host ""
Write-Host "  $appName - installer" -ForegroundColor Cyan
Write-Host "  ------------------------------------------" -ForegroundColor DarkGray
Write-Host ""

# ---- 1. Python ---------------------------------------------------------------
$py = $null
foreach ($c in @("python", "python3", "py")) {
  $cmd = Get-Command $c -ErrorAction SilentlyContinue
  if ($cmd) { $py = $cmd.Source; break }
}
if (-not $py) { Fail "Python not found. Install Python 3.10+ from https://www.python.org/downloads/ , then re-run this installer." }
$ok = & $py -c "import sys;print('ok' if sys.version_info[:2] >= (3,10) else 'old')"
if ($ok -ne "ok") { Fail "Python 3.10+ is required. Installed: $(& $py --version)" }
Step (& $py --version)

# ---- 2. curl ------------------------------------------------------------------
$curl = "curl.exe"
if (-not (Get-Command $curl -ErrorAction SilentlyContinue)) { Fail "curl.exe not found (Windows 10 1803+ ships it)." }

$tmp = Join-Path $env:TEMP ("nyh-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $tmp -Force | Out-Null

# ---- 3. resolve release -------------------------------------------------------
if ($Tag) {
  $api = "https://api.github.com/repos/$repo/releases/tags/$Tag"
} else {
  $api = "https://api.github.com/repos/$repo/releases/latest"
}
Step "Looking up release: $api"
# curl writes to a file: console output would be decoded with the OEM codepage and mangle UTF-8
$metaPath = Join-Path $tmp "rel.json"
& $curl -sL --noproxy * --ssl-no-revoke -o $metaPath $api
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $metaPath)) { Fail "Cannot reach GitHub. Check your network / proxy and try again." }
$raw = Get-Content -Raw -Encoding UTF8 $metaPath
try { $rel = $raw | ConvertFrom-Json } catch { Fail "Cannot parse release metadata." }
if (-not $rel.tag_name) { Fail "No release found." }
if ($rel.tag_name -notlike "nyh-*") {
  # this repo hosts two lines; pick the newest nyh release
  $listPath = Join-Path $tmp "list.json"
  & $curl -sL --noproxy * --ssl-no-revoke -o $listPath "https://api.github.com/repos/$repo/releases"
  if (Test-Path $listPath) {
    $listRaw = Get-Content -Raw -Encoding UTF8 $listPath
    $rel = ($listRaw | ConvertFrom-Json | Where-Object { $_.tag_name -like "nyh-*" } | Select-Object -First 1)
  }
  if (-not $rel -or $rel.tag_name -notlike "nyh-*") { Fail "No nyh release found in this repository." }
}

$asset = $rel.assets | Where-Object { $_.name -like "*.zip" } | Select-Object -First 1
if (-not $asset) { Fail "Release $($rel.tag_name) has no zip asset." }
$zipUrl = $asset.browser_download_url
Step "Version: $($rel.tag_name)  ($([math]::Round($asset.size/1kb)) KB)"

# ---- 4. download --------------------------------------------------------------
$zipPath = Join-Path $tmp "nyh.zip"
Step "Downloading..."
& $curl -L --noproxy * --ssl-no-revoke --progress-bar -o $zipPath $zipUrl
if ($LASTEXITCODE -ne 0) { Fail "Download failed." }
$size = (Get-Item $zipPath).Length
if ($size -lt 20000) { Fail "Downloaded file looks wrong ($size bytes)." }
Step ("Downloaded " + [math]::Round($size/1kb) + " KB")

# ---- 5. extract ---------------------------------------------------------------
Step "Extracting..."
$ex = Join-Path $tmp "x"
New-Item -ItemType Directory -Path $ex -Force | Out-Null
Expand-Archive -Path $zipPath -DestinationPath $ex -Force
$src = Get-ChildItem $ex -Directory | Where-Object { Test-Path (Join-Path $_.FullName "main.py") } | Select-Object -First 1
if (-not $src) { Fail "Package layout unexpected (main.py not found)." }

# ---- 6. install (keep existing data if upgrading) -----------------------------
$app = Join-Path $InstallDir "app"
$saved = $null
if (Test-Path $app) {
  $dataDir = Join-Path $app "data"
  if (Test-Path $dataDir) {
    $saved = Join-Path $InstallDir "_data_tmp"
    if (Test-Path $saved) { Remove-Item $saved -Recurse -Force }
    Step "Upgrade detected - preserving your data..."
    Move-Item $dataDir $saved -Force
  }
  Step "Removing previous version..."
  Remove-Item $app -Recurse -Force
}
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
Step "Installing to $app"
Copy-Item $src.FullName $app -Recurse -Force
if ($saved) {
  Move-Item $saved (Join-Path $app "data") -Force
  Step "Data restored."
}

# ---- 7. first-run setup -------------------------------------------------------
if (-not $SkipSetup) {
  Step ""
  Write-Host "  First-run setup: choose model channel, optional QQ keys." -ForegroundColor Yellow
  Write-Host ""
  Push-Location $app
  & $py setup.py
  $setupCode = $LASTEXITCODE
  Pop-Location
  if ($setupCode -ne 0) { Fail "Setup did not finish (exit $setupCode)." }
}

# ---- 8. shortcut + uninstaller ------------------------------------------------
if (-not $NoShortcut) {
  try {
    $ws = New-Object -ComObject WScript.Shell
    $desktop = [Environment]::GetFolderPath("Desktop")
    $lnk = $ws.CreateShortcut((Join-Path $desktop "$appName.lnk"))
    $lnk.TargetPath = Join-Path $app "start.bat"
    $lnk.WorkingDirectory = $app
    $lnk.IconLocation = "%SystemRoot%\System32\shell32.dll,21"
    $lnk.Save()
    Step "Desktop shortcut created."
  } catch { Step "Could not create shortcut (skipped)." }
}

$uninstall = @'
param([switch]$KeepData)
$ErrorActionPreference = "SilentlyContinue"
$dir = $PSScriptRoot
$lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "NingYao Harness.lnk"
Remove-Item $lnk -Force
if ($KeepData) { Move-Item (Join-Path $dir "app\data") (Join-Path $env:USERPROFILE "NingYaoHarness-data") -Force }
Remove-Item $dir -Recurse -Force
Write-Host "Uninstalled."
'@
Set-Content -Path (Join-Path $InstallDir "uninstall.ps1") -Value $uninstall -Encoding ASCII
Set-Content -Path (Join-Path $InstallDir "uninstall.cmd") -Value "@echo off`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"%~dp0uninstall.ps1`"`r`npause" -Encoding ASCII

# ---- 9. done ------------------------------------------------------------------
Remove-Item $tmp -Recurse -Force
$info = @{ version = $rel.tag_name; installed = (Get-Date).ToString("s"); path = $InstallDir } | ConvertTo-Json
Set-Content -Path (Join-Path $InstallDir "install.json") -Value $info -Encoding ASCII

Write-Host ""
Write-Host "  Done. $($rel.tag_name) installed at:" -ForegroundColor Green
Write-Host "    $InstallDir"
Write-Host ""
Write-Host "  Start it:  double-click the desktop shortcut, or run:"
Write-Host "    $app\start.bat"
Write-Host ""
Write-Host "  Uninstall: $InstallDir\uninstall.cmd" -ForegroundColor DarkGray
Write-Host ""
