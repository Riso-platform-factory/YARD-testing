$toursSidebarRoot = $PSScriptRoot
$toursSidebarChecks = Join-Path $toursSidebarRoot checks.py

function Read-ToursSidebarNode($Element, $Parent, $Rows) {
    $id = $Rows.Count
    $c = $Element.Current
    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $toggle = Get-Pattern $Element ([System.Windows.Automation.TogglePattern]::Pattern)
    $value = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    $textPattern = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
    $b = $c.BoundingRectangle
    $bounds = if (-not $b.IsEmpty -and $b.Width -gt 0 -and $b.Height -gt 0) {
        @([int]$b.X, [int]$b.Y, [int]$b.Width, [int]$b.Height)
    } else { $null }
    $Rows.Add([pscustomobject]@{
        id = $id
        parent = $Parent
        name = $c.Name
        description = $c.HelpText
        role = $c.ControlType.ProgrammaticName
        focused = $c.HasKeyboardFocus
        selected = $(if ($selected) { $selected.Current.IsSelected } else { $false })
        toggle_state = $(if ($toggle) { $toggle.Current.ToggleState.ToString() } else { $null })
        value = $(if ($value) { $value.Current.Value } elseif ($textPattern) { $textPattern.DocumentRange.GetText(-1).Trim() } else { '' })
        bounds = $bounds
    })
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $child = $walker.GetFirstChild($Element)
    while ($child) {
        Read-ToursSidebarNode $child $id $Rows
        $child = $walker.GetNextSibling($child)
    }
}

function Assert-ToursSidebar([string]$Phase, [string]$Locale = 'en') {
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "Tours sidebar $Phase $Locale" {
            $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            $rows = [System.Collections.Generic.List[object]]::new()
            Read-ToursSidebarNode $window $null $rows
            $path = Join-Path $caseDir "$Locale-$Phase-uia.json"
            ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 8 | Set-Content -Encoding UTF8 $path
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $toursSidebarChecks tree $path $Phase $Locale 2>&1
            $code = $LASTEXITCODE
            $ErrorActionPreference = 'Stop'
            if ($code -eq 0) { return $true }
            $state.error = (($output | ForEach-Object { "$_" }) | Select-Object -Last 3) -join ' '
            $false
        })
    } catch {
        if ($state.error) { throw "$($_.Exception.Message): $($state.error)" }
        throw
    }
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    Capture "$Locale-$Phase" $script:yardWindow
}

function Get-ToursSidebarNode([string]$Name, [string]$ControlType) {
    Wait-Observation "Tours sidebar node '$Name' ($ControlType)" {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $matches = @(Get-RawUiaDescendants $window | Where-Object {
            $_.Current.Name -ceq $Name -and $_.Current.ControlType.ProgrammaticName -ceq $ControlType
        })
        if ($matches.Count -eq 1) { $matches[0] }
    }
}

function Click-ToursSidebarNode($Node) {
    Focus-Window $script:yardHandle
    $b = $Node.Current.BoundingRectangle
    if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0) {
        throw "Empty bounds for '$($Node.Current.Name)'"
    }
    $x = [int]($b.Left + $b.Width / 2)
    $y = [int]($b.Top + $b.Height / 2)
    [void](Assert-PointInWindowAndWorkArea $x $y $script:yardHandle $Node.Current.Name)
    [DesktopInput]::ClickWithSendInput($x, $y)
    [System.Windows.Forms.Application]::DoEvents()
}

function Filter-ToursSidebar([string]$Query) {
    $search = Get-ToursSidebarNode 'Search tours' 'ControlType.Edit'
    Click-ToursSidebarNode $search
    [Windows.Forms.SendKeys]::SendWait('^a{BACKSPACE}')
    [Windows.Forms.SendKeys]::SendWait($Query)
    [void](Wait-Observation "search query '$Query' entered" {
        $node = Get-ToursSidebarNode 'Search tours' 'ControlType.Edit'
        $p = Get-Pattern $node ([System.Windows.Automation.ValuePattern]::Pattern)
        $p -and $p.Current.Value -ceq $Query
    })
    Get-ToursSidebarNode $Query 'ControlType.ListItem'
}

function Set-ToursSidebarLocale([string]$Locale) {
    & python -X utf8 (Join-Path $toursSidebarRoot '../i18n/checks.py') seed (Join-Path $caseDir home) $Locale
    if ($LASTEXITCODE -ne 0) { throw "Locale fixture failed for '$Locale'" }
}

function Close-ToursSidebarClean {
    if (-not $script:app) { return }
    Focus-Window $script:yardHandle
    [Windows.Forms.SendKeys]::SendWait('^+w')
    if (-not $script:app.WaitForExit(15000)) { throw 'YARD window did not close cleanly' }
    $script:app.WaitForExit()
    if ($script:app.ExitCode -ne 0) { throw "YARD exited with code $($script:app.ExitCode)" }
    $script:app.Dispose()
    $script:app = $null
    $script:yardWindow = $null
    $script:yardHandle = [IntPtr]::Zero
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $slug = $Name.Substring('tours-sidebar-'.Length)
        Remove-Item Env:CACHE_TOUR -ErrorAction SilentlyContinue
        Set-ToursSidebarLocale en
        try {
            switch ($Name) {
                tours-sidebar-fresh {
                    Start-Yard $feature.tour ''
                    Assert-ToursSidebar fresh en
                }
                tours-sidebar-open {
                    Start-Yard $feature.tour ''
                    Assert-ToursSidebar fresh en
                    $row = Filter-ToursSidebar 'Cache folder'
                    Click-ToursSidebarNode $row
                    Assert-ToursSidebar opened en
                    $closeBtn = Get-ToursSidebarNode 'Close Cache folder' 'ControlType.Button'
                    Click-ToursSidebarNode $closeBtn
                    Assert-ToursSidebar closed en
                }
                tours-sidebar-enter {
                    Start-Yard $feature.tour ''
                    Assert-ToursSidebar fresh en
                    [void](Filter-ToursSidebar 'Cache folder')
                    [Windows.Forms.SendKeys]::SendWait('{DOWN}')
                    Assert-ToursSidebar row-focused en
                    [Windows.Forms.SendKeys]::SendWait('{ENTER}')
                    Assert-ToursSidebar entered en
                }
                tours-sidebar-variable {
                    $env:CACHE_TOUR = '1'
                    Start-Yard $feature.tour ''
                    Assert-ToursSidebar variable en
                }
                tours-sidebar-vi {
                    Start-Yard $feature.tour ''
                    Assert-ToursSidebar fresh en
                    Set-ToursSidebarLocale vi
                    Assert-ToursSidebar vi vi
                    Set-ToursSidebarLocale en
                    Assert-ToursSidebar restored-en en
                }
                default {
                    throw "Unknown tours-sidebar case '$Name'"
                }
            }
            Close-ToursSidebarClean
            $ErrorActionPreference = 'Continue'
            $traceOut = & python -X utf8 $toursSidebarChecks trace $caseDir $slug 2>&1
            $traceExit = $LASTEXITCODE
            $ErrorActionPreference = 'Stop'
            if ($traceExit -ne 0) {
                throw ("Tours sidebar trace evidence failed: " + (($traceOut | ForEach-Object { "$_" }) -join ' '))
            }
            Driver-Log (($traceOut | ForEach-Object { "$_" }) -join ' ')
        } finally {
            Remove-Item Env:CACHE_TOUR -ErrorAction SilentlyContinue
            Set-ToursSidebarLocale en
        }
    })
}
