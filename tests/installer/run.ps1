# Tests the installer's update safety with a test build (ISCC /DTEST): its own name, AppId, folders and a fake program,
# so the real Betaal and its data are never touched. Needs Inno Setup 6. Takes about 3 minutes.
#   powershell -ExecutionPolicy Bypass -File tests\installer\run.ps1
param([string]$Work = (Join-Path $env:TEMP 'betaal-installer-test'))
$ErrorActionPreference = 'Stop'
$jarvis = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$iscc = 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
if (Test-Path $Work) { Remove-Item $Work -Recurse -Force }
$app = Join-Path $Work 'app'; $data = Join-Path $Work 'data'; $logs = Join-Path $Work 'logs'
New-Item -ItemType Directory $Work, $data, $logs | Out-Null
$env:BETAAL_TEST_DIR = $app; $env:BETAAL_TEST_DATA = $data
$failures = 0

# A fake program: Betaal.exe is a copy of ping.exe (it can run, and --quit just fails), plus many small files.
function Make-Payload($Name, $Files) {
    $p = Join-Path $Work "payload-$Name"
    New-Item -ItemType Directory "$p\_internal", "$p\ollama\lib", "$p\VoiceWorker" | Out-Null
    Copy-Item "$env:windir\System32\PING.EXE" "$p\Betaal.exe"
    Copy-Item "$env:windir\System32\PING.EXE" "$p\VoiceWorker\VoiceWorker.exe"
    Set-Content "$p\_internal\version.txt" $Name
    $bytes = New-Object byte[] 4096
    for ($i = 0; $i -lt $Files; $i++) { [IO.File]::WriteAllBytes("$p\_internal\f$i.bin", $bytes) }
    [IO.File]::WriteAllBytes("$p\ollama\lib\model.bin", (New-Object byte[] 5MB))
    $p
}
$v1 = Make-Payload 'v1' 1500
$v2 = Make-Payload 'v2' 1700
foreach ($v in @(@('1', $v1), @('2', $v2))) {
    & $iscc /Qp /DTEST "/DPayload=$($v[1])" "/O$Work" "/FSetupTest$($v[0])" (Join-Path $jarvis 'Betaal.iss') | Out-Null
    if ($LASTEXITCODE) { throw "Test installer build failed" }
}
# The user's data, which every case must keep.
Set-Content "$data\settings.json" '{"JARVIS_WAKE_WORD_MODEL": "hey_betaal"}'
Set-Content "$data\memory.json" '{"notes": [{"id": 1, "text": "test note"}]}'
Set-Content "$data\routines.json" '{"routines": []}'
function DataHash { (Get-ChildItem $data -File | Sort-Object Name | ForEach-Object { (Get-FileHash $_.FullName).Hash }) -join ',' }
$dataBefore = DataHash

