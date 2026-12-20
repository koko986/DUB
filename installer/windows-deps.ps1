$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$appRoot = Split-Path -Parent $PSScriptRoot
$toolsRoot = Join-Path $appRoot '.runtime\tools'
$downloadsRoot = Join-Path $appRoot '.runtime\downloads'
New-Item -ItemType Directory -Force $toolsRoot, $downloadsRoot | Out-Null
$packages = @(
    @{
        Name = 'FFmpeg 9.0.2'
        Url = 'https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.0.2-essentials_build.zip'
        File = 'ffmpeg-9.0.2-essentials_build.zip'
        Sha256 = '60f467265b1e312373dbcd92200c2618a74850f98d3d078e94296bb3fa2047ba'
        Bin = 'ffmpeg-9.0.2-essentials_build\bin'
        Executables = @('ffmpeg.exe', 'ffprobe.exe')
    },
    @{
        Name = 'Node.js 24.18.0'
        Url = 'https://nodejs.org/dist/v24.18.0/node-v24.18.0-win-x64.zip'
        File = 'node-v24.18.0-win-x64.zip'
        Sha256 = '0ae68406b42d7725661da979b1403ec9926da205c6770827f33aac9d8f26e821'
        Bin = 'node-v24.18.0-win-x64'
        Executables = @('node.exe')
    }
)
foreach ($package in $packages) {
    $bin = Join-Path $toolsRoot $package.Bin
    $missing = @($package.Executables | Where-Object { !(Test-Path -LiteralPath (Join-Path $bin $_)) })
    if ($missing.Count) {
        $archive = Join-Path $downloadsRoot $package.File
        if (!(Test-Path -LiteralPath $archive) -or (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $package.Sha256) {
            Write-Host "Downloading $($package.Name)..."
            Invoke-WebRequest -UseBasicParsing $package.Url -OutFile "$archive.part" -TimeoutSec 900
            if ((Get-FileHash -LiteralPath "$archive.part" -Algorithm SHA256).Hash -ne $package.Sha256) {
                throw "Download verification failed for $($package.Name). Retry setup."
            }
            Move-Item -LiteralPath "$archive.part" -Destination $archive -Force
        }
        Write-Host "Installing private $($package.Name)..."
        Expand-Archive -LiteralPath $archive -DestinationPath $toolsRoot -Force
    }
    foreach ($exe in $package.Executables) {
        if (!(Test-Path -LiteralPath (Join-Path $bin $exe))) { throw "Missing $exe after extraction." }
    }
    $env:PATH = "$bin;$env:PATH"
}
