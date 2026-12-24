$uiChecks = Join-Path $PSScriptRoot checks.py

if (-not ('UiDesignNative' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Drawing;
using System.Runtime.InteropServices;

public static class UiDesignNative {
    const uint WM_CLOSE = 0x0010;
    [StructLayout(LayoutKind.Sequential)]
    struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    struct POINT { public int X, Y; }

    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool MoveWindow(IntPtr hWnd, int x, int y, int width, int height, bool repaint);
    [DllImport("user32.dll")]
    public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetClientRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool ClientToScreen(IntPtr hWnd, ref POINT point);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool PostMessageW(IntPtr hWnd, uint msg, UIntPtr wParam, IntPtr lParam);

    public static Rectangle GetClientScreenRect(IntPtr hwnd) {
        RECT r;
        if (!GetClientRect(hwnd, out r)) throw new System.ComponentModel.Win32Exception();
        POINT pt = new POINT { X = 0, Y = 0 };
        if (!ClientToScreen(hwnd, ref pt)) throw new System.ComponentModel.Win32Exception();
        return new Rectangle(pt.X, pt.Y, r.Right - r.Left, r.Bottom - r.Top);
    }

    public static Rectangle GetOuterRect(IntPtr hwnd) {
        RECT r;
        if (!GetWindowRect(hwnd, out r)) throw new System.ComponentModel.Win32Exception();
        return new Rectangle(r.Left, r.Top, r.Right - r.Left, r.Bottom - r.Top);
    }

    public static void CloseWindow(IntPtr hwnd) {
        PostMessageW(hwnd, WM_CLOSE, UIntPtr.Zero, IntPtr.Zero);
    }
}
'@ -ReferencedAssemblies System.Drawing
}

function Invoke-UiCheck {
    $ErrorActionPreference = 'Continue'
    $argv = @($args)
    for ($i = 0; $i -lt $argv.Count; $i++) {
        $s = [string]$argv[$i]
        if ($s.StartsWith('{') -or $s.StartsWith('[')) {
            $argv[$i] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($s))
        }
    }
    $output = & python $uiChecks @argv 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Get-UiScale {
    $dpi = [DesktopInput]::GetDpiForWindow($script:yardHandle)
    if ($dpi -le 0) { return 1.0 }
    return ($dpi / 96.0)
}

function Set-UiWindowClientSize([int]$LogicalW, [int]$LogicalH) {
    $scale = Get-UiScale
    $wa = [System.Windows.Forms.Screen]::FromHandle($script:yardHandle).WorkingArea
    $outer = [UiDesignNative]::GetOuterRect($script:yardHandle)
    $client = [UiDesignNative]::GetClientScreenRect($script:yardHandle)
    $extraW = [Math]::Max(0, $outer.Width - $client.Width)
    $extraH = [Math]::Max(0, $outer.Height - $client.Height)
    $targetW = [Math]::Min($wa.Width - 16, [int][Math]::Round($LogicalW * $scale) + $extraW)
    $targetH = [Math]::Min($wa.Height - 16, [int][Math]::Round($LogicalH * $scale) + $extraH)
    $x = [Math]::Max($wa.X + 8, [Math]::Min($wa.Right - $targetW - 8, $wa.X + 40))
    $y = [Math]::Max($wa.Y + 8, [Math]::Min($wa.Bottom - $targetH - 8, $wa.Y + 24))
    if (-not [UiDesignNative]::MoveWindow($script:yardHandle, $x, $y, $targetW, $targetH, $true)) {
        throw "MoveWindow($x,$y,$targetW,$targetH) failed."
    }
    Start-Sleep -Milliseconds 300
    Focus-Window $script:yardHandle
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $actualClient = [UiDesignNative]::GetClientScreenRect($script:yardHandle)
    Driver-Log "Sized window client=($($actualClient.X),$($actualClient.Y) $($actualClient.Width)x$($actualClient.Height)) logical=${LogicalW}x${LogicalH} scale=$scale"
}

function Park-UiPointer {
    $c = [UiDesignNative]::GetClientScreenRect($script:yardHandle)
    $px = [Math]::Max($c.Left + 2, $c.Right - 16)
    $py = [Math]::Max($c.Top + 2, $c.Bottom - 16)
    [void][UiDesignNative]::SetCursorPos($px, $py)
}

function Capture-UiClient([string]$Image) {
    $rect = [UiDesignNative]::GetClientScreenRect($script:yardHandle)
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $crop = [Drawing.Rectangle]::Intersect($screen, $rect)
    if ($crop.Width -le 0 -or $crop.Height -le 0) { throw "Empty client capture rect for $Image" }
    $bitmap = [Drawing.Bitmap]::new($crop.Width, $crop.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($crop.Location, [Drawing.Point]::Empty, $crop.Size)
        $bitmap.Save((Join-Path $caseDir "$Image.png"), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
    return @{ x = [int]$crop.X; y = [int]$crop.Y; w = [int]$crop.Width; h = [int]$crop.Height }
}

function Get-UiSnapshot([string[]]$HeadingNames, [string[]]$OtherNames) {
    $scale = Get-UiScale
    $client = [UiDesignNative]::GetClientScreenRect($script:yardHandle)
    $win = @{ x = [int]$client.X; y = [int]$client.Y; w = [int]$client.Width; h = [int]$client.Height }
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)

    $all = [System.Collections.Generic.List[object]]::new()
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen) { continue }
            $b = $c.BoundingRectangle
            if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0) { continue }
            $all.Add(@{
                name = $c.Name
                role = $c.ControlType.ProgrammaticName
                x = [int]$b.X
                y = [int]$b.Y
                w = [int]$b.Width
                h = [int]$b.Height
            })
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }

    $topChrome = @($all | Where-Object {
        ($_.role -ceq 'ControlType.MenuBar' -or $_.role -ceq 'ControlType.MenuItem' -or $_.name -cin @('Minimize', 'Maximize', 'Restore', 'Close')) -and
        $_.y -lt ($win.y + [int][Math]::Round(64 * $scale))
    } | ForEach-Object { $_.y + $_.h })
    $tbBottom = if ($topChrome.Count -gt 0) { ($topChrome | Measure-Object -Maximum).Maximum } else { $win.y + [int][Math]::Round(34 * $scale) }

    # S47: page tours mount the Tours Activity Bar left of the body; record its
    # right edge as body_left and exclude Activity Bar controls from card controls.
    $activityBars = @($all | Where-Object { $_.role -ceq 'ControlType.ToolBar' -and $_.name -ceq 'Activity Bar' })
    $bodyLeft = if ($activityBars.Count -gt 0) {
        ($activityBars | ForEach-Object { $_.x + $_.w } | Measure-Object -Maximum).Maximum
    } else {
        $win.x
    }

    $headings = [System.Collections.Generic.List[object]]::new()
    $fields = [System.Collections.Generic.List[object]]::new()
    $controls = [System.Collections.Generic.List[object]]::new()
    $otherBoxes = [System.Collections.Generic.List[object]]::new()

    foreach ($n in $all) {
        if ($n.y -lt ($tbBottom - 2) -or $n.y -ge ($win.y + $win.h - 2)) { continue }
        if ($activityBars.Count -gt 0 -and ($n.x + $n.w) -le ($bodyLeft + 2)) { continue }
        if ($n.role -ceq 'ControlType.ToolBar' -and $n.name -ceq 'Activity Bar') { continue }
        if ($n.role -cin @('ControlType.Window', 'ControlType.Pane', 'ControlType.Group', 'ControlType.Custom')) { continue }
        if ($n.role -cin @('ControlType.Text', 'ControlType.Header') -and $n.name -cin $HeadingNames) {
            $headings.Add($n)
        } elseif ($n.role -ceq 'ControlType.Edit') {
            $fields.Add($n)
            $controls.Add($n)
        } else {
            $controls.Add($n)
            if ($n.name -cin $OtherNames) { $otherBoxes.Add($n) }
        }
    }

    return @{
        window = $win
        scale = $scale
        title_bar_bottom = $tbBottom
        body_left = $bodyLeft
        headings = $headings.ToArray()
        fields = $fields.ToArray()
        controls = $controls.ToArray()
        other_text_boxes = $otherBoxes.ToArray()
    }
}

