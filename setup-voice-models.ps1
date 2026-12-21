# Downloads the voice models and checks them. Run by setup.ps1. No elevated privileges required.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!(Test-Path .venv\Lib\site-packages\openwakeword)) { throw 'Install requirements-main.lock first' }
foreach ($item in (Get-Content -Raw -LiteralPath voice-models.json | ConvertFrom-Json)) {
    $path = $item.file
    if (!(Test-Path -LiteralPath $path)) {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $path) | Out-Null
        & curl.exe --fail --location --silent --show-error --proto '=https' --retry 2 $item.url -o $path
        if ($LASTEXITCODE) { throw "Could not fetch $path" }
    }
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $item.sha256) {
        throw "Hash mismatch at $path"
    }
}
Expand-Archive -LiteralPath models\vosk-model-small-en-us-0.15.zip -DestinationPath models -Force
Write-Output 'Verified all voice models.'
