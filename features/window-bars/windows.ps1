$wbChecks = Join-Path $PSScriptRoot checks.py

if (-not ('WbNative' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading;

public static class WbNative {
    const uint INPUT_KEYBOARD = 1;
    const uint KEYEVENTF_EXTENDEDKEY = 0x0001;
    const uint KEYEVENTF_KEYUP = 0x0002;

    [StructLayout(LayoutKind.Sequential)]
    struct MouseInput { public int dx, dy; public uint mouseData, dwFlags, time; public UIntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Sequential)]
    struct KeybdInput { public ushort wVk, wScan; public uint dwFlags, time; public UIntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Sequential)]
    struct HardwareInput { public uint uMsg; public ushort wParamL, wParamH; }
    [StructLayout(LayoutKind.Explicit)]
    struct InputUnion {
        [FieldOffset(0)] public MouseInput mi;
        [FieldOffset(0)] public KeybdInput ki;
        [FieldOffset(0)] public HardwareInput hi;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct Input { public uint type; public InputUnion u; }

    [DllImport("user32.dll", SetLastError = true)]
    static extern uint SendInput(uint count, Input[] inputs, int size);
    [DllImport("user32.dll")]
    static extern uint MapVirtualKeyW(uint code, uint mapType);
    [DllImport("user32.dll")]
    public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool MoveWindow(IntPtr hWnd, int x, int y, int width, int height, bool repaint);

    static bool IsExtended(ushort vk) {
        return vk == 0x21 || vk == 0x22 || vk == 0x23 || vk == 0x24 ||
               vk == 0x25 || vk == 0x26 || vk == 0x27 || vk == 0x28 ||
               vk == 0x2D || vk == 0x2E;
    }

    static Input KeyEvent(ushort vk, bool up) {
        uint flags = (IsExtended(vk) ? KEYEVENTF_EXTENDEDKEY : 0u) | (up ? KEYEVENTF_KEYUP : 0u);
        return new Input {
            type = INPUT_KEYBOARD,
            u = new InputUnion {
                ki = new KeybdInput {
                    wVk = vk,
                    wScan = (ushort)MapVirtualKeyW(vk, 0),
                    dwFlags = flags,
                }
            }
        };
    }

    public static void SendChord(ushort[] modifiers, ushort vk) {
        var list = new System.Collections.Generic.List<Input>();
        foreach (ushort m in modifiers) list.Add(KeyEvent(m, false));
        list.Add(KeyEvent(vk, false));
        list.Add(KeyEvent(vk, true));
        for (int i = modifiers.Length - 1; i >= 0; i--) list.Add(KeyEvent(modifiers[i], true));
        var arr = list.ToArray();
        if (SendInput((uint)arr.Length, arr, Marshal.SizeOf(typeof(Input))) != arr.Length)
            throw new System.ComponentModel.Win32Exception();
        Thread.Sleep(50);
    }
}
'@ -ReferencedAssemblies System.Drawing
}

function DoubleClick-WbPoint([int]$X, [int]$Y) {
    [DesktopInput]::ClickWithSendInput($X, $Y)
    Start-Sleep -Milliseconds 60
    [DesktopInput]::ClickWithSendInput($X, $Y)
    Start-Sleep -Milliseconds 80
}

$wbVk = @{
    Return = 0x0D; Escape = 0x1B; Space = 0x20
    B = 0x42; P = 0x50; F6 = 0x75
    Shift = 0x10; Ctrl = 0x11; Alt = 0x12
}

function Send-WbKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$wbVk[$_] })
    [WbNative]::SendChord($mods, [UInt16]$wbVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-WbCheck {
    $ErrorActionPreference = 'Continue'
    $argv = @($args)
    for ($i = 0; $i -lt $argv.Count; $i++) {
        $s = [string]$argv[$i]
        if ($s.StartsWith('{') -or $s.StartsWith('[')) {
            $argv[$i] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($s))
        }
    }
    $output = & python $wbChecks @argv 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Get-WbRect($Bounds) {
    @{
        x = [int]$Bounds.X
        y = [int]$Bounds.Y
        w = [int]$Bounds.Width
        h = [int]$Bounds.Height
    }
}

function Find-WbNode([string]$Name = '', [string]$Prefix = '', [string]$ControlType = '', [string]$NotControlType = '') {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen) { continue }
            $ct = $c.ControlType.ProgrammaticName
            if ($Name -and $c.Name -cne $Name) { continue }
            if ($Prefix -and -not $c.Name.StartsWith($Prefix, [StringComparison]::Ordinal)) { continue }
            if ($ControlType -and $ct -cne $ControlType) { continue }
            if ($NotControlType -and $ct -ceq $NotControlType) { continue }
            return $el
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    return $null
}