function Wait-UiSnapshot([string[]]$HeadingNames, [string[]]$OtherNames) {
    Wait-Observation "UIA tour headings ($($HeadingNames -join ', '))" {
        $s = Get-UiSnapshot $HeadingNames $OtherNames
        # UIA exposes both Headline and SectionHeader as text. The first
        # two expected names are the card title and its first section.
        $names = @($s.headings | ForEach-Object { $_.name })
        if ($HeadingNames[0] -cin $names -and $HeadingNames[1] -cin $names) { $s }
    } 8
}

function Close-UiAllWindows {
    if (-not $script:app) { return }
    try {
        $script:app.Refresh()
        if ($script:app.HasExited) { return }
        foreach ($h in [DesktopInput]::TopLevelWindowsOfClass([uint32]$script:app.Id, 'Zed::Window')) {
            [UiDesignNative]::CloseWindow($h)
        }
        if (-not $script:app.WaitForExit(10000)) {
            $script:app.Kill()
            [void]$script:app.WaitForExit(5000)
        }
    } catch {
        Driver-Log "Close-UiAllWindows warning: $_"
    }
}

function Clear-UiTourEnv {
    foreach ($v in @('CONTEXT_MENU_TOUR', 'FORM_CONTROLS_TOUR', 'APP_MENU_BAR_TOUR', 'TEXT_AREA_TOUR')) {
        Remove-Item -LiteralPath "Env:$v" -ErrorAction SilentlyContinue
    }
}

