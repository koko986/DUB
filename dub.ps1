# Everything is kept inside this workspace. No activation is required.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if ($args.Count -eq 0) {
    Write-Host 'Usage: .\dub.ps1 setup|prepare|preview|render|resume|voices|background|frames|check [options]'
    exit 0
}
if ($args[0] -eq 'setup') {
    $setupOptions = @{}
    for ($i = 1; $i -lt $args.Count; $i++) {
        switch ($args[$i]) {
            '-Separation' { $setupOptions.Separation = $true }
            '-Desktop' { $setupOptions.Desktop = $true }
            '-Voices' {
                $selected = @()
                while (($i + 1) -lt $args.Count -and !([string]$args[$i + 1]).StartsWith('-')) {
                    $i++
                    $selected += @($args[$i]) | ForEach-Object { ([string]$_).Split(',') }
                }
                if ($selected.Count -eq 0) { throw '-Voices needs at least one voice name.' }
                $setupOptions.Voices = $selected
            }
            default { throw "Unknown setup option: $($args[$i])" }
        }
    }
    & (Join-Path $root 'setup.ps1') @setupOptions
    exit $LASTEXITCODE
}
$python = Join-Path $root '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Run .\dub.ps1 setup first.' }
& $python (Join-Path $root 'dub.py') @args
exit $LASTEXITCODE
