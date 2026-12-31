. (Join-Path $PSScriptRoot '../settings-page/common.ps1')
$kbnavChecks = Join-Path $PSScriptRoot checks.py

if (-not ('KbNavInput' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Threading;

public static class KbNavInput {
    const uint INPUT_KEYBOARD = 1;
    const uint KEYEVENTF_EXTENDEDKEY = 0x0001;
    const uint KEYEVENTF_KEYUP = 0x0002;
    const uint KEYEVENTF_UNICODE = 0x0004;

    [DllImport("user32.dll", SetLastError = true)]
    static extern uint SendInput(uint count, Input[] inputs, int size);
    [DllImport("user32.dll")]
    static extern uint MapVirtualKeyW(uint code, uint mapType);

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

    public static void TypeText(string text) {
        foreach (char ch in text) {
            var arr = new Input[] {
                new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = (ushort)ch, dwFlags = KEYEVENTF_UNICODE } } },
                new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = (ushort)ch, dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP } } },
            };
            if (SendInput(2, arr, Marshal.SizeOf(typeof(Input))) != 2)
                throw new System.ComponentModel.Win32Exception();
            Thread.Sleep(25);
        }
    }
}
'@
}

$kbnavVk = @{
    Tab = 0x09; Return = 0x0D; Escape = 0x1B; Space = 0x20
    End = 0x23; Home = 0x24; Left = 0x25; Up = 0x26; Right = 0x27; Down = 0x28
    F6 = 0x75; P = 0x50; Comma = 0xBC; Shift = 0x10; Ctrl = 0x11
}