function Test-UiTour([string]$TourVar, [string]$TourSlug, [string]$InitSpan, [string[]]$HeadingNames, [string[]]$OtherNames) {
    $homePath = Join-Path $caseDir home
    try {
        Clear-UiTourEnv
        Invoke-UiCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
        Start-Yard $TourVar '1'
        Trace $InitSpan
        Trace theme-apply --field mode=dark --message applied

        # 1. Wide window in One Dark.
        Set-UiWindowClientSize 1000 820
        Park-UiPointer
        Start-Sleep -Milliseconds 250
        $snap = Wait-UiSnapshot $HeadingNames $OtherNames
        $origin = Capture-UiClient "$TourSlug-dark"
        $spec = @{
            tour = $TourSlug
            mode = 'dark'
            origin = @{ x = $origin.x; y = $origin.y }
            window = $snap.window
            scale = $snap.scale
            title_bar_bottom = $snap.title_bar_bottom
            body_left = $snap.body_left
            headings = $snap.headings
            fields = $snap.fields
            controls = $snap.controls
            other_text_boxes = $snap.other_text_boxes
        } | ConvertTo-Json -Depth 6 -Compress
        Invoke-UiCheck check-card (Join-Path $caseDir "$TourSlug-dark.png") $spec

        # 2. Switch to One Light via settings.json in fresh YARD_HOME.
        Invoke-UiCheck write-settings $homePath '{"theme":{"mode":"light"}}'
        Trace theme-apply --field mode=light --message applied
        Start-Sleep -Milliseconds 300
        $snap = Wait-UiSnapshot $HeadingNames $OtherNames
        $origin = Capture-UiClient "$TourSlug-light"
        $spec = @{
            tour = $TourSlug
            mode = 'light'
            origin = @{ x = $origin.x; y = $origin.y }
            window = $snap.window
            scale = $snap.scale
            title_bar_bottom = $snap.title_bar_bottom
            body_left = $snap.body_left
            headings = $snap.headings
            fields = $snap.fields
            controls = $snap.controls
            other_text_boxes = $snap.other_text_boxes
        } | ConvertTo-Json -Depth 6 -Compress
        Invoke-UiCheck check-card (Join-Path $caseDir "$TourSlug-light.png") $spec

        # 3. Narrow 360px window: nothing passes the card's right edge.
        Set-UiWindowClientSize 360 640
        Park-UiPointer
        Start-Sleep -Milliseconds 250
        $snap = Wait-UiSnapshot $HeadingNames $OtherNames
        $origin = Capture-UiClient "$TourSlug-narrow"
        $narrowSpec = @{
            origin = @{ x = $origin.x; y = $origin.y }
            window = $snap.window
            scale = $snap.scale
            title_bar_bottom = $snap.title_bar_bottom
            body_left = $snap.body_left
            headings = $snap.headings
            controls = $snap.controls
        } | ConvertTo-Json -Depth 6 -Compress
        Invoke-UiCheck check-narrow (Join-Path $caseDir "$TourSlug-narrow.png") $narrowSpec

        Close-UiAllWindows
    } finally {
        Clear-UiTourEnv
    }
}

