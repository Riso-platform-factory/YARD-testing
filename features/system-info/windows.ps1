$sysinfoChecks = Join-Path $PSScriptRoot checks.py

function Invoke-SysinfoCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $sysinfoChecks @args 2>&1
    $code = $LASTEXITCODE
    if ($output) { Driver-Log ($output -join ' ') }
    if ($code -ne 0) { throw ($output -join ' ') }
}

function Run-SystemInfoCopy([string]$Name) {
    $homeDir = Join-Path $caseDir home
    & python -X utf8 (Join-Path $PSScriptRoot '../i18n/checks.py') seed $homeDir en
    if ($LASTEXITCODE -ne 0) { throw 'Locale seed failed' }
    Start-Yard $feature.tour ''
    Focus-Window $script:yardHandle
    [Windows.Forms.SendKeys]::SendWait('^+p')
    [void](Wait-TourElement 'Command palette dialog' @{ Name = 'Command palette'; IsOffscreen = $false })
    [Windows.Forms.SendKeys]::SendWait('Copy System Information')
    Start-Sleep -Milliseconds 300
    $text = Read-YardClipboard { [Windows.Forms.SendKeys]::SendWait('{ENTER}') }
    [IO.File]::WriteAllText((Join-Path $caseDir 'clipboard.txt'), $text, [Text.UTF8Encoding]::new($false))
    Invoke-SysinfoCheck clipboard (Join-Path $caseDir 'clipboard.txt') $homeDir
    Capture final
    Focus-Window $script:yardHandle
    [Windows.Forms.SendKeys]::SendWait('^q')
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw 'YARD did not quit cleanly with exit code 0.'
    }
    $script:app.Dispose()
    $script:app = $null
    Invoke-SysinfoCheck trace $homeDir
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-SystemInfoCopy $Name })
}
