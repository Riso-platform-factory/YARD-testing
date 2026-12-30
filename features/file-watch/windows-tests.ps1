# Called in the pinned YARD checkout by the Windows job, using its build cache.
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Path $env:RESULTS -Force | Out-Null
$log = Join-Path $env:RESULTS 'file-watch-tests.log'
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
if ($code -ne 0) { exit $code }
