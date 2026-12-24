# Builds dist\Betaal-<edition> and, with -Installer, dist\BetaalSetup-<Edition>.exe. Run in jarvis/. Installs and
# uploads nothing.
#   -Part voice | app : build only that program (the two can run side by side)
#   -AssembleOnly     : only put the finished parts together
#   -Edition          : small, medium or all (default). One program; editions differ in what is packed with it.
param([ValidateSet('all', 'voice', 'app')][string]$Part = 'all', [switch]$AssembleOnly, [switch]$Installer,
      [ValidateSet('all', 'small', 'medium')][string]$Edition = 'all')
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

$editions = if ($Edition -eq 'all') { 'small', 'medium' } else { , $Edition }
if (!(Test-Path dist\Betaal\Betaal.exe)) { throw 'Missing desktop executable' }
foreach ($ed in $editions) {
# Small has no AI server, no voice engine and no Stuart voice: it uses the Windows voice.
$full = $ed -ne 'small'
$app = "dist\Betaal-$ed"
if (Test-Path $app) { Remove-Item $app -Recurse -Force }  # only ever our own build output
New-Item -ItemType Directory -Force $app, "$app\models", "$app\licenses" | Out-Null
Copy-Item dist\Betaal\Betaal.exe, dist\Betaal\_internal $app -Recurse -Force
Set-Content "$app\edition.txt" $ed -Encoding ascii -NoNewline
Copy-Item models\vosk-model-small-en-us-0.15 "$app\models" -Recurse -Force
if ($full) {
    if (!(Test-Path dist\VoiceWorker\VoiceWorker.exe)) { throw 'Missing worker executable' }
    Copy-Item dist\VoiceWorker $app -Recurse -Force
    Copy-Item models\pocket "$app\models" -Recurse -Force
    New-Item -ItemType Directory -Force "$app\ollama\lib\ollama" | Out-Null
}
Copy-Item assets\betaal.ico, THIRD-PARTY.md, LICENSE.txt $app -Force; Copy-Item licenses\*.txt, licenses\*.pdf "$app\licenses" -Force

# Licence texts of the bundled packages, one file per package.
$sites = if ($full) { '.venv\Lib\site-packages', '.venv\voice\Lib\site-packages' } else { , '.venv\Lib\site-packages' }
foreach ($site in $sites) {
    Get-ChildItem $site -Directory -Filter '*.dist-info' | Where-Object Name -notmatch '^(av|altgraph|pefile|pyinstaller|pip)' | ForEach-Object {
        $name = $_.Name -replace '\.dist-info$'
        Get-ChildItem $_.FullName -Recurse -File | Where-Object Name -match '^(LICEN[CS]E|COPYING|NOTICE)' |
            ForEach-Object { Copy-Item $_.FullName "$app\licenses\$name-$($_.Name)" -Force }
    }
}

# The AI server, without the parts for CUDA and ROCm (3.6 GB). It uses the graphics card through Vulkan instead.
if ($full) {
    $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama'
    if (!(Test-Path "$ollama\ollama.exe")) { throw 'Install Ollama on this PC first; its small parts are copied from there' }
    Copy-Item "$ollama\ollama.exe" "$app\ollama" -Force
    Get-ChildItem "$ollama\lib\ollama" | Where-Object Name -notmatch '^(cuda|rocm|mlx)' |
        Copy-Item -Destination "$app\ollama\lib\ollama" -Recurse -Force
}
Write-Output "Staged $app"

if ($Installer) {
    & 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' /Qp "/DEdition=$ed" Betaal.iss
    if ($LASTEXITCODE) { throw "Installer build failed ($ed)" }
    Write-Output "Built dist\BetaalSetup-$((Get-Culture).TextInfo.ToTitleCase($ed)).exe"
}
}
