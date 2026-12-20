param(
    [string]$Version = '0.1.0',
    [string]$Compiler = ''
)
$ErrorActionPreference = 'Stop'
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw 'Version must be major.minor.patch.' }
$root = Split-Path -Parent $PSScriptRoot
if (!$Compiler) { $Compiler = Join-Path $root '.runtime\build-tools\inno\ISCC.exe' }
if (!(Test-Path -LiteralPath $Compiler)) {
    $found = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($found) { $Compiler = $found.Source } else { throw 'Install Inno Setup 6.7.4 and pass -Compiler with the path to ISCC.exe.' }
}
$csc = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /reference:System.Windows.Forms.dll "/win32icon:$root\assets\dub.ico" "/out:$root\Dub.exe" "$root\tools\DubLauncher.cs"
if ($LASTEXITCODE -ne 0) { throw 'Launcher compilation failed.' }
& $Compiler "/DAppVersion=$Version" (Join-Path $root 'installer\Dub.iss')
if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed.' }
$filename = "Dub-Setup-$Version-windows-x64.exe"
$installer = Join-Path $root "dist\$filename"
$sha = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath (Join-Path $root 'dist\SHA256SUMS.txt') -Value "$sha  $filename" -Encoding ASCII
Write-Host "Ready: $installer"
