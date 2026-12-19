$tourTabsRoot = $PSScriptRoot
$tourTabsChecks = Join-Path $PSScriptRoot checks.py
if (-not ('NativeUiaProperties' -as [type])) { Add-Type -Path (Join-Path $PSScriptRoot ../accessibility/NativeUiaProperties.cs) }
function Read-TourTabsNode($Element, $Parent, $Rows) {
    $id = $Rows.Count; $c = $Element.Current
    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $toggle = Get-Pattern $Element ([System.Windows.Automation.TogglePattern]::Pattern)
    $value = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    $textPattern = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
    $description = if ($c.ControlType -eq [System.Windows.Automation.ControlType]::ListItem) { [NativeUiaProperties]::ReadDescription($script:yardHandle, $c.Name) } else { '' }
    $b = $c.BoundingRectangle
    $bounds = if ($b.IsEmpty -or [double]::IsNaN($b.X) -or [double]::IsInfinity($b.Width)) { $null } else { @([int]$b.X, [int]$b.Y, [int]$b.Width, [int]$b.Height) }
    $Rows.Add([pscustomobject]@{ id=$id; parent=$Parent; name=$c.Name; description=$description
        role=$c.ControlType.ProgrammaticName; focused=$c.HasKeyboardFocus
        selected=$(if ($selected) { $selected.Current.IsSelected } else { $false })
        toggle_state=$(if ($toggle) { $toggle.Current.ToggleState.ToString() } else { $null })
        value=$(if ($value) { $value.Current.Value } elseif ($textPattern) { $textPattern.DocumentRange.GetText(-1).Trim() } else { '' })
        bounds=$bounds })
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $child = $walker.GetFirstChild($Element)
    while ($child) { Read-TourTabsNode $child $id $Rows; $child = $walker.GetNextSibling($child) }
}
function Get-TourTabsNode([string]$Name, [string]$Role) {
    $type = switch ($Role) { item { 'ListItem' } tab { 'TabItem' } button { 'Button' } search { 'Edit' } }
    Wait-Observation "Tour node $Name" {
        $root = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $nodes = @(Get-RawUiaDescendants $root | Where-Object { $_.Current.Name -ceq $Name -and $_.Current.ControlType.ProgrammaticName -eq "ControlType.$type" })
        if ($nodes.Count -eq 1) { $nodes[0] }
    }
}
function Click-TourTabsNode($Node) {
    $b = $Node.Current.BoundingRectangle
    $w = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle).Current.BoundingRectangle
    if ($b.IsEmpty -or -not $w.Contains($b.Left+$b.Width/2, $b.Top+$b.Height/2)) { throw 'Pointer target outside YARD' }
    Click-Element $Node
}
function Assert-TourTabs($Spec, [string]$Label) {
    $specJson = ConvertTo-Json -Compress -Depth 8 $Spec
    # Pass JSON as a file to preserve quotes across native PowerShell invocation.
    $specPath = Join-Path $caseDir "$Label-spec.json"
    $specJson | Set-Content -Encoding UTF8 $specPath
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "Tour evidence $Label" {
            $root = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            $rows = [System.Collections.Generic.List[object]]::new()
            Read-TourTabsNode $root $null $rows
            $path = Join-Path $caseDir "$Label-uia.json"
            ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 8 | Set-Content -Encoding UTF8 $path
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $tourTabsChecks tree $path "@$specPath" 2>&1
            if ($LASTEXITCODE -eq 0) { return $true }
            $state.error = (($output | ForEach-Object { "$_" }) | Select-Object -Last 3) -join ' '
            $false
        })
    } catch {
        if ($state.error) { throw "$($_.Exception.Message): $($state.error)" }
        throw
    }
    Capture $Label ([System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle))
}
function Invoke-TourTabsChild {
    $child = $null
    try {
        $childId = Wait-Observation 'tour-run child PID' {
            $records = Get-Content (Join-Path $caseDir home/logs/lifecycle.jsonl) | ForEach-Object { $_ | ConvertFrom-Json }
            $run = @($records | Where-Object { $_.name -eq 'tour-run' -and $_.fields.tour -eq 'layout_tour' })
            if ($run.Count -eq 1) {
                $recorded = @($records | Where-Object { $_.kind -eq 'line' -and $_.group -eq $run[0].id -and $_.message -eq 'fields recorded' -and $_.fields.pid })
                if ($recorded.Count -eq 1) { [int]$recorded[0].fields.pid }
            }
        }
        if ($childId -eq $script:app.Id) { throw 'Own-window tour did not spawn a second process' }
        $child = Get-Process -Id $childId
        $handle = Wait-Observation 'own-window tour native window' {
            $h = [DesktopInput]::FindWindow($childId, 'Zed::Window', '')
            if ($h -ne [IntPtr]::Zero) { $h }
        }
        $root = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
        $rows = [System.Collections.Generic.List[object]]::new()
        Read-TourTabsNode $root $null $rows
        ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 8 | Set-Content -Encoding UTF8 (Join-Path $caseDir child-uia.json)
        if (@($rows | Where-Object { $_.name -eq 'Tours' -and $_.role -in @('ControlType.List', 'ControlType.Button') }).Count) { throw 'Own-window variable must not register Tours view' }
        if (@($rows | Where-Object { $_.name -eq 'Activity Bar' }).Count) { throw 'Own-window variable must not show Tours Activity Bar' }
        Capture child $root
    } finally {
        if ($child -and -not $child.HasExited) {
            Focus-Window $handle
            [Windows.Forms.SendKeys]::SendWait('^+w')
            if (-not $child.WaitForExit(15000)) { Stop-TestProcess $child; throw 'Child tour did not close' }
        }
        Focus-Window $script:yardHandle
    }
}
function Invoke-TourTabsScenario([string]$Scenario) {
    Start-Yard $feature.tour ''
    $steps = & python -X utf8 (Join-Path $tourTabsRoot plan.py) $Scenario | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw 'Tour plan failed' }
    $i = 0
    foreach ($step in $steps) {
        switch ($step.op) {
            observe { Assert-TourTabs $step.spec "$Scenario-$i" }
            search {
                $label = if ($Scenario -eq 'language') { 'Tìm chuyến tham quan' } else { 'Search tours' }
                Click-TourTabsNode (Get-TourTabsNode $label search)
                [Windows.Forms.SendKeys]::SendWait('^a{BACKSPACE}')
                if ($step.text) { [Windows.Forms.SendKeys]::SendWait($step.text) }
                [void](Wait-Observation 'search query entered' {
                    $node = Get-TourTabsNode $label search
                    $p = Get-Pattern $node ([System.Windows.Automation.ValuePattern]::Pattern)
                    $p -and $p.Current.Value -ceq $step.text
                })
            }
            click { Click-TourTabsNode (Get-TourTabsNode $step.name $step.role) }
            enter {
                $reached = $false
                foreach ($attempt in 1..100) {
                    if ((Get-TourTabsNode $step.name $step.role).Current.HasKeyboardFocus) { $reached = $true; break }
                    [Windows.Forms.SendKeys]::SendWait('{TAB}')
                    Start-Sleep -Milliseconds 40
                }
                if (-not $reached) { throw 'Tour row is not keyboard reachable' }
                [Windows.Forms.SendKeys]::SendWait('{ENTER}')
            }
            key {
                $keys = switch ($step.key) { close { '^w' } palette { '^+p' } enter { '{ENTER}' } }
                [Windows.Forms.SendKeys]::SendWait($keys)
            }
            type { [Windows.Forms.SendKeys]::SendWait($step.text) }
            child { Invoke-TourTabsChild }
        }
        $i++
    }
    Focus-Window $script:yardHandle
    $exitKey = if ($Scenario -eq 'cases-and-close') { '^q' } else { '^+w' }
    [Windows.Forms.SendKeys]::SendWait($exitKey)
    if (-not $script:app.WaitForExit(15000)) { throw 'YARD did not close' }
    $script:app.WaitForExit()
    $script:app = $null
    $ErrorActionPreference = 'Continue'
    $traceOutput = & python -X utf8 $tourTabsChecks trace $caseDir $Scenario 2>&1
    $traceExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($traceExit -ne 0) { throw ("Tour trace evidence failed: " + (($traceOutput | ForEach-Object { "$_" }) -join ' ')) }
}
function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $originalDirectory = $caseDir
        $homePath = Join-Path $caseDir home
        Remove-Item Env:DATA_TABLE_TOUR, Env:RICH_TEXT_TOUR -ErrorAction SilentlyContinue
        $locale = if ($Name -eq 'tour-tabs-language') { 'vi' } else { 'en' }
        & python -X utf8 (Join-Path $tourTabsRoot ../i18n/checks.py) seed $homePath $locale
        if ($LASTEXITCODE -ne 0) { throw 'Locale fixture failed' }
        try {
            if ($Name -eq 'tour-tabs-variables') { $env:DATA_TABLE_TOUR='selection'; $env:RICH_TEXT_TOUR='links' }
            Invoke-TourTabsScenario $Name.Substring(10)
            if ($Name -eq 'tour-tabs-variables') {
                Remove-Item Env:RICH_TEXT_TOUR
                $env:DATA_TABLE_TOUR='s45-unknown'
                $caseDir = Join-Path $caseDir unknown
                New-Item -ItemType Directory -Force $caseDir | Out-Null
                Invoke-TourTabsScenario unknown
            }
        } finally {
            $caseDir = $originalDirectory
            Remove-Item Env:DATA_TABLE_TOUR, Env:RICH_TEXT_TOUR -ErrorAction SilentlyContinue
            & python -X utf8 (Join-Path $tourTabsRoot ../i18n/checks.py) seed $homePath en
        }
    })
}