function Wait-WbNode([string]$Name = '', [string]$Prefix = '', [string]$ControlType = '', [string]$NotControlType = '', [int]$Seconds = 8) {
    Wait-Observation "UIA node (name='$Name' prefix='$Prefix' type='$ControlType' notType='$NotControlType')" {
        Find-WbNode -Name $Name -Prefix $Prefix -ControlType $ControlType -NotControlType $NotControlType
    } $Seconds
}

function Wait-WbAbsent([string]$Name = '', [string]$Prefix = '', [string]$ControlType = '', [string]$NotControlType = '', [int]$Seconds = 8) {
    $null = Wait-Observation "absence of UIA node (name='$Name' prefix='$Prefix' type='$ControlType' notType='$NotControlType')" {
        $null -eq (Find-WbNode -Name $Name -Prefix $Prefix -ControlType $ControlType -NotControlType $NotControlType)
    } $Seconds
}

function Click-WbNode($Element) {
    Focus-Window $script:yardHandle
    $b = $Element.Current.BoundingRectangle
    if ($b.IsEmpty) { throw "Empty bounds for '$($Element.Current.Name)'" }
    [DesktopInput]::ClickWithSendInput([int]($b.X + $b.Width / 2), [int]($b.Y + $b.Height / 2))
    [System.Windows.Forms.Application]::DoEvents()
}

function Get-WbFocusIdentity {
    $el = [System.Windows.Automation.AutomationElement]::FocusedElement
    if (-not $el) { return $null }
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $inside = $false
    for ($node = $el; $node; $node = $walker.GetParent($node)) {
        if ($node.Current.NativeWindowHandle -eq $script:yardHandle.ToInt64()) {
            $inside = $true
            break
        }
    }
    if (-not $inside) { return $null }
    return ($el.GetRuntimeId() -join '.')
}

function Wait-WbFocusIdentity([string]$Identity) {
    $null = Wait-Observation "UIA focus identity '$Identity'" {
        (Get-WbFocusIdentity) -ceq $Identity
    } 6
}

