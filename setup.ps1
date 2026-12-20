param(
    [ValidateSet('shoon','thazin','ko-banyar','htet-myat')][string[]]$Voices = @('shoon'),
    [switch]$Separation,
    [switch]$Desktop,
    [switch]$CpuSeparation
)
$ErrorActionPreference = 'Stop'
# A launch from PowerShell 7 can inherit its module path into Windows PowerShell.
if ($PSVersionTable.PSEdition -eq 'Desktop') {
    $env:PSModulePath = "$PSHOME\Modules;$env:ProgramFiles\WindowsPowerShell\Modules"
}
$root = $PSScriptRoot
if ($Desktop) {
    & (Join-Path $root 'installer\windows-deps.ps1')
    if (!$?) { throw 'Private video tool installation failed.' }
}
$env:UV_PYTHON_INSTALL_DIR = Join-Path $root '.runtime\python'
$env:UV_PYTHON_BIN_DIR = Join-Path $root '.runtime\bin'
$env:UV_NATIVE_TLS = 'true'
$env:UV_CACHE_DIR = Join-Path $root '.cache\uv'
$env:HF_HOME = Join-Path $root '.cache\huggingface'
$env:TORCH_HOME = Join-Path $root 'models\torch'
New-Item -ItemType Directory -Force -Path (Join-Path $root '.runtime') | Out-Null
$uv = Join-Path $root '.runtime\uv.exe'
if (!(Test-Path -LiteralPath $uv)) {
    $zip = Join-Path $root '.runtime\uv.zip'
    Invoke-WebRequest 'https://github.com/astral-sh/uv/releases/download/0.9.18/uv-x86_64-pc-windows-msvc.zip' -OutFile $zip
    Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $root '.runtime') -Force
}
$runtime = Join-Path $root '.runtime\python\python.exe'
if (!(Test-Path -LiteralPath $runtime)) {
    & $uv python install 3.11
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Retrying the Python download through the Windows downloader.'
        $archive = Join-Path $root '.runtime\python311.tar.gz'
        Invoke-WebRequest 'https://github.com/astral-sh/python-build-standalone/releases/download/20251209/cpython-3.11.14%2B20251209-x86_64-pc-windows-msvc-install_only_stripped.tar.gz' -OutFile $archive -TimeoutSec 300
        & tar -xzf $archive -C (Join-Path $root '.runtime')
        if ($LASTEXITCODE -ne 0) { throw 'Python runtime extraction failed.' }
    }
}
$python = Join-Path $root '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) {
    $interpreter = if (Test-Path -LiteralPath $runtime) { $runtime } else { '3.11' }
    & $uv venv --python $interpreter (Join-Path $root '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Environment creation failed.' }
}
& $uv pip install --python $python -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'TTS dependency installation failed.' }
if ($Separation) {
    $torchIndex = if ($CpuSeparation) { 'https://download.pytorch.org/whl/cpu' } else { 'https://download.pytorch.org/whl/cu121' }
    & $uv pip install --python $python 'torch==2.5.1' 'torchaudio==2.5.1' --index-url $torchIndex
    if ($LASTEXITCODE -ne 0) { throw 'PyTorch installation failed.' }
    & $uv pip install --python $python 'demucs==4.0.1' 'soundfile==0.13.1'
    if ($LASTEXITCODE -ne 0) { throw 'Demucs installation failed.' }
}
& $python (Join-Path $root 'dub.py') download --voices @Voices
if ($LASTEXITCODE -ne 0) { throw 'Model download failed.' }
if ($Separation) {
    & $python (Join-Path $root 'dub.py') download --separation
    if ($LASTEXITCODE -ne 0) { throw 'Separation model download failed.' }
}
& $python (Join-Path $root 'dub.py') doctor
if ($LASTEXITCODE -ne 0) { throw 'Dependency checks failed.' }
if ($Desktop) {
    & $uv pip install --python $python -r (Join-Path $root 'requirements-desktop.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Desktop dependency installation failed.' }
    if (!(Test-Path -LiteralPath (Join-Path $root 'Dub.exe'))) {
        & $python (Join-Path $root 'tools\build_desktop.py')
        if ($LASTEXITCODE -ne 0) { throw 'Desktop launcher build failed.' }
    }
}
exit $LASTEXITCODE
