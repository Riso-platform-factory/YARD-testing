# Called in the pinned YARD checkout by the Windows job, using its build cache.
$ErrorActionPreference = 'Stop'
$log = Join-Path $env:RESULTS 'c3-tests.log'
$caseDir = Join-Path $env:RESULTS 'c3-tests'
New-Item -ItemType Directory -Path $caseDir -Force | Out-Null
Remove-Item -LiteralPath $log -Force -ErrorAction SilentlyContinue
# PowerShell 5.1 wraps native stderr as error records when redirected.
$ErrorActionPreference = 'Continue'

$overall = 0
function Invoke-C3Step([string[]]$CargoArgs, [switch]$Append) {
    if ($Append) {
        & cargo test --locked @CargoArgs 2>&1 | Tee-Object -FilePath $log -Append
    } else {
        & cargo test --locked @CargoArgs 2>&1 | Tee-Object -FilePath $log
    }
    $stepCode = $LASTEXITCODE
    if ($script:overall -eq 0 -and $stepCode -ne 0) {
        $script:overall = $stepCode
    }
}

Invoke-C3Step @(
    '-p', 'yard_shell',
    '--test', 'document_drafts',
    '--test', 'document_drafts_logging',
    '--test', 'document_drafts_abort',
    '--test', 'frame_timing',
    '--test', 'frame_timing_logging',
    '--test', 'system_info',
    '--test', 'system_info_logging'
)
Invoke-C3Step @('-p', 'yard_log') -Append
Invoke-C3Step @('-p', 'yard_app', '--test', 'hang_monitor_logging') -Append

if ($overall -eq 0) {
    $status = 'PASS'
    $detail = 'C3 cargo tests passed. See c3-tests.log.'
} else {
    $status = 'FAIL'
    $detail = "C3 cargo tests failed (exit $overall). See c3-tests.log."
}
Set-Content -LiteralPath (Join-Path $caseDir 'result.txt') -Encoding UTF8 -Value @($status, $detail)
Set-Content -LiteralPath (Join-Path $caseDir 'checks.txt') -Encoding UTF8 -Value $detail
if ($overall -ne 0) { exit $overall }
