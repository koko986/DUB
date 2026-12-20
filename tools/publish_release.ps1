param([string]$Version = '0.1.0', [switch]$Publish)
$ErrorActionPreference = 'Stop'
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw 'Version must be major.minor.patch.' }
$root = Split-Path -Parent $PSScriptRoot
$sha = (& git -C $root rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Cannot determine release commit.' }
$assets = @("Dub-Setup-$Version-windows-x64.exe", 'SHA256SUMS.txt')
foreach ($name in $assets) {
    if (!(Test-Path -LiteralPath (Join-Path $root "dist\$name"))) { throw "Build the installer first: missing $name" }
}
$credentials = @{}
"protocol=https`nhost=github.com`n`n" | git credential fill | ForEach-Object {
    if ($_.Contains('=')) { $pair = $_.Split('=', 2); $credentials[$pair[0]] = $pair[1] }
}
if (!$credentials['password']) { throw 'GitHub authentication is required.' }
# Credentials stay in process memory, never in arguments, files, or logs.
$headers = @{ Authorization = ('Bearer ' + $credentials['password']); Accept = 'application/vnd.github+json'; 'User-Agent' = 'Dub-release-builder' }
$api = 'https://api.github.com/repos/koko986/DUB'
function Request-GitHub {
    param([string]$Uri, [string]$Method = 'GET', [string]$Body = '', [string]$File = '')
    $cache = Join-Path $root '.cache'
    New-Item -ItemType Directory -Force $cache | Out-Null
    $response = Join-Path $cache 'release-response.json'
    $requestBody = Join-Path $cache 'release-request.json'
    $curlArgs = @('--config','-','--ipv4','--http1.1','--silent','--show-error','--fail-with-body',
        '--connect-timeout','25','--max-time','120','--request',$Method,'--output',$response,$Uri)
    if ($Method -eq 'GET') { $curlArgs += @('--retry','2','--retry-delay','2','--retry-all-errors') }
    if ($Body) {
        [IO.File]::WriteAllText($requestBody, $Body, (New-Object Text.UTF8Encoding($false)))
        $curlArgs += @('--header','Content-Type: application/json','--data-binary',"@$requestBody")
    }
    if ($File) { $curlArgs += @('--header','Content-Type: application/octet-stream','--data-binary',"@$File") }
    # Send authentication through stdin, never through a file or process arguments.
    $config = 'header = "Authorization: ' + $headers.Authorization + '"' + "`n" +
        'header = "Accept: application/vnd.github+json"' + "`n" + 'user-agent = "Dub-release-builder"'
    Write-Host "GitHub $Method $Uri"
    $config | & (Join-Path $env:SystemRoot 'System32\curl.exe') @curlArgs
    if ($LASTEXITCODE -ne 0) { throw "GitHub $Method request failed. Retry this command to reconcile the draft." }
    $content = Get-Content -LiteralPath $response -Raw
    if ($content.Trim()) { return ($content | ConvertFrom-Json) }
}
$releases = @(Request-GitHub "$api/releases")
$release = $releases | Where-Object { $_.tag_name -eq "v$Version" } | Select-Object -First 1
if ($release -and !$release.draft) { throw 'This version is already published. Choose a new version.' }
$notes = @"
## Install Dub on Windows

Download **Dub-Setup-$Version-windows-x64.exe**, open it, and click Install. Python, FFmpeg, Node.js, all four Nara voices and CPU background separation are set up automatically. Launch Dub from the desktop or Start menu afterward.

- Windows 10/11 x64; internet required for initial downloads; at least 6 GB free disk space.
- Private, per-user installation. No administrator account or system PATH changes.
- Local Burmese narration, subtitles, full-video caption blur and optional YouTube import.
- Projects and downloaded videos are kept when uninstalling.
- This is an online installer, not an offline bundle. It is unsigned, so Windows may show an unknown-publisher warning.
- SHA256SUMS.txt verifies the downloaded setup EXE.

Validation: installed in an isolated folder with system Python/FFmpeg/Node absent from PATH; all four voices, generated video, subtitles, blur, CPU separation and desktop startup checked. This is not a clean virtual-machine certification.
"@
if (!$release) {
    $release = Request-GitHub "$api/releases" 'POST' (@{tag_name="v$Version"; target_commitish=$sha; name="Dub $Version - Windows installer"; body=$notes; draft=$true; prerelease=$false} | ConvertTo-Json)
} else {
    $release = Request-GitHub "$api/releases/$($release.id)" 'PATCH' (@{target_commitish=$sha; body=$notes} | ConvertTo-Json)
}
foreach ($name in $assets) {
    $existing = @($release.assets | Where-Object { $_.name -eq $name })
    foreach ($asset in $existing) { Request-GitHub "$api/releases/assets/$($asset.id)" 'DELETE' | Out-Null }
    $uri = "https://uploads.github.com/repos/koko986/DUB/releases/$($release.id)/assets?name=$([Uri]::EscapeDataString($name))"
    $asset = Request-GitHub $uri 'POST' '' (Join-Path $root "dist\$name")
    if ($asset.size -ne (Get-Item -LiteralPath (Join-Path $root "dist\$name")).Length) { throw "Upload size mismatch: $name" }
    Write-Host "Uploaded $name ($($asset.size) bytes)"
}
if ($Publish) {
    $release = Request-GitHub "$api/releases/$($release.id)" 'PATCH' (@{draft=$false; make_latest='true'} | ConvertTo-Json)
}
Write-Host $release.html_url