function Capture-WbScreen([string]$Image) {
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $bitmap = [Drawing.Bitmap]::new($screen.Width, $screen.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($screen.Location, [Drawing.Point]::Empty, $screen.Size)
        $bitmap.Save((Join-Path $caseDir "$Image.png"), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
    return @{ x = $screen.X; y = $screen.Y }
}

function Fit-WbWindowToWorkArea {
    $wa = [System.Windows.Forms.Screen]::FromHandle($script:yardHandle).WorkingArea
    if (-not [WbNative]::MoveWindow($script:yardHandle, $wa.X, $wa.Y, $wa.Width, $wa.Height, $true)) {
        throw "MoveWindow to WorkingArea ($($wa.X),$($wa.Y) $($wa.Width)x$($wa.Height)) failed."
    }
    Start-Sleep -Milliseconds 300
    Focus-Window $script:yardHandle
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    Driver-Log "Fitted YARD window to WorkingArea ($($wa.X),$($wa.Y) $($wa.Width)x$($wa.Height))."
}

function Capture-WbPopupRegion([string]$Image, $WinRect, $ItemRect) {
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $ox = [int]$WinRect.x
    $oy = [Math]::Max([int]$WinRect.y, [int]$ItemRect.y - 260)
    $rw = 380
    $rh = [Math]::Max(40, [int]($ItemRect.y + $ItemRect.h - $oy))
    $rect = [Drawing.Rectangle]::Intersect($screen, [Drawing.Rectangle]::new($ox, $oy, $rw, $rh))
    $bitmap = [Drawing.Bitmap]::new($rect.Width, $rect.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($rect.Location, [Drawing.Point]::Empty, $rect.Size)
        $path = Join-Path $caseDir "$Image.png"
        $scaled = [Drawing.Bitmap]::new($bitmap, ($rect.Width * 2), ($rect.Height * 2))
        try { $scaled.Save($path, [Drawing.Imaging.ImageFormat]::Png) } finally { $scaled.Dispose() }
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
    return @{ path = (Join-Path $caseDir "$Image.png"); x = $rect.X; y = $rect.Y }
}

function Wait-WbPopupOcr([string]$Image, $WinRect, $ItemRect, [string]$Mode, [string]$Label, [int]$Seconds = 6) {
    $lastErr = ''
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $cap = Capture-WbPopupRegion $Image $WinRect $ItemRect
        $ErrorActionPreference = 'Continue'
        $output = & python $wbChecks popup-ocr $tesseract $cap.path $cap.x $cap.y 2 $Mode $Label 2>&1
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        $joined = ($output -join ' ')
        if ($code -eq 0) {
            if ($Mode -ceq 'find') { return ($joined | ConvertFrom-Json) }
            Driver-Log $joined
            return $true
        }
        $lastErr = $joined
        [System.Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 150
    } while ($timer.Elapsed.TotalSeconds -lt $Seconds)
    throw $lastErr
}

function Close-WbClean {
    if (-not $script:app) { return }
    if (-not $script:app.CloseMainWindow()) { throw 'Could not close YARD window cleanly.' }
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw "YARD did not exit cleanly (HasExited=$($script:app.HasExited))."
    }
    $script:app.Dispose()
    $script:app = $null
    $script:yardWindow = $null
    $script:yardHandle = [IntPtr]::Zero
}

function Run-WbCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    switch ($Name) {
        wb-off {
            Start-Yard $feature.tour ''
            Start-Sleep -Milliseconds 400
            # S47: yard dev mounts the Tours side bar and its Activity Bar/left toggle;
            # verify none of window_bars_tour's own bars, toggles, views, or items register.
            Wait-WbAbsent -Name 'Status Bar'
            Wait-WbAbsent -Name 'Toggle Right Side Bar'
            Wait-WbAbsent -Name 'Toggle Search'
            Wait-WbAbsent -Name 'Search' -ControlType 'ControlType.Button'
            Wait-WbAbsent -Name 'Tasks' -ControlType 'ControlType.Button'
            Wait-WbAbsent -Name 'Workspace' -ControlType 'ControlType.Button'
            Capture off $script:yardWindow
            Invoke-WbCheck trace off $homePath
        }

        wb-plain-sidebars {
            Start-Yard $feature.tour plain
            Trace window-bars-tour-register

            [void](Wait-WbNode -Name 'Activity Bar')
            $leftToggle = Wait-WbNode -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button'
            $rightToggle = Wait-WbNode -Name 'Toggle Right Side Bar' -ControlType 'ControlType.Button'
            [void](Wait-WbNode -Name 'Search' -ControlType 'ControlType.Button')
            [void](Wait-WbNode -Name 'Tasks' -ControlType 'ControlType.Button')
            Wait-WbAbsent -Name 'Search' -NotControlType 'ControlType.Button'
            Wait-WbAbsent -Name 'Explorer' -ControlType 'ControlType.Button'
            Wait-WbAbsent -Name 'Outline' -ControlType 'ControlType.Button'
            Capture plain-start $script:yardWindow

            # Left toggle opens left side bar on Search (#1).
            Click-WbNode $leftToggle
            Trace side-bar-show --field side_bar=left --field view=search --field open=True
            [void](Wait-WbNode -Name 'Search' -NotControlType 'ControlType.Button')

            # Right toggle opens right side bar on Explorer (#2) and exposes title bar view icons.
            Click-WbNode $rightToggle
            Trace side-bar-show --field side_bar=right --field view=explorer --field open=True
            [void](Wait-WbNode -Name 'Explorer' -NotControlType 'ControlType.Button')
            [void](Wait-WbNode -Name 'Explorer' -ControlType 'ControlType.Button')
            $outlineBtn = Wait-WbNode -Name 'Outline' -ControlType 'ControlType.Button'

            # Switch right side bar to Outline (#3), then close (#4).
            Click-WbNode $outlineBtn
            Trace side-bar-show --field side_bar=right --field view=outline --field open=True
            [void](Wait-WbNode -Name 'Outline' -NotControlType 'ControlType.Button')
            Click-WbNode (Wait-WbNode -Name 'Toggle Right Side Bar' -ControlType 'ControlType.Button')
            Trace side-bar-show --field side_bar=right --field open=False
            Wait-WbAbsent -Name 'Outline' -ControlType 'ControlType.Button'
            Wait-WbAbsent -Name 'Explorer' -ControlType 'ControlType.Button'

            # Activity Bar icons: switch to Tasks (#5), close (#6), reopen (#7).
            Click-WbNode (Wait-WbNode -Name 'Tasks' -ControlType 'ControlType.Button')
            Trace side-bar-show --field side_bar=left --field view=tasks --field open=True
            [void](Wait-WbNode -Name 'Tasks' -NotControlType 'ControlType.Button')
            Click-WbNode (Wait-WbNode -Name 'Tasks' -ControlType 'ControlType.Button')
            Trace side-bar-show --field side_bar=left --field open=False
            Wait-WbAbsent -Name 'Tasks' -NotControlType 'ControlType.Button'
            Click-WbNode (Wait-WbNode -Name 'Tasks' -ControlType 'ControlType.Button')
            Trace side-bar-show --field side_bar=left --field view=tasks --field open=True --minimum 2
            [void](Wait-WbNode -Name 'Tasks' -NotControlType 'ControlType.Button')

            # Keyboard toggles: Ctrl+B (#8, #9) and Ctrl+Alt+B (#10, #11).
            Send-WbKey B @('Ctrl')
            Trace side-bar-show --field side_bar=left --field open=False --minimum 2
            Send-WbKey B @('Ctrl')
            Trace side-bar-show --field side_bar=left --field open=True --minimum 4
            Send-WbKey B @('Ctrl', 'Alt')
            Trace side-bar-show --field side_bar=right --field open=True --minimum 3
            Send-WbKey B @('Ctrl', 'Alt')
            Trace side-bar-show --field side_bar=right --field open=False --minimum 2

            # Sash resize, double-click reset, and snap-close below 10rem.
            $leftBar = Wait-WbNode -Name 'Tasks' -NotControlType 'ControlType.Button'
            $b0 = $leftBar.Current.BoundingRectangle
            $initialW = [int]$b0.Width
            $sashX = [int]($b0.X + $b0.Width)
            $sashY = [int]($b0.Y + $b0.Height / 2)
            [DesktopInput]::Drag($sashX, $sashY, ($sashX + 70), $sashY)
            Start-Sleep -Milliseconds 250
            $leftBar = Wait-WbNode -Name 'Tasks' -NotControlType 'ControlType.Button'
            $b1 = $leftBar.Current.BoundingRectangle
            $resizedW = [int]$b1.Width
            Driver-Log "Sash drag width: initial=$initialW resized=$resizedW"
            if ($resizedW -lt ($initialW + 35)) {
                throw "Expected sash drag to widen left side bar: initial=$initialW resized=$resizedW"
            }

            $sashX = [int]($b1.X + $b1.Width)
            DoubleClick-WbPoint $sashX $sashY
            Start-Sleep -Milliseconds 250
            $leftBar = Wait-WbNode -Name 'Tasks' -NotControlType 'ControlType.Button'
            $b2 = $leftBar.Current.BoundingRectangle
            $resetW = [int]$b2.Width
            Driver-Log "Sash double-click reset width: $resetW (initial=$initialW)"
            if ([Math]::Abs($resetW - $initialW) -gt 8) {
                throw "Expected sash double-click to reset near $initialW, got $resetW"
            }
            Invoke-WbCheck trace count-side-bar-show $homePath 11

            $sashX = [int]($b2.X + $b2.Width)
            $snapX = [int]($b2.X + 40)
            [DesktopInput]::Drag($sashX, $sashY, $snapX, $sashY)
            Trace side-bar-show --field side_bar=left --field open=False --minimum 3
            Wait-WbAbsent -Name 'Tasks' -NotControlType 'ControlType.Button'
            Capture plain-after-sash $script:yardWindow
        }

        wb-joined {
            Start-Yard $feature.tour joined
            Trace window-bars-tour-register
            Click-WbNode (Wait-WbNode -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
            Trace side-bar-show --field side_bar=left --field open=True
            Click-WbNode (Wait-WbNode -Name 'Toggle Right Side Bar' -ControlType 'ControlType.Button')
            Trace side-bar-show --field side_bar=right --field open=True
            Start-Sleep -Milliseconds 300

            $tb = Wait-WbNode -Name 'Title Bar'
            $sb = Wait-WbNode -Name 'Status Bar'
            $lb = Wait-WbNode -Name 'Search' -NotControlType 'ControlType.Button'
            $rb = Wait-WbNode -Name 'Explorer' -NotControlType 'ControlType.Button'
            Wait-WbAbsent -Name 'Pages' -ControlType 'ControlType.Tab'
            $midItem = Wait-WbNode -Name 'Title Bar · Middle'
            $origin = Capture-WbScreen joined-open
            $spec = @{
                origin = $origin
                title_bar = (Get-WbRect $tb.Current.BoundingRectangle)
                title_middle_item = (Get-WbRect $midItem.Current.BoundingRectangle)
                status_bar = (Get-WbRect $sb.Current.BoundingRectangle)
                left_side_bar = (Get-WbRect $lb.Current.BoundingRectangle)
                right_side_bar = (Get-WbRect $rb.Current.BoundingRectangle)
            } | ConvertTo-Json -Compress -Depth 4
            Invoke-WbCheck joined (Join-Path $caseDir 'joined-open.png') open $spec

            $sampleLeftX = [int]$lb.Current.BoundingRectangle.X + 12
            Click-WbNode (Wait-WbNode -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
            Trace side-bar-show --field side_bar=left --field open=False
            Start-Sleep -Milliseconds 300
            Wait-WbAbsent -Name 'Pages' -ControlType 'ControlType.Tab'
            $midItem = Wait-WbNode -Name 'Title Bar · Middle'
            $rb = Wait-WbNode -Name 'Explorer' -NotControlType 'ControlType.Button'
            $origin2 = Capture-WbScreen joined-left-closed
            $spec2 = @{
                origin = $origin2
                title_bar = (Get-WbRect $tb.Current.BoundingRectangle)
                title_middle_item = (Get-WbRect $midItem.Current.BoundingRectangle)
                right_side_bar = (Get-WbRect $rb.Current.BoundingRectangle)
                status_bar = (Get-WbRect $sb.Current.BoundingRectangle)
                sample_left_x = $sampleLeftX
            } | ConvertTo-Json -Compress -Depth 4
            Invoke-WbCheck joined (Join-Path $caseDir 'joined-left-closed.png') closed-left $spec2
        }

        wb-items-and-popups {
            Start-Yard $feature.tour plain
            Trace window-bars-tour-register
            # On 1024x768 Windows runners, default bounds extend behind the taskbar and hide the Status Bar.
            Fit-WbWindowToWorkArea

            [void](Wait-WbNode -Name 'Toggle Search')
            [void](Wait-WbNode -Name 'Title Bar · Middle')
            [void](Wait-WbNode -Name 'Focus Search')
            $statusLeft = Wait-WbNode -Name 'Status Bar · Left'
            [void](Wait-WbNode -Name 'Status Bar · Middle, a text that is too long for its place')
            Trace window-bars-tour-update --field seconds=1 --timeout 8
            $tick1 = Wait-WbNode -Prefix 'Status Bar · Right · ' -Seconds 6
            $tick1Name = $tick1.Current.Name
            Trace window-bars-tour-update --field seconds=2 --timeout 8
            $tick2 = Wait-WbNode -Prefix 'Status Bar · Right · ' -Seconds 6
            $tick2Name = $tick2.Current.Name
            Driver-Log "Ticking item observed: '$tick1Name' -> '$tick2Name'"

            # Open popup and check placement above item.
            # Check rendered row text and placement via cropped OCR.
            $statusLeft = Wait-WbNode -Name 'Status Bar · Left'
            $itemId = $statusLeft.GetRuntimeId() -join '.'
            $itemRect = Get-WbRect $statusLeft.Current.BoundingRectangle
            $winRect = Get-WbRect $script:yardWindow.Current.BoundingRectangle
            Click-WbNode $statusLeft
            Trace item-popup --field extension=window_bars_tour --field id=tour-status-left --field open=True --message opened
            $rowRect = Wait-WbPopupOcr popup-open-main $winRect $itemRect find 'main.rs'
            [void](Wait-WbPopupOcr popup-open-shell $winRect $itemRect find 'shell.rs')
            Capture popup-open $script:yardWindow
            $geom = @{
                item = $itemRect
                popup_row = @{ x = [int]$rowRect.x; y = [int]$rowRect.y; w = [int]$rowRect.w; h = [int]$rowRect.h }
                window = $winRect
            } | ConvertTo-Json -Compress -Depth 4
            Invoke-WbCheck popup-geometry $geom

            # Escape closes popup and returns focus to Status Bar · Left.
            Send-WbKey Escape
            Trace item-popup --field id=tour-status-left --field open=False --message closed --event-field reason=escape
            [void](Wait-WbPopupOcr popup-after-escape $winRect $itemRect absent 'main.rs')
            Wait-WbFocusIdentity $itemId

            # Keyboard activation (Return) reopens popup; F6 closes popup and focuses next region.
            Send-WbKey Return
            Trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 2
            # The first row has the keyboard focus ring; OCR the next row and verify focus via UIA.
            [void](Wait-WbPopupOcr popup-reopen-enter $winRect $itemRect find 'shell.rs')
            $firstRow = Wait-WbNode -Name 'main.rs' -ControlType 'ControlType.ListItem'
            Wait-WbFocusIdentity ($firstRow.GetRuntimeId() -join '.')
            Send-WbKey F6
            Trace item-popup --field id=tour-status-left --field open=False --message closed --minimum 2
            Trace window-focus-region --message 'region focused'
            [void](Wait-WbPopupOcr popup-after-f6 $winRect $itemRect absent 'main.rs')

            # Reopen and click row shell.rs.
            Click-WbNode (Wait-WbNode -Name 'Status Bar · Left')
            Trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 3
            $shellRect = Wait-WbPopupOcr popup-click-shell $winRect $itemRect find 'shell.rs'
            Focus-Window $script:yardHandle
            [DesktopInput]::ClickWithSendInput([int]($shellRect.x + $shellRect.w / 2), [int]($shellRect.y + $shellRect.h / 2))
            Trace window-bars-tour-choose --field row=shell.rs --message chosen
            Trace item-popup --field id=tour-status-left --field open=False --message closed --event-field 'reason=dismissed by its view'
            [void](Wait-WbPopupOcr popup-after-row $winRect $itemRect absent 'main.rs')
            Wait-WbFocusIdentity $itemId

            # Reopen and click outside in the body.
            Click-WbNode (Wait-WbNode -Name 'Status Bar · Left')
            Trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 4
            [void](Wait-WbPopupOcr popup-before-outside $winRect $itemRect find 'main.rs')
            [DesktopInput]::ClickWithSendInput([int]($winRect.x + $winRect.w / 2), [int]($winRect.y + $winRect.h / 2))
            Trace item-popup --field id=tour-status-left --field open=False --message closed --event-field 'reason=click outside'
            [void](Wait-WbPopupOcr popup-after-outside $winRect $itemRect absent 'main.rs')

            # Reopen and click item again to toggle closed.
            Click-WbNode (Wait-WbNode -Name 'Status Bar · Left')
            Trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 5
            [void](Wait-WbPopupOcr popup-before-toggle $winRect $itemRect find 'main.rs')
            Click-WbNode (Wait-WbNode -Name 'Status Bar · Left')
            Trace item-popup --field id=tour-status-left --field open=False --message closed --event-field 'reason=item clicked'
            [void](Wait-WbPopupOcr popup-after-toggle $winRect $itemRect absent 'main.rs')

            # Reopen and open Command Palette modal: closes popup with reason='modal opened'.
            Click-WbNode (Wait-WbNode -Name 'Status Bar · Left')
            Trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 6
            [void](Wait-WbPopupOcr popup-before-modal $winRect $itemRect find 'main.rs')
            Send-WbKey P @('Ctrl', 'Shift')
            Trace item-popup --field id=tour-status-left --field open=False --message closed --event-field 'reason=modal opened'
            [void](Wait-WbPopupOcr popup-after-modal $winRect $itemRect absent 'main.rs')
            Send-WbKey Escape
        }

        wb-page-and-remembered {
            Start-Yard $feature.tour plain
            Trace window-bars-tour-register
            Fit-WbWindowToWorkArea

            Click-WbNode (Wait-WbNode -Name 'Workspace' -ControlType 'ControlType.Button')
            Trace item-click --field extension=window_bars_tour --field id=tour-activity --message dispatching
            Trace page-open --field page=workspace --message opened
            Trace page-bars --field page=workspace --field status_bar=tabs

            [void](Wait-WbNode -Name 'a.rs')
            $tabB = Wait-WbNode -Name 'b.rs'
            $tabC = Wait-WbNode -Name 'c.rs'
            [void](Wait-WbNode -Name 'Close Workspace' -ControlType 'ControlType.Button')

            [void](Wait-WbNode -Name 'Workspace' -ControlType 'ControlType.TabItem')
            $statusMiddle = Wait-WbNode -Name 'Status Bar · Middle, a text that is too long for its place'
            $statusFirstTab = Wait-WbNode -Name 'a.rs' -ControlType 'ControlType.TabItem'
            if ($statusMiddle.Current.BoundingRectangle.X -ge $statusFirstTab.Current.BoundingRectangle.X) {
                throw 'Status Bar · Middle did not move before the claimed tabs'
            }
            Capture page-open $script:yardWindow

            # Select b.rs.
            Click-WbNode $tabB
            Trace window-bars-tour-select --field tab=b.rs --message selected
            [void](Wait-WbNode -Name 'Tab: b.rs')

            # Hover c.rs and click its close button.
            $cb = $tabC.Current.BoundingRectangle
            [WbNative]::SetCursorPos([int]($cb.X + $cb.Width / 2), [int]($cb.Y + $cb.Height / 2)) | Out-Null
            Start-Sleep -Milliseconds 150
            Click-WbNode (Wait-WbNode -Name 'Close c.rs')
            Trace window-bars-tour-close-tab --field tab=c.rs --message closed
            Wait-WbAbsent -Name 'c.rs'

            # Shift+Escape refused under an open page.
            Send-WbKey Escape @('Shift')
            Start-Sleep -Milliseconds 250
            Invoke-WbCheck trace zoom-refused $homePath

            # Open both side bars, quit cleanly, verify session.json, and restart.
            Send-WbKey B @('Ctrl')
            Trace side-bar-show --field side_bar=left --field open=True
            Send-WbKey B @('Ctrl', 'Alt')
            Trace side-bar-show --field side_bar=right --field open=True
            Start-Sleep -Milliseconds 200
            Close-WbClean
            Invoke-WbCheck trace session $homePath

            Start-Yard $feature.tour plain
            Wait-WbAbsent -Name 'Close Workspace' -ControlType 'ControlType.Button'
            Click-WbNode (Wait-WbNode -Name 'Workspace' -ControlType 'ControlType.Button')
            [void](Wait-WbNode -Name 'Close Workspace' -ControlType 'ControlType.Button')
            [void](Wait-WbNode -Name 'Search' -NotControlType 'ControlType.Button')
            [void](Wait-WbNode -Name 'Explorer' -NotControlType 'ControlType.Button')
            Capture page-remembered $script:yardWindow

            # Close Workspace and verify bar middles return and Pages strip disappears.
            Click-WbNode (Wait-WbNode -Name 'Close Workspace' -ControlType 'ControlType.Button')
            Trace page-close --field page=workspace --message closed
            Wait-WbAbsent -Name 'Close Workspace' -ControlType 'ControlType.Button'
            Wait-WbAbsent -Name 'a.rs'
            Wait-WbAbsent -Name 'Pages' -ControlType 'ControlType.Tab'
            [void](Wait-WbNode -Name 'Title Bar · Middle')
            [void](Wait-WbNode -Name 'Status Bar · Middle, a text that is too long for its place')
            Capture page-closed $script:yardWindow
        }

        wb-show-a-view {
            Start-Yard $feature.tour plain
            Trace window-bars-tour-register
            Fit-WbWindowToWorkArea

            # Toggle Search opens left side bar on Search.
            Click-WbNode (Wait-WbNode -Name 'Toggle Search')
            Trace view-show --field extension=window_bars_tour --field id=search --field by=toggle
            [void](Wait-WbNode -Name 'Search' -ControlType 'ControlType.Edit')

            # Clicking Toggle Search again closes left side bar.
            Click-WbNode (Wait-WbNode -Name 'Toggle Search')
            Trace view-show --field extension=window_bars_tour --field id=search --field by=toggle --minimum 2
            Wait-WbAbsent -Name 'Search' -ControlType 'ControlType.Edit'

            # With Tasks shown, Toggle Search switches to Search.
            Click-WbNode (Wait-WbNode -Name 'Tasks' -ControlType 'ControlType.Button')
            Trace side-bar-show --field side_bar=left --field view=tasks --field open=True
            [void](Wait-WbNode -Name 'Tasks' -NotControlType 'ControlType.Button')
            Click-WbNode (Wait-WbNode -Name 'Toggle Search')
            Trace view-show --field extension=window_bars_tour --field id=search --field by=toggle --minimum 3
            [void](Wait-WbNode -Name 'Search' -ControlType 'ControlType.Edit')
            Wait-WbAbsent -Name 'Tasks' -NotControlType 'ControlType.Button'

            # Close left side bar, then Focus Search opens it and focuses its field.
            Send-WbKey B @('Ctrl')
            Trace side-bar-show --field side_bar=left --field open=False
            Wait-WbAbsent -Name 'Search' -ControlType 'ControlType.Edit'
            Click-WbNode (Wait-WbNode -Name 'Focus Search')
            Trace view-show --field extension=window_bars_tour --field id=search --field by=focus
            $searchEl = Wait-Observation "focused UIA Edit 'Search'" {
                $el = Find-WbNode -Name 'Search' -ControlType 'ControlType.Edit'
                if ($el -and (Get-WbFocusIdentity) -ceq ($el.GetRuntimeId() -join '.')) { $el }
            } 6
            [System.Windows.Forms.SendKeys]::SendWait('yard-search-check')
            $null = Wait-Observation "UIA Search field text 'yard-search-check'" {
                $el = Find-WbNode -Name 'Search' -ControlType 'ControlType.Edit'
                if (-not $el) { return $false }
                $vp = Get-Pattern $el ([System.Windows.Automation.ValuePattern]::Pattern)
                if ($vp) { return ($vp.Current.Value -ceq 'yard-search-check') }
                $tp = Get-Pattern $el ([System.Windows.Automation.TextPattern]::Pattern)
                if ($tp) { return ($tp.DocumentRange.GetText(-1).TrimEnd("`r", "`n") -ceq 'yard-search-check') }
                return $false
            } 6
            Capture show-view-focused $script:yardWindow

            # Quit with Search open, verify session.json, and restart with same YARD_HOME.
            Close-WbClean
            Invoke-WbCheck trace search-session $homePath
            Start-Yard $feature.tour plain
            Trace window-bars-tour-register
            [void](Wait-WbNode -Name 'Search' -ControlType 'ControlType.Edit')
            Capture show-view-restored $script:yardWindow
        }
        wb-windows-caption-font {
            Invoke-WbCheck write-settings $homePath '{"language":{"locale":"en"},"theme":{"mode":"dark","ui_font_size":24}}'
            Start-Yard $feature.tour plain
            Trace window-bars-tour-register
            Trace theme-apply --field mode=dark --message applied
            $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
            if ($scale -le 0) { $scale = 1.0 }
            $buttons = Wait-Observation 'UIA window caption buttons' {
                $winEl = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                $wanted = @('Minimize', 'Maximize', 'Restore', 'Close')
                $byName = @{}
                foreach ($el in Get-RawUiaDescendants $winEl) {
                    try {
                        $c = $el.Current
                        if ($c.IsOffscreen) { continue }
                        $btnName = $c.Name
                        if ($wanted -ccontains $btnName -and -not $byName.ContainsKey($btnName) -and
                            $c.ControlType.ProgrammaticName -ceq 'ControlType.Button') {
                            $b = $c.BoundingRectangle
                            if (-not $b.IsEmpty -and $b.Width -gt 0 -and $b.Height -gt 0) {
                                $byName[$btnName] = @{ name = $btnName; x = [int]$b.X; y = [int]$b.Y; w = [int]$b.Width; h = [int]$b.Height }
                            }
                        }
                    } catch [System.Windows.Automation.ElementNotAvailableException] {}
                }
                if ($byName.ContainsKey('Close') -and $byName.Count -ge 3) {
                    @($wanted | Where-Object { $byName.ContainsKey($_) } | ForEach-Object { $byName[$_] })
                }
            } 8
            $closeBtn = $buttons | Where-Object { $_.name -ceq 'Close' } | Select-Object -First 1
            $client = [DesktopInput]::GetClientBounds($script:yardHandle)
            $titleBar = Wait-Observation 'UIA Title Bar height' {
                $winEl = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                foreach ($el in Get-RawUiaDescendants $winEl) {
                    try {
                        $c = $el.Current
                        if ($c.IsOffscreen) { continue }
                        if ($c.Name -ceq 'Title Bar' -and -not $c.BoundingRectangle.IsEmpty -and $c.BoundingRectangle.Height -gt 0) {
                            return @{ y = [int]$c.BoundingRectangle.Y; h = [int]$c.BoundingRectangle.Height }
                        }
                    } catch [System.Windows.Automation.ElementNotAvailableException] {}
                }
                return $null
            } 8
            $tbHeight = [int]$titleBar.h
            $parkX = [int]$client[0] + 20
            $parkY = [int]$client[3] - 20
            [void][WbNative]::SetCursorPos($parkX, $parkY)
            Start-Sleep -Milliseconds 200
            $restOrigin = Capture-WbScreen 'caption-rest'
            [void][WbNative]::SetCursorPos([int]($closeBtn.x + $closeBtn.w / 2), [int]($closeBtn.y + $closeBtn.h / 2))
            [System.Windows.Forms.Application]::DoEvents()
            Start-Sleep -Milliseconds 220
            $hoverOrigin = Capture-WbScreen 'caption-hover'
            [void][WbNative]::SetCursorPos($parkX, $parkY)
            $spec = @{
                scale = $scale
                title_bar_h = $tbHeight
                buttons = $buttons
                close_button = $closeBtn
                origin = @{ x = [int]$hoverOrigin.x; y = [int]$hoverOrigin.y }
            } | ConvertTo-Json -Depth 5 -Compress
            Invoke-WbCheck caption-font (Join-Path $caseDir 'caption-rest.png') (Join-Path $caseDir 'caption-hover.png') $spec
        }

        default { throw "Unknown window-bars case '$Name'" }
    }
    Close-WbClean
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-WbCase $Name })
}