function Test-UiDevInspector {
    try {
        Clear-UiTourEnv
        Invoke-UiCheck write-settings (Join-Path $caseDir home) '{"language":{"locale":"en"}}'
        Start-Yard 'CONTEXT_MENU_TOUR' '1'
        Trace context-menu-tour-init
        Read-Card inspector-before @('Context menu') -Phrase
        Invoke-UiCheck check-inspector $caseDir before
        foreach ($count in 1, 2) {
            try {
                Focus-Window $script:yardHandle
                [Windows.Forms.SendKeys]::SendWait('^%i')
            } catch {
                throw [DesktopInputUnavailableException]::new("Windows could not send Ctrl+Alt+I to the YARD window. $_")
            }
            Trace inspector-toggle --message 'inspector toggled' --minimum $count
            if ($count -eq 1) {
                Read-Card inspector-open @('Element inspector') -Phrase
                Invoke-UiCheck check-inspector $caseDir open
            } else {
                # The toggle is logged before the next frame is drawn.
                Start-Sleep -Milliseconds 300
                Read-Card inspector-closed @('Context menu') -Phrase
                Invoke-UiCheck check-inspector $caseDir closed
            }
        }
        Close-UiAllWindows
    } finally {
        Clear-UiTourEnv
    }
}

function Find-UiCloseButton {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen) { continue }
            if ($c.Name -ceq 'Close' -and $c.ControlType.ProgrammaticName -ceq 'ControlType.Button') {
                return $el
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    return $null
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        switch ($Name) {
            ui-context-menu {
                Test-UiTour 'CONTEXT_MENU_TOUR' 'context-menu' 'context-menu-tour-init' `
                    @('Context menu', 'File actions', 'Text menu fixtures') @('File actions', 'Actions', 'Preview')
            }
            ui-form-controls {
                Test-UiTour 'FORM_CONTROLS_TOUR' 'form-controls' 'form-controls-tour-init' `
                    @('Form controls', 'Choices', 'Text fields', 'Numbers and sliders', 'State fixtures') @('Wrap lines', 'Toggle required error', 'Light', 'Dark')
            }
            ui-app-menu-bar {
                Test-UiTour 'APP_MENU_BAR_TOUR' 'app-menu-bar' 'app-menu-bar-tour-init' `
                    @('App menu bar', 'Edit and language fixtures', 'Sample commands') @('Switch to Vietnamese')
            }
            ui-spot-check {
                Test-UiTour 'TEXT_AREA_TOUR' 'text-area' 'text-area-tour-init' `
                    @('Text area', 'Notes', 'Read-only sample') @('Clear')
            }
            ui-dev-inspector { Test-UiDevInspector }
            ui-windows-close-hover {
                $homePath = Join-Path $caseDir home
                try {
                    Clear-UiTourEnv
                    Invoke-UiCheck write-settings $homePath '{"theme":{"mode":"light"}}'
                    Start-Yard 'APP_MENU_BAR_TOUR' '1'
                    Trace app-menu-bar-tour-init
                    Trace theme-apply --field mode=light --message applied
                    Set-UiWindowClientSize 960 640

                    foreach ($mode in @('light', 'dark')) {
                        if ($mode -eq 'dark') {
                            Park-UiPointer
                            Invoke-UiCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
                            Trace theme-apply --field mode=dark --message applied
                            Start-Sleep -Milliseconds 300
                        }
                        $closeBtn = Wait-Observation 'UIA Close caption button' { Find-UiCloseButton } 8
                        $cb = $closeBtn.Current.BoundingRectangle
                        $btnRect = @{ x = [int]$cb.X; y = [int]$cb.Y; w = [int]$cb.Width; h = [int]$cb.Height }

                        Park-UiPointer
                        Start-Sleep -Milliseconds 200
                        $originRest = Capture-UiClient "close-rest-$mode"

                        [void][UiDesignNative]::SetCursorPos([int]($cb.X + $cb.Width / 2), [int]($cb.Y + $cb.Height / 2))
                        [System.Windows.Forms.Application]::DoEvents()
                        Start-Sleep -Milliseconds 220
                        $originHover = Capture-UiClient "close-hover-$mode"
                        Park-UiPointer

                        $spec = @{
                            mode = $mode
                            origin = @{ x = $originHover.x; y = $originHover.y }
                            button = $btnRect
                        } | ConvertTo-Json -Depth 5 -Compress
                        Invoke-UiCheck close-hover (Join-Path $caseDir "close-rest-$mode.png") (Join-Path $caseDir "close-hover-$mode.png") $spec
                    }

                    Close-UiAllWindows
                } finally {
                    Clear-UiTourEnv
                }
            }
            default {
                throw "Unknown ui-design-rules case '$Name'"
            }
        }
    })
}
