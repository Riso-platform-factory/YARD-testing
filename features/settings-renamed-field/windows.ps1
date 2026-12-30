$renamedChecks = Join-Path $PSScriptRoot checks.py

function Invoke-RenamedCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $renamedChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Assert-RenamedView([string]$Phase) {
    $path = Join-Path $caseDir "$Phase-native.json"
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "Settings card $Phase" {
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            $statuses = @(Get-RawUiaDescendants $script:yardWindow | ForEach-Object {
                if ($_.Current.ControlType -eq [System.Windows.Automation.ControlType]::StatusBar) {
                    if ($_.Current.Name) { $_.Current.Name }
                    else {
                        $text = Get-Pattern $_ ([System.Windows.Automation.TextPattern]::Pattern)
                        if ($text) { $text.DocumentRange.GetText(-1).Trim() }
                    }
                }
            })
            ConvertTo-Json -InputObject $statuses | Set-Content -Encoding UTF8 $path
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $renamedChecks view $path $Phase 2>&1
            if ($LASTEXITCODE -eq 0) { return $true }
            $state.error = $output -join ' '
            return $false
        })
    } catch {
        throw "$($_.Exception.Message) $($state.error)"
    }
    Capture $Phase $script:yardWindow
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        Invoke-RenamedCheck seed (Join-Path $caseDir home)
        Start-Yard $feature.tour $feature.runner.$Name.value
        Trace settings-tour --field case=write
        Assert-RenamedView before
        Invoke-RenamedCheck disk $env:YARD_HOME before
        Trace settings-register --field section=settings_tour --level WARN --message 'deprecated settings field'
        Invoke-RenamedCheck startup $env:YARD_HOME

        Click-Yard 'size +1'
        Trace settings-write --field section=settings_tour --field field=size --message written
        Assert-RenamedView after
        Invoke-RenamedCheck disk $env:YARD_HOME after

        Focus-Window $script:yardHandle
        [System.Windows.Forms.SendKeys]::SendWait('^q')
        if (-not $script:app.WaitForExit(15000)) { throw 'yard.exe did not quit.' }
        $script:app.ExitCode | Set-Content -Encoding ASCII (Join-Path $caseDir exit-code.txt)
        Driver-Log "yard.exe exit code $($script:app.ExitCode)"
        Invoke-RenamedCheck finish $env:YARD_HOME windows
    })
}
