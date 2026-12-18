function Assert-SettingsPage([string]$Phase = 'open', [string]$Search = 'Search settings', [string]$Value = '') {
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "Settings page $Phase" {
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            $rows = @(Get-RawUiaDescendants $script:yardWindow | ForEach-Object {
                $current = $_.Current
                $pattern = Get-Pattern $_ ([System.Windows.Automation.ValuePattern]::Pattern)
                $textPattern = Get-Pattern $_ ([System.Windows.Automation.TextPattern]::Pattern)
                [pscustomobject]@{ name = $current.Name; role = $current.ControlType.ProgrammaticName
                    focused = $current.HasKeyboardFocus; value = $(if ($pattern) { $pattern.Current.Value } elseif ($textPattern) { $textPattern.DocumentRange.GetText(-1).Trim() } else { '' }) }
            })
            $path = Join-Path $caseDir "settings-$Phase-uia.json"
            ConvertTo-Json -InputObject $rows -Depth 5 | Set-Content -Encoding UTF8 $path
            $arguments = @($path, $Phase, $Search)
            if ($Value) { $arguments += $Value }
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 (Join-Path $PSScriptRoot checks.py) @arguments 2>&1
            if ($LASTEXITCODE -eq 0) { return $true }
            $state.error = (($output | ForEach-Object { "$_" }) | Select-Object -Last 3) -join ' '
            $false
        })
    } catch {
        if ($state.error) { throw "$($_.Exception.Message): $($state.error)" }
        throw
    }
}

function Get-SettingsVisibleContentRect {
    $client = Get-VisibleClientRect $script:yardHandle
    if ($client.IsEmpty -or $client.Width -le 0 -or $client.Height -le 0) {
        return [Drawing.Rectangle]::Empty
    }
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    if ($scale -le 0) { $scale = 1.0 }
    # Leave room below the custom title bar and above the Settings scroll
    # viewport's bottom padding (~25px inside the client rect) so controls
    # near the edge are scrolled cleanly into the clickable area.
    $topInset = [int][Math]::Ceiling(44 * $scale)
    $bottomInset = [int][Math]::Ceiling(30 * $scale)
    $top = $client.Top + $topInset
    $bottom = $client.Bottom - $bottomInset
    if ($bottom -le $top) { return $client }
    [Drawing.Rectangle]::FromLTRB($client.Left, $top, $client.Right, $bottom)
}

function Test-SettingsElementInView($Element, [Drawing.Rectangle]$SafeRect = [Drawing.Rectangle]::Empty) {
    if (-not $Element) { return $false }
    try {
        if ($Element.Current.IsOffscreen) { return $false }
        $b = $Element.Current.BoundingRectangle
    } catch [System.Windows.Automation.ElementNotAvailableException] {
        return $false
    }
    if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0 -or
        [double]::IsNaN($b.Left) -or [double]::IsNaN($b.Top) -or
        [double]::IsInfinity($b.Width) -or [double]::IsInfinity($b.Height)) {
        return $false
    }
    if ($SafeRect.IsEmpty) { $SafeRect = Get-SettingsVisibleContentRect }
    if ($SafeRect.IsEmpty) { return $false }
    $vis = Get-PointerTargetVisibility $Element $script:yardHandle
    if (-not $vis.Valid) { return $false }
    ($b.Left -ge $SafeRect.Left) -and ($b.Right -le $SafeRect.Right) -and
        ($b.Top -ge $SafeRect.Top) -and ($b.Bottom -le $SafeRect.Bottom)
}

function Find-SettingsElementOnce([string]$Label, $ControlType = $null, [switch]$IncludeOffscreen) {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    if ($ControlType) {
        $found = Find-Element $script:yardWindow @{ Name = $Label; ControlType = $ControlType; IsOffscreen = $false }
        if ($found) { return $found }
        $raw = @(Get-RawUiaDescendants $script:yardWindow | Where-Object {
            try { $_.Current.Name -ceq $Label -and $_.Current.ControlType -eq $ControlType }
            catch [System.Windows.Automation.ElementNotAvailableException] { $false }
        })
        $visible = $raw | Where-Object {
            try { -not $_.Current.IsOffscreen } catch { $false }
        } | Select-Object -First 1
        if ($visible) { return $visible }
        if ($IncludeOffscreen) { return ($raw | Select-Object -First 1) }
        return $null
    }
    $found = Find-YardButton $script:yardWindow $Label -AnyControlType
    if ($found -or -not $IncludeOffscreen) { return $found }
    Get-RawUiaDescendants $script:yardWindow | Where-Object {
        try { $_.Current.Name -ceq $Label }
        catch [System.Windows.Automation.ElementNotAvailableException] { $false }
    } | Select-Object -First 1
}

