param([switch]$NoLaunch)
$ErrorActionPreference = 'Stop'
try {
    Write-Host 'Installing Dub, all four voices, and optional background separation.'
    Write-Host 'The first installation needs internet and several GB of disk space.'
    & (Join-Path $PSScriptRoot 'setup.ps1') -Desktop -Separation -CpuSeparation -Voices @('shoon', 'thazin', 'ko-banyar', 'htet-myat')
    if ($LASTEXITCODE -ne 0) { throw 'Dub setup failed.' }
    Set-Content -LiteralPath (Join-Path $PSScriptRoot '.runtime\install-complete.txt') -Value 'Dub 0.1.0 setup completed.'
    if (!$NoLaunch) {
        Start-Process -FilePath (Join-Path $PSScriptRoot 'Dub.exe') -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
    }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
