param([switch]$Docker, [switch]$NoBrowser)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
foreach ($folder in @("data", "logs", "adapters/generated")) {
    New-Item -Path $folder -ItemType Directory -Force | Out-Null
}
if (-not (Test-Path -LiteralPath ".env")) {
    Copy-Item -LiteralPath ".env.example" -Destination ".env"
}
if ($Docker) {
    docker compose up -d --build
    exit $LASTEXITCODE
}
$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        py -3.12 -m venv .venv
    }
    if (-not (Test-Path -LiteralPath $python)) {
        python -m venv .venv
    }
}
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE) {exit $LASTEXITCODE}
if (-not (Test-Path -LiteralPath "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe")) {
    & $python -m playwright install chromium --only-shell
    if ($LASTEXITCODE) {exit $LASTEXITCODE}
}
if ($NoBrowser) {& $python main.py --no-browser} else {& $python main.py}
exit $LASTEXITCODE
