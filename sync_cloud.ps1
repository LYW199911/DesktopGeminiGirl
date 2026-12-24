param(
    [switch]$Push,
    [switch]$Run,
    [string]$Message = "chore: sync local test changes"
)

$ErrorActionPreference = "Stop"
$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoDir

$gitCmd = Get-Command git -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1
if (-not $gitCmd) {
    foreach ($candidate in @(
        "C:\Program Files\Git\cmd\git.exe",
        "C:\Program Files\Git\bin\git.exe",
        "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe"
    )) {
        if (Test-Path $candidate) { $gitCmd = $candidate; break }
    }
}
if (-not $gitCmd) {
    throw "Git executable not found."
}

$pyCmd = if (Test-Path "C:\Python314\python.exe") {
    "C:\Python314\python.exe"
} else {
    Get-Command python -ErrorAction Stop | Select-Object -ExpandProperty Source -First 1
}

if ($Push) {
    Write-Host "[sync] Staging tracked changes..."
    & $gitCmd add -u
    & $gitCmd diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        & $gitCmd commit -m $Message
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } else {
        Write-Host "[sync] No tracked changes to commit."
    }
    Write-Host "[sync] Pulling latest origin/cloud-dev..."
    & $gitCmd pull --rebase origin cloud-dev
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "[sync] Pushing to origin/cloud-dev..."
    & $gitCmd push origin cloud-dev
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Host "[sync] Fetching and rebasing from origin/cloud-dev..."
    & $gitCmd fetch origin
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $gitCmd pull --rebase origin cloud-dev
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "[sync] Running headless cloud unit tests..."
    & $pyCmd -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if ($Run) {
    $pyw = Join-Path (Split-Path -Parent $pyCmd) "pythonw.exe"
    $launchExe = if (Test-Path $pyw) { $pyw } else { $pyCmd }
    Write-Host "[sync] Launching Ha-Gemi in $RepoDir..."
    Start-Process -FilePath $launchExe -ArgumentList "main.py" -WorkingDirectory $RepoDir -WindowStyle Hidden
}
