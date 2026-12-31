. (Join-Path $PSScriptRoot "../../scripts/tour-case.ps1")

$treeChecks = Join-Path $PSScriptRoot checks.py

function Invoke-TreeEditCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $treeChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    return ($output -join ' ')
}

function Invoke-TreeTraceCount([string]$HomePath) {
    return [int](Invoke-TreeEditCheck trace-count $HomePath).Trim()
}

function Get-TreeEditRows {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $tree = $null
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen) { continue }
            if ($c.ControlType -eq [System.Windows.Automation.ControlType]::Tree -and $c.Name -ceq 'Editable projects') {
                $tree = $el
                break
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    if (-not $tree) { return $null }
    $rows = @()
    foreach ($el in Get-RawUiaDescendants $tree) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen) { continue }
            if ($c.ControlType -ne [System.Windows.Automation.ControlType]::TreeItem) { continue }
            $sel = Get-Pattern $el ([System.Windows.Automation.SelectionItemPattern]::Pattern)
            $selected = if ($sel) { [bool]$sel.Current.IsSelected } else { $false }
            $desc = ''
            try { $desc = [string]$c.HelpText } catch {}
            if (-not $desc) {
                try { $desc = [string]$el.GetCurrentPropertyValue([System.Windows.Automation.AutomationElement]::FullDescriptionProperty) } catch {}
            }
            $rows += [ordered]@{
                name = [string]$c.Name
                selected = $selected
                description = $desc
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    return $rows
}

function Write-TreeEditRowsFile($Rows) {
    $path = Join-Path $caseDir 'tree-edit-rows.json'
    $json = ConvertTo-Json -InputObject @($Rows) -Compress -Depth 4
    [IO.File]::WriteAllText($path, $json, [Text.UTF8Encoding]::new($false))
    return $path
}

function Wait-TreeEditRows([string]$Stage, [string]$Selected = '') {
    $msg = Wait-Observation "tree rows stage=$Stage" {
        $rows = Get-TreeEditRows
        if ($null -eq $rows) { return $null }
        $rowsFile = Write-TreeEditRowsFile $rows
        $ErrorActionPreference = 'Continue'
        $argsList = @('rows-file', $rowsFile, $Stage)
        if ($Selected) { $argsList += $Selected }
        $output = & python $treeChecks @argsList 2>&1
        if ($LASTEXITCODE -eq 0) { ($output -join ' ') }
    } 10
    Driver-Log $msg
}

function Wait-TreeEditSelected([string]$RowName) {
    $msg = Wait-Observation "tree row selected=$RowName" {
        $rows = Get-TreeEditRows
        if ($null -eq $rows) { return $null }
        $rowsFile = Write-TreeEditRowsFile $rows
        $ErrorActionPreference = 'Continue'
        $output = & python $treeChecks selected-file $rowsFile $RowName 2>&1
        if ($LASTEXITCODE -eq 0) { ($output -join ' ') }
    } 8
    Driver-Log $msg
}

function Wait-TreeEditTrace([string]$HomePath, [int]$After, [int]$ExpectedEdits) {
    $msg = Wait-Observation "tree-edit edits=$ExpectedEdits" {
        $ErrorActionPreference = 'Continue'
        $output = & python $treeChecks trace-edit $HomePath $After $ExpectedEdits 2>&1
        if ($LASTEXITCODE -eq 0) { ($output -join ' ') }
    } 8
    Driver-Log $msg
}

function Wait-TreeRefreshTrace([string]$HomePath, [int]$After) {
    $msg = Wait-Observation 'tree-set-roots roots=1' {
        $ErrorActionPreference = 'Continue'
        $output = & python $treeChecks trace-refresh $HomePath $After 2>&1
        if ($LASTEXITCODE -eq 0) { ($output -join ' ') }
    } 8
    Driver-Log $msg
}

