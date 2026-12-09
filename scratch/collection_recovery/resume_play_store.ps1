# Run from the project root in a PowerShell terminal with internet access.
$ErrorActionPreference = 'Stop'
$queueDir = 'scratch/outputs/play_store/remaining_2026-10-21'
$queue = Get-Content "$queueDir/status.json" -Raw | ConvertFrom-Json
if ($queue.state -ne 'stopped') {
    throw "Wait for the queue to stop before resuming. Current state: $($queue.state)"
}
$processIds = @($queue.supervisor_pid)
foreach ($category in @('productivity', 'shopping', 'social')) {
    $processFile = "scratch/outputs/play_store/${category}_us_remaining_2026-10-21/process.json"
    $processIds += (Get-Content $processFile -Raw | ConvertFrom-Json).pid
}
foreach ($processId in $processIds) {
    if (Get-Process -Id $processId -ErrorAction SilentlyContinue) {
        throw "Recorded process $processId still exists; verify it before resuming."
    }
}
# Verify connectivity before removing the checkpoint stop markers.
Invoke-WebRequest -Uri 'https://play.google.com/store/apps' -UseBasicParsing -TimeoutSec 30 | Out-Null
$stopFiles = @("$queueDir/STOP")
foreach ($category in @('productivity', 'shopping', 'social')) {
    $stopFiles += "data/raw/play_store/${category}_us_remaining_2026-10-21/STOP"
}
foreach ($stopFile in $stopFiles) {
    if (Test-Path -LiteralPath $stopFile) {
        Remove-Item -LiteralPath $stopFile
    }
}
& .venv-playstore/Scripts/python.exe -u collection/play_store/parallel_batch.py --queue-name remaining_2026-10-21 --concurrency 3
if ($LASTEXITCODE -ne 0) {
    throw "Collection supervisor exited with code $LASTEXITCODE. Check the queue dashboard."
}
