# Called in the pinned YARD checkout by the Windows job, using its build cache.
$ErrorActionPreference = 'Stop'
$log = Join-Path $env:RESULTS 'file-watch-tests.log'
$caseDir = Join-Path $env:RESULTS 'file-watch-tests'
New-Item -ItemType Directory -Path $caseDir -Force | Out-Null
# PowerShell 5.1 wraps native stderr as error records when redirected.
$ErrorActionPreference = 'Continue'
& cargo test --locked -p yard_shell `
    --test file_watch `
    --test file_watch_native_loss `
    --test file_watch_logging `
    --test file_watch_pool_and_resilience `
    --test file_watch_symlinks `
    --test file_watch_symlink_logging `
    --test file_watch_start_failure_logging `
    2>&1 | Tee-Object -FilePath $log
$code = $LASTEXITCODE
if ($code -eq 0) {
    $status = 'PASS'
    $detail = 'File-watch cargo tests passed. See file-watch-tests.log.'
} else {
    $status = 'FAIL'
    $detail = "File-watch cargo tests failed (exit $code). See file-watch-tests.log."
}
Set-Content -LiteralPath (Join-Path $caseDir 'result.txt') -Encoding UTF8 -Value @($status, $detail)
Set-Content -LiteralPath (Join-Path $caseDir 'checks.txt') -Encoding UTF8 -Value $detail
if ($code -ne 0) { exit $code }
