# Prepares this folder for running or building Betaal. Needs Python 3.12. Downloads about 2 GB.
#   powershell -ExecutionPolicy Bypass -File setup.ps1
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
foreach ($part in @(@('.venv', 'requirements-main.lock'), @('.venv\voice', 'requirements-voice.lock'))) {
    & py -3.12 -m venv $part[0]
    if ($LASTEXITCODE) { throw 'Install Python 3.12 first' }
    & "$($part[0])\Scripts\python.exe" -m pip install --no-deps --require-hashes -r $part[1]
    if ($LASTEXITCODE) { throw "Installing $($part[1]) failed" }
}
& powershell -NoProfile -ExecutionPolicy Bypass -File setup-voice-models.ps1
if ($LASTEXITCODE) { throw 'Downloading the voice models failed' }
Write-Host 'Done. Run it with: ollama pull qwen3-vl:4b-instruct, then .\.venv\Scripts\pythonw Betaal.pyw'
