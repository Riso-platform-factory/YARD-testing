$trayChecks = Join-Path $PSScriptRoot checks.py
$trayTooltip = 'YARD tray tour'
$overflowClasses = @('TopLevelWindowForOverflowXamlIsland', 'NotifyIconOverflowWindow')
$taskbarClasses = @('Shell_TrayWnd', 'Shell_SecondaryTrayWnd')

if (-not ('NativeTrayMenu' -as [type])) {
    Add-Type -Path (Join-Path $PSScriptRoot NativeTrayMenu.cs)
}

function Assert-TrayRunning {
    if ($script:app.HasExited) { throw "YARD exited early with code $($script:app.ExitCode)." }
}

function Export-TrayUiaTree([string]$Path) {
    $winEl = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $nodes = [System.Collections.Generic.List[object]]::new()
    foreach ($el in Get-RawUiaDescendants $winEl) {
        try {
            $c = $el.Current
            $role = $c.ControlType.ProgrammaticName
            if ($role -cne 'ControlType.Button' -and $role -cne 'ControlType.StatusBar') { continue }
            $b = $c.BoundingRectangle
            $bounds = if ($b.IsEmpty) { $null } else {
                @{ x = [int]$b.X; y = [int]$b.Y; w = [int]$b.Width; h = [int]$b.Height }
            }
            $nodes.Add(@{
                role = $role
                name = [string]$c.Name
                text = ''
                offscreen = [bool]$c.IsOffscreen
                bounds = $bounds
            })
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    ConvertTo-Json -InputObject @($nodes.ToArray()) -Depth 4 -Compress | Set-Content -Encoding UTF8 $Path
}

function Read-TrayCard([string]$Image, [string]$Mode, [string]$Expected = '') {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $treeArgs = @()
    if ($Expected) { $treeArgs += $Expected }
    $treePath = Join-Path $caseDir "$Image-uia.json"
    do {
        Assert-TrayRunning
        if ([DesktopInput]::GetForegroundWindow() -eq $script:yardHandle) {
            Export-TrayUiaTree $treePath
            try {
                $ErrorActionPreference = 'Continue'
                $output = & python $trayChecks tree $treePath $Mode @treeArgs 2>&1
            } finally {
                $ErrorActionPreference = 'Stop'
            }
            if ($LASTEXITCODE -eq 0) {
                Capture $Image $script:yardWindow
                return $output
            }
        } else {
            $output = 'YARD lost focus before reading the tray card.'
        }
        Start-Sleep -Milliseconds 200
    } while ($timer.Elapsed.TotalSeconds -lt 10)
    Capture $Image $script:yardWindow
    throw ($output -join ' ')
}

function Confirm-TrayCard([string]$Image, [string]$Expected) {
    Focus-Window $script:yardHandle
    Read-TrayCard $Image status $Expected
    Driver-Log "Card ${Image}: $Expected"
}

function Click-TrayCard([string]$Step, [string]$Label) {
    Focus-Window $script:yardHandle
    $point = Read-TrayCard "$Step-button" button $Label
    if ($point -notmatch '^(\d+) (\d+)$') { throw "No unique screen location for $Label." }
    $x = [int]$Matches[1]
    $y = [int]$Matches[2]
    [DesktopInput]::ClickWithSendInput($x, $y)
    Driver-Log "Clicked '$Label'."
}

function Trace-Tray([string]$Group) {
    Trace $Group --field extension=tray_tour @args
}

function Get-TraySurfaces([string[]]$Classes) {
    foreach ($className in $Classes) {
        Find-Elements $root $children @{ClassName = $className} | Where-Object {
            -not $_.Current.IsOffscreen -and -not $_.Current.BoundingRectangle.IsEmpty
        }
    }
}

function Find-TrayIcon {
    foreach ($surface in (Get-TraySurfaces ($taskbarClasses + $overflowClasses))) {
        foreach ($property in @('Name', 'HelpText')) {
            $icon = Find-Elements $surface $descendants @{$property = $trayTooltip} | Where-Object {
                -not $_.Current.IsOffscreen -and -not $_.Current.BoundingRectangle.IsEmpty
            } | Select-Object -First 1
            if ($icon) { return $icon }
        }
    }
}

function Open-TrayOverflow {
    if (Get-TraySurfaces $overflowClasses) { return }
    foreach ($taskbar in (Get-TraySurfaces $taskbarClasses)) {
        $button = Find-Elements $taskbar $descendants @{ControlType = $buttonType} | Where-Object {
            -not $_.Current.IsOffscreen -and -not $_.Current.BoundingRectangle.IsEmpty -and
                ($_.Current.Name -match '^(Show hidden icons|Notification Chevron)' -or
                 $_.Current.AutomationId -eq 'SystemTrayIconOverflowButton')
        } | Select-Object -First 1
        if ($button) {
            Click-Element $button
            [void](Wait-Observation 'open notification area overflow' { Get-TraySurfaces $overflowClasses })
            Driver-Log 'Opened the notification area overflow.'
            return
        }
    }
    Driver-Log 'No visible overflow button on the taskbar.'
}

function Get-TrayIcon {
    Assert-TrayRunning
    $icon = Find-TrayIcon
    if ($icon) { return $icon }
    [void](Wait-Observation 'Explorer taskbar' { Get-TraySurfaces $taskbarClasses })
    Open-TrayOverflow
    return Wait-Observation "notification area icon '$trayTooltip'" {
        Assert-TrayRunning
        Find-TrayIcon
    }
}

function Confirm-TrayAbsent([string]$Image) {
    [void](Wait-Observation 'Explorer taskbar' { Get-TraySurfaces $taskbarClasses })
    Open-TrayOverflow
    [void](Wait-Observation "absence of '$trayTooltip' from the notification area" {
        for ($sample = 0; $sample -lt 5; $sample++) {
            if (Find-TrayIcon) { return $false }
            Start-Sleep -Milliseconds 150
        }
        return $true
    })
    Capture $Image
    Driver-Log "The taskbar and any available overflow no longer contain '$trayTooltip'."
}

function Show-Tray {
    Click-TrayCard show 'Show tray'
    Trace-Tray tray-set --message shown
    Confirm-TrayCard shown 'Tray shown'
    [void](Get-TrayIcon)
    Capture tray-icon
    Driver-Log "UI Automation observed '$trayTooltip' in the notification area."
}

function Invoke-TrayMenuItem([string]$Label) {
    Focus-Window $script:yardHandle
    $bounds = (Get-TrayIcon).Current.BoundingRectangle
    [NativeTrayMenu]::RightClick([int]($bounds.X + $bounds.Width / 2), [int]($bounds.Y + $bounds.Height / 2))
    $menu = Wait-Observation 'YARD native tray popup' {
        Assert-TrayRunning
        $window = [DesktopInput]::FindWindow($script:app.Id, '#32768', '')
        if ($window -ne [IntPtr]::Zero) {
            $handle = [NativeTrayMenu]::FromWindow($window)
            if ($handle -ne [IntPtr]::Zero) { $handle }
        }
    }
    Capture tray-menu
    $labels = [NativeTrayMenu]::Labels($menu)
    $expected = @('Say hello', '<separator>', 'More', 'New Window', 'Quit')
    if (($labels -join '|') -cne ($expected -join '|')) {
        throw "Unexpected native tray menu labels: $($labels -join ', ')."
    }
    $submenu = [NativeTrayMenu]::GetSubMenu($menu, 2)
    if ($submenu -eq [IntPtr]::Zero -or ([NativeTrayMenu]::Labels($submenu) -join '|') -cne 'Inner') {
        throw 'The More submenu did not contain Inner.'
    }
    Driver-Log "Observed native tray menu: $($labels -join ', '), with Inner under More."
    $index = [Array]::IndexOf($labels, $Label)
    $item = [NativeTrayMenu]::ItemRect($menu, $index)
    [DesktopInput]::ClickWithSendInput([int](($item.Left + $item.Right) / 2), [int](($item.Top + $item.Bottom) / 2))
    Driver-Log "Clicked native tray menu item '$Label'."
}

function Wait-TrayExit([string]$Action) {
    if (-not $script:app.WaitForExit(15000)) { throw "YARD did not exit within 15 seconds after $Action." }
    if ($script:app.ExitCode -ne 0) { throw "YARD exited with code $($script:app.ExitCode) after $Action." }
    Driver-Log "YARD exited successfully after $Action."
}

function Invoke-TrayCase([string]$Name) {
    $dot = [char]0x00B7
    Start-Yard $feature.tour '1'
    Read-TrayCard buttons card
    switch ($Name) {
        'show-remove' {
            Show-Tray
            Click-TrayCard remove 'Remove tray'
            Trace-Tray tray-remove --message removed
            Confirm-TrayCard removed 'Tray removed'
            Confirm-TrayAbsent no-icon-after-remove
        }
        'menu-actions' {
            Confirm-TrayCard counters-start "Say hello: 0 $dot Inner: 0 $dot Activations: 0"
            Show-Tray
            Invoke-TrayMenuItem 'Say hello'
            $dispatch = @('--field', 'action=tray_tour::SayHello', '--message', 'dispatched')
            Trace-Tray tray-menu-action @dispatch
            # The notification area can take focus before the action is dispatched.
            try {
                Trace-Tray tray-menu-action @dispatch --event-field 'target=last active window' --timeout 0
            } catch {
                Trace-Tray tray-menu-action @dispatch --event-field target=window --timeout 0
            }
            Confirm-TrayCard hello "Say hello: 1 $dot Inner: 0 $dot Activations: 0"
            Click-Element (Get-TrayIcon)
            Trace-Tray tray-activate --message handled
            Confirm-TrayCard activated "Say hello: 1 $dot Inner: 0 $dot Activations: 1"
        }
        'refusals' {
            Click-TrayCard invalid 'Invalid icon'
            Trace-Tray tray-set --level INFO --message refused --event-field 'reason=tray icon is not a valid PNG'
            Confirm-TrayCard invalid "InvalidIcon $dot tray icon is not a valid PNG"
        }
        'quit' {
            Show-Tray
            Invoke-TrayMenuItem Quit
            Wait-TrayExit 'tray Quit'
            Trace-Tray tray-menu-action --field action=yard::Quit --message dispatched --timeout 3
            Confirm-TrayAbsent no-icon-after-quit
            return
        }
    }
    Assert-TrayRunning
    Focus-Window $script:yardHandle
    [System.Windows.Forms.SendKeys]::SendWait('^q')
    Wait-TrayExit Ctrl+Q
}

function Run-FeatureCase([string]$Name) {
    if ($Name -ne 'privacy-and-errors') {
        [void](Run-Case $Name { Invoke-TrayCase $Name })
    }
}