function Ensure-SettingsControlInView($Element, [string]$Label = '', $ControlType = $null) {
    if (-not $Element) { return $Element }
    $safeRect = Get-SettingsVisibleContentRect
    if (Test-SettingsElementInView $Element $safeRect) { return $Element }

    $resolvedLabel = if ($Label) { $Label } else {
        try { $Element.Current.Name } catch { '' }
    }
    $resolvedType = if ($ControlType) { $ControlType } else {
        try { $Element.Current.ControlType } catch { $null }
    }
    # Dropdown choices live inside a floating popover rather than the scrolled page.
    if ($resolvedType -eq [System.Windows.Automation.ControlType]::CheckBox) {
        return $Element
    }

    $initialBounds = $null
    try { $initialBounds = $Element.Current.BoundingRectangle } catch {}

    $scrollPattern = Get-Pattern $Element ([System.Windows.Automation.ScrollItemPattern]::Pattern)
    if ($scrollPattern) {
        try { $scrollPattern.ScrollIntoView() } catch {}
        Start-Sleep -Milliseconds 100
        if ($resolvedLabel) {
            $fresh = Find-SettingsElementOnce $resolvedLabel $resolvedType -IncludeOffscreen
            if ($fresh) { $Element = $fresh }
        }
        if (Test-SettingsElementInView $Element $safeRect) { return $Element }
    }

    Focus-Window $script:yardHandle
    $client = Get-VisibleClientRect $script:yardHandle
    if ($client.IsEmpty -or $client.Width -le 0 -or $client.Height -le 0) { return $Element }
    $safeRect = Get-SettingsVisibleContentRect
    $isSidebar = ($resolvedType -eq [System.Windows.Automation.ControlType]::ListItem) -or
        ($initialBounds -and -not $initialBounds.IsEmpty -and $initialBounds.Right -le ($client.Left + [int]($client.Width * 0.28)))
    $wheelX = if ($isSidebar) { $client.Left + [int]($client.Width * 0.14) } else { $client.Left + [int]($client.Width * 0.45) }
    $wheelY = $client.Top + [int]($client.Height * 0.5)

    $scrolled = 0
    $tabbed = 0
    $stagnant = 0
    $lastTop = $null
    for ($attempt = 0; $attempt -lt 12; $attempt++) {
        if ($resolvedLabel) {
            $fresh = Find-SettingsElementOnce $resolvedLabel $resolvedType -IncludeOffscreen
            if ($fresh) { $Element = $fresh }
        }
        if (Test-SettingsElementInView $Element $safeRect) { break }
        $b = $null
        try { $b = $Element.Current.BoundingRectangle } catch {}
        if ($b -and -not $b.IsEmpty -and -not [double]::IsNaN($b.Top)) {
            if ($null -ne $lastTop -and [Math]::Abs($b.Top - $lastTop) -lt 1.0) {
                $stagnant++
                if ($stagnant -ge 2) { break }
            } else {
                $stagnant = 0
            }
            $lastTop = $b.Top
        }
        $delta = if (-not $b -or $b.IsEmpty -or $b.Bottom -gt $safeRect.Bottom) { -120 }
                 elseif ($b.Top -lt $safeRect.Top) { 120 }
                 else { break }
        [DesktopInput]::ScrollWheel($wheelX, $wheelY, $delta, 2)
        $scrolled++
        Start-Sleep -Milliseconds 150
    }

    if (-not (Test-SettingsElementInView $Element $safeRect)) {
        $focusable = $false
        try { $focusable = $Element.Current.IsKeyboardFocusable } catch {}
        if ($focusable) {
            $alreadyFocused = $false
            try { $alreadyFocused = $Element.Current.HasKeyboardFocus } catch {}
            if ($alreadyFocused) {
                [System.Windows.Forms.SendKeys]::SendWait('{TAB}')
                Start-Sleep -Milliseconds 80
                [System.Windows.Forms.SendKeys]::SendWait('+{TAB}')
                $tabbed += 2
                Start-Sleep -Milliseconds 150
            } else {
                for ($tabStep = 0; $tabStep -lt 30; $tabStep++) {
                    if ($resolvedLabel) {
                        $fresh = Find-SettingsElementOnce $resolvedLabel $resolvedType -IncludeOffscreen
                        if ($fresh) { $Element = $fresh }
                    }
                    $isFocused = $false
                    try { $isFocused = $Element.Current.HasKeyboardFocus } catch {}
                    if ($isFocused) { break }
                    [System.Windows.Forms.SendKeys]::SendWait('{TAB}')
                    $tabbed++
                    Start-Sleep -Milliseconds 80
                }
                Start-Sleep -Milliseconds 150
            }
            if ($resolvedLabel) {
                $fresh = Find-SettingsElementOnce $resolvedLabel $resolvedType -IncludeOffscreen
                if ($fresh) { $Element = $fresh }
            }
        }
    }

    if ($scrolled -gt 0 -or $tabbed -gt 0) {
        $afterBounds = $null
        try { $afterBounds = $Element.Current.BoundingRectangle } catch {}
        $beforeText = if ($initialBounds -and -not $initialBounds.IsEmpty) {
            "($([int]$initialBounds.Left),$([int]$initialBounds.Top),$([int]$initialBounds.Right),$([int]$initialBounds.Bottom))"
        } else { 'empty' }
        $afterText = if ($afterBounds -and -not $afterBounds.IsEmpty) {
            "($([int]$afterBounds.Left),$([int]$afterBounds.Top),$([int]$afterBounds.Right),$([int]$afterBounds.Bottom))"
        } else { 'empty' }
        Driver-Log "Brought '$resolvedLabel' into Settings view (wheel=${scrolled}x, tab=${tabbed}x, before=$beforeText, after=$afterText)."
    }
    return $Element
}

function Click-SettingsElement($Element, [string]$Label = '', $ControlType = $null) {
    $Element = Ensure-SettingsControlInView $Element $Label $ControlType
    Click-Element $Element
}
