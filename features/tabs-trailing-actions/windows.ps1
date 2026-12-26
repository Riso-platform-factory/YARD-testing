$tabActionsRoot = $PSScriptRoot
$tabActionsChecks = Join-Path $tabActionsRoot checks.py

if (-not ('TabActionsInput' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;

public static class TabActionsInput {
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
        var list = new List<Input>();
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
'@
}

$tabActionsVk = @{
    Tab = 0x09; Return = 0x0D; Escape = 0x1B; Space = 0x20
    W = 0x57; Shift = 0x10; Ctrl = 0x11
}

function Send-TabActionsKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$tabActionsVk[$_] })
    [TabActionsInput]::SendChord($mods, [UInt16]$tabActionsVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-TabActionsPython {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $tabActionsChecks @args 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    $text = (($output | ForEach-Object { "$_" }) -join "`n").Trim()
    if ($code -ne 0) { throw "tabs-trailing-actions check failed: $text" }
    return $text
}

function Read-TabActionsNode($Element, $Parent, $Rows) {
    $id = $Rows.Count
    $c = $Element.Current
    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $value = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    $textPattern = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
    $b = $c.BoundingRectangle
    $bounds = if (
        -not $b.IsEmpty -and
        -not [double]::IsNaN($b.X) -and -not [double]::IsInfinity($b.Width) -and
        $b.Width -gt 0 -and $b.Height -gt 0
    ) {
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
        value = $(if ($value) { $value.Current.Value } elseif ($textPattern) { $textPattern.DocumentRange.GetText(-1).Trim() } else { '' })
        bounds = $bounds
    })
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $child = $walker.GetFirstChild($Element)
    while ($child) {
        Read-TabActionsNode $child $id $Rows
        $child = $walker.GetNextSibling($child)
    }
}

function Write-TabActionsSnapshot([string]$Path) {
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $rows = [System.Collections.Generic.List[object]]::new()
    Read-TabActionsNode $window $null $rows
    ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 8 | Set-Content -Encoding UTF8 $Path
    return $rows.Count
}

