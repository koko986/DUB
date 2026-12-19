$ErrorActionPreference = 'Stop'
try {
    foreach ($program in @('ffmpeg', 'ffprobe', 'node')) {
        if (!(Get-Command $program -ErrorAction SilentlyContinue)) {
            throw "Missing $program. Install FFmpeg and Node.js LTS, reopen this installer, and retry. See README.md for links."
        }
    }
    Write-Host 'Installing Dub, all four voices, and optional background separation.'
    Write-Host 'The first installation needs internet and several GB of disk space.'
    & (Join-Path $PSScriptRoot 'setup.ps1') -Desktop -Separation -Voices @('shoon', 'thazin', 'ko-banyar', 'htet-myat')
    if ($LASTEXITCODE -ne 0) { throw 'Dub setup failed.' }
    Start-Process -FilePath (Join-Path $PSScriptRoot 'Dub.exe') -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
