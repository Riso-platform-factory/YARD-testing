. (Join-Path $PSScriptRoot "../../scripts/tour-case.ps1")

function Test-TourNativeEvidence {
    $check = switch ($caseName) {
        'websocket-post-smoke' { 'post-trace' }
        'websocket-limits-smoke' { 'limits-trace' }
        default { '' }
    }
    if ($check) {
        $prevErrorAction = $ErrorActionPreference
        try {
            $ErrorActionPreference = 'Continue'
            $output = & python (Join-Path $PSScriptRoot checks.py) $check (Join-Path $caseDir home) 2>&1
            $exitCode = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prevErrorAction
        }
        if ($exitCode -ne 0) { throw ($output -join ' ') }
        if ($output) { Driver-Log ($output -join ' ') }
    }
}