function Capture-TabActions1x([string]$Name) {
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $area = $window.Current.BoundingRectangle
    $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
    $bounds = [Drawing.Rectangle]::Intersect($screen, $pixels)
    if ($bounds.Width -le 0 -or $bounds.Height -le 0) {
        throw "Empty screenshot rectangle for $Name"
    }
    $bitmap = [Drawing.Bitmap]::new($bounds.Width, $bounds.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($bounds.Location, [Drawing.Point]::Empty, $bounds.Size)
        $path = Join-Path $caseDir "$Name.png"
        $bitmap.Save($path, [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
    return @{ path = (Join-Path $caseDir "$Name.png"); x = $bounds.X; y = $bounds.Y; w = $bounds.Width; h = $bounds.Height }
}

function Assert-TabActions([string]$Phase, [string]$ShotName = '') {
    $path = Join-Path $caseDir "$Phase-uia.json"
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "tabs-trailing-actions $Phase" {
            [void](Write-TabActionsSnapshot $path)
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $tabActionsChecks tree $path $Phase 2>&1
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
    $shot = Capture-TabActions1x $(if ($ShotName) { $ShotName } else { $Phase })
    Driver-Log "UIA verified phase=$Phase ($($shot.w)x$($shot.h) at $($shot.x),$($shot.y))."
    return @{ path = $path; shot = $shot }
}

function Get-TabActionsNode([string]$Name, [string]$ControlType) {
    Wait-Observation "tabs-trailing-actions node '$Name' ($ControlType)" {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $matches = @(Get-RawUiaDescendants $window | Where-Object {
            $_.Current.Name -ceq $Name -and $_.Current.ControlType.ProgrammaticName -ceq $ControlType
        })
        if ($matches.Count -eq 1) { $matches[0] }
    }
}

function Click-TabActionsButton([string]$Name) {
    $node = Get-TabActionsNode $Name 'ControlType.Button'
    Focus-Window $script:yardHandle
    $b = $node.Current.BoundingRectangle
    if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0) {
        throw "Empty bounds for '$Name'"
    }
    $x = [int]($b.Left + $b.Width / 2)
    $y = [int]($b.Top + $b.Height / 2)
    [void](Assert-PointInWindowAndWorkArea $x $y $script:yardHandle $Name)
    [DesktopInput]::ClickWithSendInput($x, $y)
    [System.Windows.Forms.Application]::DoEvents()
    Driver-Log "Clicked button '$Name' at ($x, $y)."
}

function Focus-TabActionsTabA {
    Focus-Window $script:yardHandle
    for ($attempt = 0; $attempt -lt 16; $attempt++) {
        $tab = Get-TabActionsNode 'Tabs bar actions: a' 'ControlType.TabItem'
        if ($tab.Current.HasKeyboardFocus) {
            Driver-Log "Focused 'Tabs bar actions: a' via Tab."
            return
        }
        Send-TabActionsKey Tab
        Start-Sleep -Milliseconds 120
    }
    $tab = Get-TabActionsNode 'Tabs bar actions: a' 'ControlType.TabItem'
    if (-not $tab.Current.HasKeyboardFocus) {
        throw "Could not reach 'Tabs bar actions: a' with Tab"
    }
}

function Invoke-TabActionsNarrow([string]$WideJsonPath) {
    $plan = (Invoke-TabActionsPython narrow-target $WideJsonPath) | ConvertFrom-Json
    if ([DesktopInput]::IsZoomed($script:yardHandle)) {
        [void][DesktopInput]::ShowWindow($script:yardHandle, 9)
        Start-Sleep -Milliseconds 120
    }
    $outer = [DesktopInput]::GetWindowBounds($script:yardHandle)
    $client = [DesktopInput]::GetClientBounds($script:yardHandle)
    if (-not $outer -or -not $client) {
        throw 'Could not read YARD window bounds before narrowing'
    }
    $extraW = [Math]::Max(0, ($outer[2] - $outer[0]) - ($client[2] - $client[0]))
    $curH = $outer[3] - $outer[1]
    $targetOuterW = [int]$plan.target_w + $extraW
    if (-not [DesktopInput]::MoveWindow($script:yardHandle, $outer[0], $outer[1], $targetOuterW, $curH, $true)) {
        throw "MoveWindow to narrow width $targetOuterW failed"
    }
    Focus-Window $script:yardHandle
    $narrowPath = Join-Path $caseDir 'narrow-uia.json'
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "tabs-trailing-actions narrow layout (target_w=$($plan.target_w))" {
            [void](Write-TabActionsSnapshot $narrowPath)
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $tabActionsChecks narrow $WideJsonPath $narrowPath 2>&1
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
    $shot = Capture-TabActions1x narrow
    Driver-Log "UIA verified narrow layout target_w=$($plan.target_w) ($($shot.w)x$($shot.h))."
}

function Invoke-TabActionsDropStep([string]$TreeJsonPath, [int]$Step) {
    $plan = (Invoke-TabActionsPython drop-plan $TreeJsonPath $Step) | ConvertFrom-Json
    Driver-Log $plan.detail
    Focus-Window $script:yardHandle
    $fromX = [int]$plan.from_x
    $fromY = [int]$plan.from_y
    $toX = [int]$plan.to_x
    $toY = [int]$plan.to_y
    [void](Assert-PointInWindowAndWorkArea $fromX $fromY $script:yardHandle "drop step $Step start")
    [void](Assert-PointInWindowAndWorkArea $toX $toY $script:yardHandle "drop step $Step target")
    [DesktopInput]::Drag($fromX, $fromY, $toX, $toY)
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-TabActionsZoom {
    $initial = Assert-TabActions zoom-initial
    $point = (Invoke-TabActionsPython zoom-tab $initial.path) | ConvertFrom-Json
    Focus-Window $script:yardHandle
    [void](Assert-PointInWindowAndWorkArea $point.x $point.y $script:yardHandle 'Tab c')
    [DesktopInput]::ClickWithSendInput($point.x, $point.y)
    [void](Assert-TabActions zoom-selected)
    # Click in the body below c so Shift+Escape targets the leaf, not its tab bar.
    $window = $script:yardWindow.Current.BoundingRectangle
    $y = [int]($window.Top + $window.Height / 2)
    [void](Assert-PointInWindowAndWorkArea $point.x $y $script:yardHandle 'Card c')
    [DesktopInput]::ClickWithSendInput($point.x, $y)
    Send-TabActionsKey Escape @('Shift')
    [void](Assert-TabActions zoom-card)
    $button = Get-TabActionsNode 'Zoom Out' 'ControlType.Button'
    $invoke = Get-Pattern $button ([System.Windows.Automation.InvokePattern]::Pattern)
    if (-not $invoke) { throw 'Zoom Out lacks InvokePattern' }
    $invoke.Invoke()
    [void](Assert-TabActions zoom-restored)
}

function Set-TabActionsLocale([string]$Locale) {
    & python -X utf8 (Join-Path $tabActionsRoot '../i18n/checks.py') seed (Join-Path $caseDir home) $Locale
    if ($LASTEXITCODE -ne 0) { throw "Locale fixture failed for '$Locale'" }
}

function Close-TabActionsClean {
    if (-not $script:app) { return }
    Send-TabActionsKey W @('Ctrl', 'Shift')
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
        $slug = $Name.Substring('tab-actions-'.Length)
        Set-TabActionsLocale en
        $tourValue = if ($slug -eq 'zoom') { 'zoom' } else { 'tab-actions' }
        Start-Yard $feature.tour $tourValue
        switch ($Name) {
            tab-actions-zoom { Invoke-TabActionsZoom }
            tab-actions-layout {
                [void](Assert-TabActions layout)
            }
            tab-actions-count {
                [void](Assert-TabActions layout before-count)
                Click-TabActionsButton 'Count'
                [void](Assert-TabActions count-1)
                Click-TabActionsButton 'Count'
                [void](Assert-TabActions count-2)
            }
            tab-actions-popup {
                $before = Assert-TabActions layout before-popup
                Click-TabActionsButton 'Options'
                $after = Assert-TabActions popup-open
                $pixelOut = Invoke-TabActionsPython popup-pixels $before.shot.path $after.shot.path $after.path $after.shot.x $after.shot.y
                Driver-Log $pixelOut
                Click-TabActionsButton 'Hide Count'
                [void](Assert-TabActions popup-hidden)
                Send-TabActionsKey Escape
                [void](Assert-TabActions popup-closed)
            }
            tab-actions-keys {
                [void](Assert-TabActions layout before-keys)
                Focus-TabActionsTabA
                [void](Assert-TabActions keys-tab-focused)
                Send-TabActionsKey Tab
                [void](Assert-TabActions keys-count-focused)
                Send-TabActionsKey Return
                [void](Assert-TabActions keys-count-1)
                Send-TabActionsKey Tab
                [void](Assert-TabActions keys-options-focused)
                Send-TabActionsKey Space
                [void](Assert-TabActions keys-popup-open)
            }
            tab-actions-narrow {
                $wide = Assert-TabActions layout wide
                Invoke-TabActionsNarrow $wide.path
            }
            tab-actions-drop {
                $initial = Assert-TabActions layout before-drop
                Invoke-TabActionsDropStep $initial.path 1
                $after1 = Assert-TabActions drop-1
                Invoke-TabActionsDropStep $after1.path 2
                [void](Assert-TabActions drop-2)
            }
            default {
                throw "Unknown tabs-trailing-actions case '$Name'"
            }
        }
        Close-TabActionsClean
        $traceOut = Invoke-TabActionsPython trace $caseDir $slug
        Driver-Log $traceOut
    })
}