function Click-TreeEditRow([string]$RowName) {
    $element = Wait-Observation "tree item $RowName in Editable projects" {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
            try {
                $c = $el.Current
                if ($c.IsOffscreen) { continue }
                if ($c.ControlType -eq [System.Windows.Automation.ControlType]::Tree -and $c.Name -ceq 'Editable projects') {
                    foreach ($item in Get-RawUiaDescendants $el) {
                        $ic = $item.Current
                        if (-not $ic.IsOffscreen -and $ic.ControlType -eq [System.Windows.Automation.ControlType]::TreeItem -and $ic.Name -ceq $RowName) {
                            return $item
                        }
                    }
                }
            } catch [System.Windows.Automation.ElementNotAvailableException] {}
        }
    } 8
    Click-Element $element
}

function Run-TreeEditCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    Start-Yard $feature.tour (Get-TourSpec $Name value)
    Trace (Get-TourSpec $Name init)
    Read-Card initial @((Get-TourSpec $Name title))

    # Wait for "Projects" to finish loading its initial four children.
    Wait-TreeEditRows loaded

    # Five edits: five more rows and one tree-edit group with edits=5.
    $after = Invoke-TreeTraceCount $homePath
    Click-Yard 'Five edits'
    Wait-TreeEditRows five-edits
    Wait-TreeEditTrace $homePath $after 5

    # Choose Engineering, rename it, then move it up.
    Click-TreeEditRow 'Engineering'
    Wait-TreeEditSelected 'Engineering'

    $after = Invoke-TreeTraceCount $homePath
    Click-Yard 'Rename'
    Wait-TreeEditRows renamed 'Renamed project 19'
    Wait-TreeEditTrace $homePath $after 1

    $after = Invoke-TreeTraceCount $homePath
    Click-Yard 'Move up'
    Wait-TreeEditRows moved 'Renamed project 19'
    Wait-TreeEditTrace $homePath $after 1

    # Remove the renamed project.
    $after = Invoke-TreeTraceCount $homePath
    Click-Yard 'Remove'
    Wait-TreeEditRows removed
    Wait-TreeEditTrace $homePath $after 1

    # Refresh replaces the roots while keeping Projects open with its edited children.
    $after = Invoke-TreeTraceCount $homePath
    Click-Yard 'Refresh'
    Wait-TreeRefreshTrace $homePath $after
    Wait-TreeEditRows refreshed

    Capture final
    Driver-Log (Invoke-TreeEditCheck privacy $homePath)
    $manifest = Join-Path $PSScriptRoot 'feature.json'
    & python (Join-Path $PSScriptRoot '../../scripts/tour-case.py') $manifest $Name privacy --home $homePath
    if ($LASTEXITCODE -ne 0) { throw 'Feature privacy or ERROR check failed' }
}

function Run-FeatureCase([string]$Name) {
    if ($Name -eq 'tree-view-edit') {
        [void](Run-Case $Name { Run-TreeEditCase $Name })
        return
    }
    [void](Run-Case $Name {
        Start-Yard $feature.tour (Get-TourSpec $Name value)
        Trace (Get-TourSpec $Name init)
        Read-Card initial @((Get-TourSpec $Name title))
        Invoke-TourSteps $Name
        if (Get-Command Test-TourNativeEvidence -CommandType Function -ErrorAction SilentlyContinue) { Test-TourNativeEvidence }
        Capture final
        $manifest = Join-Path $PSScriptRoot 'feature.json'
        & python (Join-Path $PSScriptRoot '../../scripts/tour-case.py') $manifest $Name privacy --home (Join-Path $caseDir home)
        if ($LASTEXITCODE -ne 0) { throw 'Feature privacy or ERROR check failed' }
    })
}

function Invoke-TourCheckpoint([string]$Stage) {
    $null = Wait-Observation "reveal checkpoint $Stage" {
        Capture "reveal-$Stage" $script:yardWindow
        $pixels = Save-CaptionPixels (Join-Path $caseDir "reveal-$Stage.png")
        & python (Join-Path $PSScriptRoot '../../scripts/reveal-checks.py') tree-view $Stage $caseDir $pixels $tesseract
        if ($LASTEXITCODE -eq 0) { $true }
    }
}