function Install($Which, $Case) {
    $log = Join-Path $logs "$Case.log"
    $p = Start-Process (Join-Path $Work "SetupTest$Which.exe") "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=`"$log`"" -Wait -PassThru
    [pscustomobject]@{ Code = $p.ExitCode; Log = $log }
}
function Version { if (Test-Path "$app\_internal\version.txt") { (Get-Content "$app\_internal\version.txt").Trim() } else { 'none' } }
function Files { if (Test-Path $app) { @(Get-ChildItem $app -Recurse -File | Where-Object { $_.Name -notlike 'unins*' -and $_.Name -ne 'close-betaal.ps1' }).Count } else { 0 } }
function Runs { if (-not (Test-Path "$app\Betaal.exe")) { return $false }; $p = Start-Process "$app\Betaal.exe" '-n 1 127.0.0.1' -WindowStyle Hidden -Wait -PassThru; $p.ExitCode -eq 0 }
function Check($Case, $Result, $WantOk, $WantVersion, $WantFiles) {
    $ok = ($Result.Code -eq 0) -eq $WantOk
    $state = (Version) -eq $WantVersion -and (Files) -eq $WantFiles -and (Runs) -and -not (Test-Path "$app.previous") -and (DataHash) -eq $dataBefore
    $script:failures += [int](-not ($ok -and $state))
    $why = if ($Result.Code) { (Select-String -Path $Result.Log -Pattern 'still in use|Put the previous|did not finish|Test: blocking|Not enough free|PrepareToInstall failed|Rolling back' | Select-Object -Last 3 | ForEach-Object { $_.Line.Substring(24) }) -join ' / ' } else { '' }
    "{0} {1,-44} exit {2}, version {3}, files {4}, runs {5}, data kept {6}  {7}" -f $(if ($ok -and $state) { 'PASS' } else { 'FAIL' }), $Case, $Result.Code, (Version), (Files), (Runs), ((DataHash) -eq $dataBefore), $why
}
$n1 = 1500 + 5; $n2 = 1700 + 5   # f*.bin + version, model, 2 exes, + 1 (counted below)
$n1 = @(Get-ChildItem $v1 -Recurse -File).Count; $n2 = @(Get-ChildItem $v2 -Recurse -File).Count

Check 'clean install (v1)' (Install 1 'clean') $true 'v1' $n1
Check 'update v1 -> v2' (Install 2 'update') $true 'v2' $n2

$running = Start-Process "$app\Betaal.exe" '-n 600 127.0.0.1' -WindowStyle Hidden -PassThru
Check 'update while it is running (v2 -> v1)' (Install 1 'while-open') $true 'v1' $n1
"     the running copy was closed: $($running.HasExited)"

$env:BETAAL_TEST_FAIL_AT = '900'
Check 'failure part way through (v1 -> v2)' (Install 2 'forced-failure') $false 'v1' $n1
Remove-Item Env:BETAAL_TEST_FAIL_AT

# A file held open by another program (as Windows Error Reporting does after a crash), released after 15 s.
$lock = { param($f, $s) $h = [IO.File]::Open($f, 'Open', 'Read', 'None'); Start-Sleep $s; $h.Close() }
$job = Start-Job $lock -ArgumentList "$app\_internal\f10.bin", 15
Start-Sleep 2
Check 'file in use for 15 s (v1 -> v2)' (Install 2 'locked-briefly') $true 'v2' $n2
$job | Wait-Job | Remove-Job

$job = Start-Job $lock -ArgumentList "$app\_internal\f10.bin", 100
Start-Sleep 2
Check 'file in use for longer than 60 s (v2 -> v1)' (Install 1 'locked-long') $false 'v2' $n2
$job | Stop-Job -PassThru | Remove-Job

$env:BETAAL_TEST_MIN_FREE = '999999999999999'
Check 'not enough disk space (v2 -> v1)' (Install 1 'low-disk') $false 'v2' $n2
Remove-Item Env:BETAAL_TEST_MIN_FREE

# The PC lost power during an earlier update: the old program is half moved aside.
New-Item -ItemType Directory "$app.previous" | Out-Null
Move-Item "$app\Betaal.exe" "$app.previous\Betaal.exe"; Move-Item "$app\_internal" "$app.previous\_internal"
Check 'earlier update cut off by power loss (v2 -> v1)' (Install 1 'power-loss') $true 'v1' $n1

$un = Start-Process (Get-ChildItem $app -Filter 'unins*.exe' | Select-Object -First 1).FullName '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait -PassThru
Start-Sleep 3
$left = if (Test-Path $app) { @(Get-ChildItem $app -Recurse -File).Count } else { 0 }
$ok = $un.ExitCode -eq 0 -and $left -eq 0 -and (DataHash) -eq $dataBefore
$failures += [int](-not $ok)
"{0} {1,-44} exit {2}, files left {3}, data kept {4}" -f $(if ($ok) { 'PASS' } else { 'FAIL' }), 'uninstall', $un.ExitCode, $left, ((DataHash) -eq $dataBefore)

"RESULT $failures failed. Logs: $logs"
exit $failures