function Send-KbNavKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$kbnavVk[$_] })
    [KbNavInput]::SendChord($mods, [UInt16]$kbnavVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-KbNavCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $kbnavChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Get-KbNavFocus {
    $element = [System.Windows.Automation.AutomationElement]::FocusedElement
    if (-not $element) { return $null }
    $current = $element.Current
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $inside = $false
    for ($node = $element; $node; $node = $walker.GetParent($node)) {
        if ($node.Current.NativeWindowHandle -eq $script:yardHandle.ToInt64()) {
            $inside = $true
            break
        }
    }
    if (-not $inside) { return $null }
    $rect = $current.BoundingRectangle
    [pscustomobject]@{
        Identity = ($element.GetRuntimeId() -join '.')
        Name = $current.Name
        ControlType = $current.ControlType.ProgrammaticName
        Bounds = $rect
        Element = $element
    }
}

function Wait-KbNavFocus([string]$Name = '', [string]$ControlType = '', [string]$Identity = '', [string]$NotIdentity = '') {
    try {
        Wait-Observation "UIA focus (name='$Name' type='$ControlType' id='$Identity')" {
            $f = Get-KbNavFocus
            if (-not $f -or -not $f.Identity) { return }
            if ($Name -and $f.Name -cne $Name) { return }
            if ($ControlType -and $f.ControlType -cne $ControlType) { return }
            if ($Identity -and $f.Identity -cne $Identity) { return }
            if ($NotIdentity -and $f.Identity -ceq $NotIdentity) { return }
            $f
        } 6
    } catch {
        $failure = $_
        try {
            $raw = [System.Windows.Automation.AutomationElement]::FocusedElement
            if ($raw) {
                $rc = $raw.Current
                Driver-Log "FocusedElement on timeout: name='$($rc.Name)' type='$($rc.ControlType.ProgrammaticName)' pid=$($rc.ProcessId) id='$($raw.GetRuntimeId() -join '.')'"
            } else {
                Driver-Log 'FocusedElement on timeout: <null>'
            }
        } catch { Driver-Log "Could not read FocusedElement on timeout: $_" }
        try {
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            Write-UiaTree $script:yardWindow 'kbnav-timeout-uia.csv' -Raw
        } catch { Driver-Log "Could not dump UIA tree on timeout: $_" }
        throw $failure
    }
}

function Capture-KbNavRect([string]$Image, $Bounds, [int]$Pad = 6) {
    if ($Bounds.IsEmpty) { throw "Cannot capture empty bounds for $Image" }
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $rect = [Drawing.Rectangle]::FromLTRB(
        [int]$Bounds.Left - $Pad, [int]$Bounds.Top - $Pad,
        [int]$Bounds.Right + $Pad, [int]$Bounds.Bottom + $Pad
    )
    $crop = [Drawing.Rectangle]::Intersect($screen, $rect)
    if ($crop.Width -le 0 -or $crop.Height -le 0) { throw "Empty capture crop for $Image" }
    $bitmap = [Drawing.Bitmap]::new($crop.Width, $crop.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($crop.Location, [Drawing.Point]::Empty, $crop.Size)
        $bitmap.Save((Join-Path $caseDir "$Image.png"), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

function Close-KbNavClean {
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

function Run-KbNavCase([string]$Name) {
    $previousLifecycle = $env:YARD_LIFECYCLE
    $env:YARD_LIFECYCLE = "$previousLifecycle,yard_shell=trace,yard_ui=trace"
    try {
        switch ($Name) {
            kbnav-inactive {
                Start-Yard $feature.tour ''
                Start-Sleep -Milliseconds 400
                $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                if (Find-YardButton $script:yardWindow 'Tour input' -AnyControlType) {
                    throw 'Inactive keyboard_nav_tour exposed Tour input.'
                }
                Invoke-KbNavCheck trace inactive (Join-Path $caseDir home)
            }
            kbnav-controls {
                Start-Yard $feature.tour controls
                Trace keyboard-nav-tour-init --field mode=controls

                # Mouse click activates Button without drawing a focus ring.
                $button = Wait-Observation "UIA Button 'Button'" {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    Find-YardButton $script:yardWindow 'Button'
                } 6
                $beforeRect = $button.Current.BoundingRectangle
                Click-Yard 'Button' -Mouse
                Trace keyboard-nav-tour-activate --field control=Button --message activated --event-field detail=pressed
                Start-Sleep -Milliseconds 150
                Capture-KbNavRect 'button-click' $beforeRect
                Invoke-KbNavCheck ring (Join-Path $caseDir 'button-click.png') 'Button after mouse click' absent

                # S47: F6 lands on Toggle Left Side Bar; Tab visits page tab, Tours icon,
                # Cases tab, and enabled controls, skipping Disabled and wrapping back.
                Send-KbNavKey F6
                [void](Wait-KbNavFocus -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Keyboard navigation')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Tours' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'controls' -ControlType 'ControlType.TabItem')
                Send-KbNavKey Tab
                $fBtn = Wait-KbNavFocus -Name 'Button' -ControlType 'ControlType.Button'
                if ([Math]::Abs($fBtn.Bounds.Width - $beforeRect.Width) -gt 1 -or
                    [Math]::Abs($fBtn.Bounds.Height - $beforeRect.Height) -gt 1) {
                    throw "Button size changed on focus: before=$($beforeRect.Width)x$($beforeRect.Height) after=$($fBtn.Bounds.Width)x$($fBtn.Bounds.Height)"
                }
                Start-Sleep -Milliseconds 150
                Capture-KbNavRect 'button-tab' $fBtn.Bounds
                Invoke-KbNavCheck ring (Join-Path $caseDir 'button-tab.png') 'Button after Tab' present

                Send-KbNavKey Tab
                $fIcon = Wait-KbNavFocus -Name 'Add' -ControlType 'ControlType.Button'
                Start-Sleep -Milliseconds 150
                Capture-KbNavRect 'icon-tab' $fIcon.Bounds
                Invoke-KbNavCheck ring (Join-Path $caseDir 'icon-tab.png') 'Icon button Add after Tab' present

                Send-KbNavKey Tab
                $fSwitch = Wait-KbNavFocus -Name 'Preview'
                Send-KbNavKey Tab
                $fDrop = Wait-KbNavFocus -Name 'Choice'
                Send-KbNavKey Tab
                $fInput = Wait-KbNavFocus -Name 'Tour input'

                # Wrap skips Disabled and returns through Toggle Left Side Bar, Keyboard navigation,
                # Tours, and Cases tab to Button.
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Dismiss')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Keyboard navigation')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Tours' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'controls' -ControlType 'ControlType.TabItem')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Identity $fBtn.Identity)

                # Shift+Tab walks backwards in exact order.
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'controls' -ControlType 'ControlType.TabItem')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'Tours' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'Keyboard navigation')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'Dismiss')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Identity $fInput.Identity)
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Identity $fDrop.Identity)
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Identity $fSwitch.Identity)
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Identity $fIcon.Identity)
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Identity $fBtn.Identity)

                # Space/Enter activation on each control.
                Send-KbNavKey Space
                Trace keyboard-nav-tour-activate --field control=Button --message activated --minimum 2
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Identity $fIcon.Identity)
                Send-KbNavKey Return
                Trace keyboard-nav-tour-activate --field 'control=Icon button' --message activated --event-field detail=pressed
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Identity $fSwitch.Identity)
                Send-KbNavKey Space
                Trace keyboard-nav-tour-activate --field control=Switch --message activated --event-field detail=on
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Identity $fDrop.Identity)
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Identity $fInput.Identity)
                [KbNavInput]::TypeText('hello')
                [System.Windows.Forms.Application]::DoEvents()
                Send-KbNavKey Return
                Trace keyboard-nav-tour-activate --field 'control=Text input' --message activated --event-field detail=hello

                # Tab leaves text input without inserting a tab character.
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Dismiss')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Keyboard navigation')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Tours' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'controls' -ControlType 'ControlType.TabItem')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Identity $fBtn.Identity)
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'controls' -ControlType 'ControlType.TabItem')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'Tours' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'Keyboard navigation')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Name 'Dismiss')
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Identity $fInput.Identity)
                Send-KbNavKey Return
                Trace keyboard-nav-tour-activate --field 'control=Text input' --message activated --event-field detail=hello --minimum 2
                Invoke-KbNavCheck trace controls (Join-Path $caseDir home)
            }
            kbnav-dropdown {
                Start-Yard $feature.tour controls
                Trace keyboard-nav-tour-init --field mode=controls
                Send-KbNavKey F6
                [void](Wait-KbNavFocus -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Keyboard navigation')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Tours' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'controls' -ControlType 'ControlType.TabItem')
                foreach ($i in 1..4) { Send-KbNavKey Tab }
                $fDrop = Wait-KbNavFocus -Name 'Choice'
                Send-KbNavKey Space
                $null = Wait-Observation 'Dropdown menu opens' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    Find-YardButton $script:yardWindow 'Gamma' -AnyControlType
                } 6
                Start-Sleep -Milliseconds 150
                Send-KbNavKey Down
                Send-KbNavKey End
                Send-KbNavKey Home
                Send-KbNavKey End
                Send-KbNavKey Space
                Trace keyboard-nav-tour-activate --field control=Dropdown --message activated --event-field detail=Gamma
                $null = Wait-Observation 'Dropdown menu closes after Space' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    -not (Find-YardButton $script:yardWindow 'Beta' -AnyControlType)
                } 6

                Send-KbNavKey Space
                $null = Wait-Observation 'Dropdown menu reopens' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    Find-YardButton $script:yardWindow 'Beta' -AnyControlType
                } 6
                Start-Sleep -Milliseconds 150
                Send-KbNavKey Tab
                $null = Wait-Observation 'Dropdown menu closes after Tab' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    -not (Find-YardButton $script:yardWindow 'Beta' -AnyControlType)
                } 6
                $after = Wait-KbNavFocus -Identity $fDrop.Identity
                Start-Sleep -Milliseconds 150
                Capture-KbNavRect 'dropdown-after-tab' $after.Bounds
                Invoke-KbNavCheck ring (Join-Path $caseDir 'dropdown-after-tab.png') 'Dropdown trigger after Tab close' present
            }
            kbnav-modal {
                Start-Yard $feature.tour modal
                Trace keyboard-nav-tour-init --field mode=modal

                Send-KbNavKey F6
                [void](Wait-KbNavFocus -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Keyboard navigation')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Tours' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'modal' -ControlType 'ControlType.TabItem')
                Send-KbNavKey Tab
                $fOpen = Wait-KbNavFocus -Name 'Open modal with fields' -ControlType 'ControlType.Button'
                Send-KbNavKey Return
                $null = Wait-Observation 'Modal Done button visible' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    Find-YardButton $script:yardWindow 'Done'
                } 6
                Send-KbNavKey Tab
                $fFirst = Wait-KbNavFocus -Name 'First field'
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Second field')
                for ($fieldIndex = 3; $fieldIndex -le 20; $fieldIndex++) {
                    Send-KbNavKey Tab
                    [void](Wait-KbNavFocus -Name "Field $fieldIndex")
                }
                Send-KbNavKey Tab
                $fDone = Wait-KbNavFocus -Name 'Done' -ControlType 'ControlType.Button'
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Identity $fFirst.Identity)
                Send-KbNavKey Tab @('Shift')
                [void](Wait-KbNavFocus -Identity $fDone.Identity)

                Send-KbNavKey Escape
                Trace modal-hide --message 'focus restored'
                $restored = Wait-KbNavFocus -Identity $fOpen.Identity
                Start-Sleep -Milliseconds 150
                Capture-KbNavRect 'modal-launcher-restored' $restored.Bounds
                Invoke-KbNavCheck ring (Join-Path $caseDir 'modal-launcher-restored.png') 'Modal launcher after Escape' present

                Send-KbNavKey Tab
                $fEmptyOpen = Wait-KbNavFocus -Name 'Open modal without controls' -ControlType 'ControlType.Button'
                Send-KbNavKey Return
                $fEmptyModal = Wait-KbNavFocus -Name 'Modal without controls'
                Send-KbNavKey Tab
                Start-Sleep -Milliseconds 150
                $still = Get-KbNavFocus
                if (-not $still -or $still.Identity -cne $fEmptyModal.Identity) {
                    throw "Empty modal lost focus on Tab: before=$($fEmptyModal.Identity) after=$($still.Identity)"
                }
                Send-KbNavKey Escape
                Trace modal-hide --message 'focus restored' --minimum 2
                [void](Wait-KbNavFocus -Identity $fEmptyOpen.Identity)
                Invoke-KbNavCheck trace modal (Join-Path $caseDir home)
            }
            kbnav-palette-and-settings {
                Start-Yard $feature.tour controls
                Send-KbNavKey P @('Ctrl', 'Shift')
                $query = Wait-Observation 'palette Command query' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    Find-YardButton $script:yardWindow 'Command' -AnyControlType
                } 6
                # UIA focus is the highlighted active descendant; keyboard focus stays in the query.
                $fCmd = Wait-KbNavFocus -ControlType 'ControlType.ListItem'
                Send-KbNavKey Tab
                Start-Sleep -Milliseconds 150
                $afterTab = Get-KbNavFocus
                if (-not $afterTab -or $afterTab.Identity -cne $fCmd.Identity) {
                    throw "Palette Tab moved focus out of Command: $($afterTab.Name)"
                }
                Send-KbNavKey Tab @('Shift')
                Start-Sleep -Milliseconds 150
                $afterShift = Get-KbNavFocus
                if (-not $afterShift -or $afterShift.Identity -cne $fCmd.Identity) {
                    throw "Palette Shift+Tab moved focus out of Command: $($afterShift.Name)"
                }
                [KbNavInput]::TypeText('Close Page')
                [void](Wait-Observation 'palette typing still reaches Command query' {
                    $value = Get-Pattern $query ([System.Windows.Automation.ValuePattern]::Pattern)
                    $value -and $value.Current.Value -ceq 'Close Page'
                } 6)
                Send-KbNavKey Escape
                $null = Wait-Observation 'Command palette closes' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    -not (Find-YardButton $script:yardWindow 'Command' -AnyControlType)
                } 6

                Send-KbNavKey Comma @('Ctrl')
                Trace settings-editor-open --message opened
                Assert-SettingsPage
                $seen = [System.Collections.Generic.HashSet[string]]::new()
                for ($step = 1; $step -le 6; $step++) {
                    Send-KbNavKey Tab
                    Start-Sleep -Milliseconds 120
                    $f = Get-KbNavFocus
                    if ($f -and $f.Identity) {
                        [void]$seen.Add($f.Identity)
                        Driver-Log "Settings Tab ${step}: $($f.ControlType) '$($f.Name)' ($($f.Identity))"
                    }
                }
                if ($seen.Count -lt 3) {
                    throw "Expected Tab in Settings to visit at least 3 distinct controls, saw $($seen.Count)."
                }
                Capture settings-tab $script:yardWindow
            }
            kbnav-composites {
                Start-Yard $feature.tour composites
                Trace keyboard-nav-tour-init --field mode=composites

                # Toggle Left Side Bar -> page tab -> Tours icon -> Cases tab -> card Tab bar (Alpha).
                Send-KbNavKey F6
                [void](Wait-KbNavFocus -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Keyboard navigation')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Tours' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'composites' -ControlType 'ControlType.TabItem')
                Send-KbNavKey Tab
                $fAlpha = Wait-KbNavFocus -Name 'Alpha'
                Start-Sleep -Milliseconds 150
                Capture-KbNavRect 'tab-alpha' $fAlpha.Bounds
                Invoke-KbNavCheck ring (Join-Path $caseDir 'tab-alpha.png') 'Tab Alpha after Tab' present

                Send-KbNavKey Right
                [void](Wait-KbNavFocus -Name 'Beta')
                Send-KbNavKey Right
                [void](Wait-KbNavFocus -Name 'Gamma')
                Send-KbNavKey End
                [void](Wait-KbNavFocus -Name 'Gamma')
                Send-KbNavKey Home
                [void](Wait-KbNavFocus -Identity $fAlpha.Identity)

                # Tab leaves tab bar in one stop and lands on list Row 1.
                Send-KbNavKey Tab
                $r1 = Wait-KbNavFocus -ControlType 'ControlType.ListItem'
                Send-KbNavKey Up
                Start-Sleep -Milliseconds 120
                if ((Get-KbNavFocus).Identity -cne $r1.Identity) { throw 'List Up at Row 1 moved focus.' }
                Send-KbNavKey Down
                $r2 = Wait-KbNavFocus -ControlType 'ControlType.ListItem' -NotIdentity $r1.Identity
                Send-KbNavKey Down
                $r3 = Wait-KbNavFocus -ControlType 'ControlType.ListItem' -NotIdentity $r2.Identity
                Send-KbNavKey Return
                Trace keyboard-nav-tour-activate --field control=List --message activated --event-field 'detail=Row 3'
                Send-KbNavKey End
                $r5 = Wait-KbNavFocus -ControlType 'ControlType.ListItem' -NotIdentity $r3.Identity
                Send-KbNavKey Down
                Start-Sleep -Milliseconds 120
                if ((Get-KbNavFocus).Identity -cne $r5.Identity) { throw 'List Down at Row 5 moved focus.' }

                # Tab leaves list in one stop and lands on toolbar One.
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'One' -ControlType 'ControlType.Button')
                Send-KbNavKey Right
                [void](Wait-KbNavFocus -Name 'Two' -ControlType 'ControlType.Button')
                Send-KbNavKey Right
                [void](Wait-KbNavFocus -Name 'Three' -ControlType 'ControlType.Button')
                Send-KbNavKey Right
                Start-Sleep -Milliseconds 120
                [void](Wait-KbNavFocus -Name 'Three' -ControlType 'ControlType.Button')
                Send-KbNavKey Left
                [void](Wait-KbNavFocus -Name 'Two' -ControlType 'ControlType.Button')

                # Each toolbar button is its own Tab stop; arrows in Tour input stay in input.
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Three' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                $fInput = Wait-KbNavFocus -Name 'Tour input'
                [KbNavInput]::TypeText('abc')
                [System.Windows.Forms.Application]::DoEvents()
                Send-KbNavKey Left
                Send-KbNavKey Right
                Send-KbNavKey Home
                Send-KbNavKey End
                Start-Sleep -Milliseconds 120
                if ((Get-KbNavFocus).Identity -cne $fInput.Identity) { throw 'Arrows in Tour input moved focus.' }
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Dismiss')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Toggle Left Side Bar' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Keyboard navigation')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'Tours' -ControlType 'ControlType.Button')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Name 'composites' -ControlType 'ControlType.TabItem')
                Send-KbNavKey Tab
                [void](Wait-KbNavFocus -Identity $fAlpha.Identity)
                Invoke-KbNavCheck trace composites (Join-Path $caseDir home)
            }
        }
        Close-KbNavClean
    } finally {
        $env:YARD_LIFECYCLE = $previousLifecycle
    }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-KbNavCase $Name })
}
