# Used by the installer and the uninstaller. Asks Betaal to quit and waits until nothing from its folder is running.
# After 10 seconds it is ended. Exit code 1: something is still running, so no file may be touched.
param([Parameter(Mandatory)][string]$Folder)
$inside = $Folder.TrimEnd('\') + '\'
function Running {
    @(Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($inside, 'OrdinalIgnoreCase') -and $_.ProcessName -notlike 'unins*' })
}
if (Running) { Start-Process ($inside + 'Betaal.exe') '--quit' -WindowStyle Hidden }
for ($i = 0; $i -lt 40; $i++) {
    if ($i -gt 2 -and !(Running)) { Start-Sleep 1; exit 0 }
    if ($i -ge 20) { Running | Stop-Process -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 500
}
exit 1
