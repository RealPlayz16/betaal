# Builds dist\Betaal and, with -Installer, dist\BetaalSetup.exe. Run in jarvis/. Installs and uploads nothing.
#   -Part voice | app : build only that program (the two can run side by side)
#   -AssembleOnly     : only put the finished parts together
param([ValidateSet('all', 'voice', 'app')][string]$Part = 'all', [switch]$AssembleOnly, [switch]$Installer)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!$AssembleOnly -and $Part -ne 'app') {
    & .venv\voice\Scripts\python.exe -m PyInstaller --noconfirm --onedir --paths jarvis --name VoiceWorker --specpath build --distpath dist --workpath build --collect-data pocket_tts --copy-metadata pocket-tts --exclude-module onnxruntime --exclude-module tkinter --exclude-module uvicorn --exclude-module starlette jarvis\voice_worker.py
    if ($LASTEXITCODE) { throw 'Worker build failed' }
}
if (!$AssembleOnly -and $Part -ne 'voice') {
    & .venv\Scripts\python.exe -m PyInstaller --noconfirm Betaal.spec
    if ($LASTEXITCODE) { throw 'App build failed' }
}
if ($Part -ne 'all') { return }

$app = 'dist\Betaal'
if (!(Test-Path "$app\Betaal.exe")) { throw 'Missing desktop executable' }
if (!(Test-Path dist\VoiceWorker\VoiceWorker.exe)) { throw 'Missing worker executable' }
Copy-Item dist\VoiceWorker $app -Recurse -Force
New-Item -ItemType Directory -Force "$app\models", "$app\ollama\lib\ollama", "$app\licenses" | Out-Null
foreach ($file in 'pocket', 'vosk-model-small-en-us-0.15') { Copy-Item "models\$file" "$app\models" -Recurse -Force }
Copy-Item assets\betaal.ico, THIRD-PARTY.md, LICENSE.txt $app -Force; Copy-Item licenses\*.txt "$app\licenses" -Force

# Licence texts of the bundled packages, one file per package.
foreach ($site in '.venv\Lib\site-packages', '.venv\voice\Lib\site-packages') {
    Get-ChildItem $site -Directory -Filter '*.dist-info' | Where-Object Name -notmatch '^(av|altgraph|pefile|pyinstaller|pip)' | ForEach-Object {
        $name = $_.Name -replace '\.dist-info$'
        Get-ChildItem $_.FullName -Recurse -File | Where-Object Name -match '^(LICEN[CS]E|COPYING|NOTICE)' |
            ForEach-Object { Copy-Item $_.FullName "$app\licenses\$name-$($_.Name)" -Force }
    }
}

# The AI server, without the parts for CUDA and ROCm (3.6 GB). It uses the graphics card through Vulkan instead.
$ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama'
if (!(Test-Path "$ollama\ollama.exe")) { throw 'Install Ollama on this PC first; its small parts are copied from there' }
Copy-Item "$ollama\ollama.exe" "$app\ollama" -Force
Get-ChildItem "$ollama\lib\ollama" | Where-Object Name -notmatch '^(cuda|rocm|mlx)' |
    Copy-Item -Destination "$app\ollama\lib\ollama" -Recurse -Force
Write-Output "Staged $app"

if ($Installer) {
    & 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' /Qp Betaal.iss
    if ($LASTEXITCODE) { throw 'Installer build failed' }
    Write-Output 'Built dist\BetaalSetup.exe'
}
