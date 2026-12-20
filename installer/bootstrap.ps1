$ErrorActionPreference = 'Stop'
$appRoot = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $appRoot '.cache'
New-Item -ItemType Directory -Force $logDir | Out-Null
try {
    Start-Transcript -Path (Join-Path $logDir 'install.log') -Append | Out-Null
    & (Join-Path $appRoot 'install-desktop.ps1') -NoLaunch
    $result = $LASTEXITCODE
    Stop-Transcript | Out-Null
    if ($result -ne 0) { exit $result }
    exit 0
} catch {
    Write-Host $_.Exception.Message
    try { Stop-Transcript | Out-Null } catch {}
    exit 1
}
