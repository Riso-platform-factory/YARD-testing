$hangsChecks = Join-Path $PSScriptRoot checks.py

function Invoke-HangsCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $hangsChecks @args 2>&1
    $code = $LASTEXITCODE
    if ($output) { Driver-Log ($output -join ' ') }
    if ($code -ne 0) { throw ($output -join ' ') }
}

function Run-LogHangs([string]$Name) {
    $homeDir = Join-Path $caseDir home
    $sourceDir = $env:GITHUB_WORKSPACE + '\yard'
    & python -X utf8 (Join-Path $PSScriptRoot '../i18n/checks.py') seed $homeDir en
    if ($LASTEXITCODE -ne 0) { throw 'Locale seed failed' }
    Start-Yard $feature.tour 'hangs'
    Read-Card initial @('Hangs and frame timing')
    Click-Yard 'Block the UI for 6 seconds'
    $state = @{ error = '' }
    try {
        [void](Wait-Observation 'hang WARN with stall_ms >= 5000' {
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $hangsChecks warn $homeDir $sourceDir 2>&1
            if ($LASTEXITCODE -eq 0) {
                Driver-Log ($output -join ' ')
                return $true
            }
            $state.error = $output -join ' '
            return $false
        } 15)
    } catch {
        throw "$($_.Exception.Message) $($state.error)"
    }
    $text = Read-YardClipboard { Click-Yard 'Copy Frame Timing' }
    [IO.File]::WriteAllText((Join-Path $caseDir 'clipboard.txt'), $text, [Text.UTF8Encoding]::new($false))
    Invoke-HangsCheck clipboard (Join-Path $caseDir 'clipboard.txt')
    Capture final
    Focus-Window $script:yardHandle
    [Windows.Forms.SendKeys]::SendWait('^q')
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw 'YARD did not quit cleanly with exit code 0.'
    }
    $script:app.Dispose()
    $script:app = $null
    Invoke-HangsCheck summary $homeDir $sourceDir
    Invoke-HangsCheck trace $homeDir
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-LogHangs $Name })
}
