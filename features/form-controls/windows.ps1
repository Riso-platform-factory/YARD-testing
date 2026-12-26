$fcChecks = Join-Path $PSScriptRoot checks.py

if (-not ('FcInput' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Threading;

public static class FcInput {
    const uint INPUT_MOUSE = 0;
    const uint INPUT_KEYBOARD = 1;
    const uint KEYEVENTF_EXTENDEDKEY = 0x0001;
    const uint KEYEVENTF_KEYUP = 0x0002;
    const uint KEYEVENTF_UNICODE = 0x0004;
    const uint MOUSEEVENTF_WHEEL = 0x0800;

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
    static extern bool SetCursorPos(int x, int y);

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

    public static void TypeUnicode(string text) {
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

    public static void Wheel(int x, int y, int delta, int repeats) {
        if (!SetCursorPos(x, y)) throw new InvalidOperationException("SetCursorPos failed");
        Thread.Sleep(40);
        for (int i = 0; i < repeats; i++) {
            var arr = new Input[] {
                new Input {
                    type = INPUT_MOUSE,
                    u = new InputUnion {
                        mi = new MouseInput {
                            mouseData = unchecked((uint)delta),
                            dwFlags = MOUSEEVENTF_WHEEL,
                        }
                    }
                }
            };
            if (SendInput(1, arr, Marshal.SizeOf(typeof(Input))) != 1)
                throw new System.ComponentModel.Win32Exception();
            Thread.Sleep(35);
        }
    }
}
'@
}

if (-not ('FcNativeUia' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

// accesskit_windows 0.34.0 maps Node::description to UIA_FullDescriptionPropertyId (30159)
// and Node::placeholder to UIA_HelpTextPropertyId. PowerShell 5.1 managed UIA predates
// FullDescription, so read it through the system native UIA COM client.
public static class FcNativeUia {
    const int Name = 30005;
    const int Descendants = 4;
    public const int FullDescription = 30159;

    public static string GetFullDescription(IntPtr hwnd, string name) {
        var clsid = new Guid("ff48dba4-60ef-4201-aa87-54103eef594e");
        var client = (IAutomation)Activator.CreateInstance(Type.GetTypeFromCLSID(clsid));
        var window = client.ElementFromHandle(hwnd);
        var condition = client.CreatePropertyCondition(Name, name);
        var element = window.FindFirst(Descendants, condition);
        if (element == null) return "";
        var value = element.GetCurrentPropertyValue(FullDescription);
        return value as string ?? "";
    }

    [ComImport, Guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAutomation {
        void CompareElements();
        void CompareRuntimeIds();
        void GetRootElement();
        IElement ElementFromHandle(IntPtr hwnd);
        void ElementFromPoint();
        void GetFocusedElement();
        void GetRootElementBuildCache();
        void ElementFromHandleBuildCache();
        void ElementFromPointBuildCache();
        void GetFocusedElementBuildCache();
        void CreateTreeWalker();
        void GetControlViewWalker();
        void GetContentViewWalker();
        void GetRawViewWalker();
        void GetRawViewCondition();
        void GetControlViewCondition();
        void GetContentViewCondition();
        void CreateCacheRequest();
        void CreateTrueCondition();
        void CreateFalseCondition();
        ICondition CreatePropertyCondition(int id, [MarshalAs(UnmanagedType.Struct)] object value);
    }

    [ComImport, Guid("d22108aa-8ac5-49a5-837b-37bbb3d7591e"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IElement {
        void SetFocus();
        void GetRuntimeId();
        IElement FindFirst(int scope, ICondition condition);
        void FindAll();
        void FindFirstBuildCache();
        void FindAllBuildCache();
        void BuildUpdatedCache();
        [return: MarshalAs(UnmanagedType.Struct)]
        object GetCurrentPropertyValue(int id);
    }

    [ComImport, Guid("352ffba8-0973-437c-a61f-f64cafd81df9"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ICondition {}
}
'@
}

$fcVk = @{
    Tab = 0x09; Return = 0x0D; Escape = 0x1B; Space = 0x20
    PageUp = 0x21; PageDown = 0x22; End = 0x23; Home = 0x24
    Left = 0x25; Up = 0x26; Right = 0x27; Down = 0x28
    A = 0x41; C = 0x43; V = 0x56; X = 0x58
    Shift = 0x10; Ctrl = 0x11
}

function Send-FcKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$fcVk[$_] })
    [FcInput]::SendChord($mods, [UInt16]$fcVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Type-FcText([string]$Text) {
    Focus-Window $script:yardHandle
    [FcInput]::TypeUnicode($Text)
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-FcCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $fcChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Find-FcNode([string]$Name, [string]$ControlType = '', [object]$NearY = $null,
                     [string]$ParentName = '', [switch]$IncludeOffscreen) {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $found = [System.Collections.Generic.List[object]]::new()
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen -and -not $IncludeOffscreen) { continue }
            if ($c.Name -cne $Name) { continue }
            if ($ControlType -and $c.ControlType.ProgrammaticName -cne $ControlType) { continue }
            if ($ParentName) {
                $parent = [System.Windows.Automation.TreeWalker]::RawViewWalker.GetParent($el)
                if (-not $parent -or $parent.Current.Name -cne $ParentName) { continue }
            }
            $found.Add($el)
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    if ($found.Count -eq 0) { return $null }
    if ($null -ne $NearY) {
        return ($found | Sort-Object { [Math]::Abs($_.Current.BoundingRectangle.Y - [double]$NearY) } | Select-Object -First 1)
    }
    return $found[0]
}

function Wait-FcNode([string]$Name, [string]$ControlType = '', [object]$NearY = $null) {
    Wait-Observation "UIA node '$Name' ($ControlType)" { Find-FcNode $Name $ControlType $NearY } 8
}

function Ensure-FcVisible($Element) {
    Focus-Window $script:yardHandle
    for ($attempt = 0; $attempt -lt 24; $attempt++) {
        $b = $Element.Current.BoundingRectangle
        $window = $script:yardWindow.Current.BoundingRectangle
        $area = [Drawing.Rectangle]::Intersect([Windows.Forms.SystemInformation]::VirtualScreen,
            [Drawing.Rectangle]::FromLTRB([int]$window.Left, [int]$window.Top, [int]$window.Right, [int]$window.Bottom))
        if (-not $b.IsEmpty -and $b.Width -gt 0 -and $b.Height -gt 0 -and
            $b.Left -ge $area.Left -and $b.Right -le $area.Right -and
            $b.Top -ge ($area.Top + 45) -and $b.Bottom -le ($area.Bottom - 45)) { return }
        $delta = if ($b.Y -gt ($area.Top + $area.Height / 2)) { -120 } else { 120 }
        [FcInput]::Wheel(($area.Left + [Math]::Min(300, $area.Width / 3)), ($area.Top + $area.Height / 2), $delta, 2)
        Start-Sleep -Milliseconds 120
    }
    throw 'Target did not become visible inside YARD; refusing off-window input/crop.'
}

function Click-FcNode($Element, [switch]$RightPart) {
    Ensure-FcVisible $Element
    Focus-Window $script:yardHandle
    $b = $Element.Current.BoundingRectangle
    if ($b.IsEmpty) { throw "Empty bounds for '$($Element.Current.Name)'" }
    $x = if ($RightPart) { [int]($b.X + [Math]::Max($b.Width * 0.75, $b.Width - 12)) } else { [int]($b.X + $b.Width / 2) }
    $y = [int]($b.Y + $b.Height / 2)
    [DesktopInput]::ClickWithSendInput($x, $y)
    [System.Windows.Forms.Application]::DoEvents()
}

function Get-FcFocusName {
    $el = [System.Windows.Automation.AutomationElement]::FocusedElement
    if (-not $el) { return '' }
    return $el.Current.Name
}

function Wait-FcFocus([string]$Name) {
    $null = Wait-Observation "UIA focus '$Name'" { (Get-FcFocusName) -ceq $Name } 6
}

function Get-FcToggleState($Element) {
    $tp = Get-Pattern $Element ([System.Windows.Automation.TogglePattern]::Pattern)
    if (-not $tp) { throw "Element '$($Element.Current.Name)' lacks TogglePattern." }
    return $tp.Current.ToggleState.ToString()
}

function Wait-FcToggle([string]$Name, [string]$Expected) {
    $null = Wait-Observation "UIA ToggleState '$Name' == '$Expected'" {
        $el = Find-FcNode $Name
        if (-not $el) { return $false }
        (Get-FcToggleState $el) -ceq $Expected
    } 6
}

function Get-FcRadioSelected($Element) {
    $sp = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    if ($sp) { return [bool]$sp.Current.IsSelected }
    $tp = Get-Pattern $Element ([System.Windows.Automation.TogglePattern]::Pattern)
    if ($tp) { return ($tp.Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On) }
    throw "Radio '$($Element.Current.Name)' lacks SelectionItemPattern and TogglePattern."
}

function Wait-FcRadioSelected([string]$Name, [bool]$Expected) {
    $null = Wait-Observation "UIA radio '$Name' selected=$Expected" {
        $el = Find-FcNode $Name 'ControlType.RadioButton'
        if (-not $el) { return $false }
        (Get-FcRadioSelected $el) -eq $Expected
    } 6
}

function Wait-FcViewSelection([string]$Selected, [string]$Other) {
    $null = Wait-Observation "View focus and selection on '$Selected', '$Other' unselected" {
        $active = Find-FcNode $Selected 'ControlType.RadioButton' -ParentName 'View'
        if (-not $active -or -not $active.Current.IsEnabled -or -not $active.Current.HasKeyboardFocus) { return $false }
        if (-not (Get-FcRadioSelected $active)) { return $false }
        $inactive = Find-FcNode $Other 'ControlType.RadioButton' -ParentName 'View'
        $inactive -and $inactive.Current.IsEnabled -and -not (Get-FcRadioSelected $inactive)
    } 6
}

function Get-FcRangeValue($Element) {
    $rp = Get-Pattern $Element ([System.Windows.Automation.RangeValuePattern]::Pattern)
    if (-not $rp) { throw "Element '$($Element.Current.Name)' lacks RangeValuePattern." }
    [pscustomobject]@{
        Value = [double]$rp.Current.Value
        Minimum = [double]$rp.Current.Minimum
        Maximum = [double]$rp.Current.Maximum
    }
}

function Wait-FcRangeValue([string]$Name, [double]$Expected, [double]$Tol = 0.02) {
    Wait-Observation "UIA RangeValue '$Name' == $Expected" {
        $el = Find-FcNode $Name
        if (-not $el) { return }
        $rv = Get-FcRangeValue $el
        if ([Math]::Abs($rv.Value - $Expected) -le $Tol) { $rv }
    } 6
}

function Get-FcStringValue($Element) {
    $vp = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    if (-not $vp) { throw "Element '$($Element.Current.Name)' lacks ValuePattern." }
    return $vp.Current.Value
}

function Capture-FcCrop([string]$Image, $Element, [int]$Scale = 1, [int]$Pad = 6, [int]$ExtraBottom = 0) {
    Ensure-FcVisible $Element
    $b = $Element.Current.BoundingRectangle
    if ($b.IsEmpty) { throw "Empty bounds for crop $Image" }
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $rect = [Drawing.Rectangle]::FromLTRB(
        [int]$b.Left - $Pad, [int]$b.Top - $Pad,
        [int]$b.Right + $Pad, [int]$b.Bottom + $Pad + $ExtraBottom
    )
    $crop = [Drawing.Rectangle]::Intersect($screen, $rect)
    if ($crop.Width -le 0 -or $crop.Height -le 0) { throw 'Crop has no visible pixels.' }
    $bitmap = [Drawing.Bitmap]::new($crop.Width, $crop.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($crop.Location, [Drawing.Point]::Empty, $crop.Size)
        $path = Join-Path $caseDir "$Image.png"
        if ($Scale -gt 1) {
            $scaled = [Drawing.Bitmap]::new($bitmap, ($crop.Width * $Scale), ($crop.Height * $Scale))
            try { $scaled.Save($path, [Drawing.Imaging.ImageFormat]::Png) } finally { $scaled.Dispose() }
        } else {
            $bitmap.Save($path, [Drawing.Imaging.ImageFormat]::Png)
        }
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

function Capture-FcBelowCrop([string]$Image, $Element, [int]$Scale = 2, [int]$Pad = 16, [int]$Below = 34) {
    Ensure-FcVisible $Element
    $b = $Element.Current.BoundingRectangle
    if ($b.IsEmpty) { throw "Empty bounds for below-crop $Image" }
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $rect = [Drawing.Rectangle]::FromLTRB(
        [int]$b.Left - $Pad, [int]$b.Bottom + 2,
        [int]$b.Right + $Pad, [int]$b.Bottom + 2 + $Below
    )
    $crop = [Drawing.Rectangle]::Intersect($screen, $rect)
    if ($crop.Width -le 0 -or $crop.Height -le 0) { throw 'Below-crop has no visible pixels.' }
    $bitmap = [Drawing.Bitmap]::new($crop.Width, $crop.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($crop.Location, [Drawing.Point]::Empty, $crop.Size)
        $path = Join-Path $caseDir "$Image.png"
        if ($Scale -gt 1) {
            $scaled = [Drawing.Bitmap]::new($bitmap, ($crop.Width * $Scale), ($crop.Height * $Scale))
            try { $scaled.Save($path, [Drawing.Imaging.ImageFormat]::Png) } finally { $scaled.Dispose() }
        } else {
            $bitmap.Save($path, [Drawing.Imaging.ImageFormat]::Png)
        }
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

function Run-FcCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    switch ($Name) {
        fc-inactive {
            Start-Yard $feature.tour ''
            Start-Sleep -Milliseconds 400
            if (Find-FcNode 'Wrap lines') { throw 'Inactive form_controls_tour exposed Wrap lines.' }
            if (Find-FcNode 'Font size') { throw 'Inactive form_controls_tour exposed Font size.' }
            if (Find-FcNode 'Volume') { throw 'Inactive form_controls_tour exposed Volume.' }
            Invoke-FcCheck trace inactive $homePath
        }

        fc-toggles-and-disabled {
            Start-Yard $feature.tour 1
            Trace form-controls-tour-init

            # Initial toggle and disabled states.
            Wait-FcToggle 'Wrap lines' 'Off'
            Wait-FcToggle 'Include headings' 'On'
            Wait-FcToggle 'Select all' 'Indeterminate'
            $locked = Wait-FcNode 'Locked'
            if ($locked.Current.IsEnabled) { throw 'Expected Locked checkbox to be disabled.' }

            Wait-FcToggle 'Show whitespace' 'Off'
            Wait-FcToggle 'Notifications' 'On'
            $syncDis = Wait-FcNode 'Sync disabled'
            if ($syncDis.Current.IsEnabled) { throw 'Expected Sync disabled switch to be disabled.' }
            Wait-FcToggle 'Sync disabled' 'On'

            # Click Wrap lines -> On -> Off.
            Click-FcNode (Wait-FcNode 'Wrap lines')
            Trace form-control-change --field control=checkbox --message 'reporting form control change'
            Wait-FcToggle 'Wrap lines' 'On'
            Click-FcNode (Wait-FcNode 'Wrap lines')
            Wait-FcToggle 'Wrap lines' 'Off'

            # Select all: Indeterminate -> On.
            Click-FcNode (Wait-FcNode 'Select all')
            Wait-FcToggle 'Select all' 'On'

            # Click drawn label of Show whitespace: toggles ONCE (Off -> On).
            Click-FcNode (Wait-FcNode 'Show whitespace') -RightPart
            Trace form-control-change --field control=switch --message 'reporting form control change'
            Wait-FcToggle 'Show whitespace' 'On'

            # Tab to Wrap lines (skipping disabled controls), verify focus ring, Space & Enter toggle once each.
            Click-FcNode (Wait-FcNode 'Notifications')
            for ($i = 0; $i -lt 24; $i++) {
                Send-FcKey Tab
                Start-Sleep -Milliseconds 80
                $fn = Get-FcFocusName
                if ($fn -in @('Locked', 'Sync disabled')) {
                    throw "Tab unexpectedly focused disabled control '$fn'."
                }
                if ($fn -ceq 'Wrap lines') { break }
            }
            Wait-FcFocus 'Wrap lines'
            Start-Sleep -Milliseconds 150
            Capture-FcCrop checkbox-ring (Wait-FcNode 'Wrap lines') 1 6 0
            Invoke-FcCheck ring (Join-Path $caseDir 'checkbox-ring.png') 'Wrap lines after Tab' present

            Send-FcKey Space
            Wait-FcToggle 'Wrap lines' 'On'
            Send-FcKey Return
            Wait-FcToggle 'Wrap lines' 'Off'

            # Disabled controls ignore clicks.
            Click-FcNode (Wait-FcNode 'Locked')
            Click-FcNode (Wait-FcNode 'Sync disabled')
            Start-Sleep -Milliseconds 200
            Wait-FcToggle 'Locked' 'Off'
            Wait-FcToggle 'Sync disabled' 'On'
            Invoke-FcCheck trace no-disabled-change $homePath
        }

        fc-radios {
            Start-Yard $feature.tour 1
            Trace form-controls-tour-init

            Wait-FcRadioSelected 'Light' $true
            Wait-FcRadioSelected 'Dark' $false
            $sysRadio = Wait-FcNode 'Follow the system' 'ControlType.RadioButton'
            if ($sysRadio.Current.IsEnabled) { throw 'Expected Follow the system radio option to be disabled.' }
            Wait-FcRadioSelected 'Comfortable' $false

            # Tab into Appearance: must land on Light.
            for ($i = 0; $i -lt 14; $i++) {
                Send-FcKey Tab
                Start-Sleep -Milliseconds 80
                if ((Get-FcFocusName) -ceq 'Light') { break }
            }
            Wait-FcFocus 'Light'

            Send-FcKey Down
            Wait-FcFocus 'Dark'
            Wait-FcRadioSelected 'Dark' $true
            Trace form-control-change --field control=radio_group --message 'reporting form control change'

            Send-FcKey Down
            Wait-FcFocus 'Light'
            Wait-FcRadioSelected 'Light' $true

            Send-FcKey Up
            Wait-FcFocus 'Dark'
            Send-FcKey Left
            Wait-FcFocus 'Light'
            Send-FcKey Right
            Wait-FcFocus 'Dark'

            # Tab enters Density on Comfortable WITHOUT checking it.
            Send-FcKey Tab
            Wait-FcFocus 'Comfortable'
            Wait-FcRadioSelected 'Comfortable' $false

            Send-FcKey Space
            Wait-FcRadioSelected 'Comfortable' $true
            Send-FcKey Right
            Wait-FcFocus 'Compact'
            Wait-FcRadioSelected 'Compact' $true
            Send-FcKey Left
            Wait-FcFocus 'Comfortable'
            Send-FcKey Down
            Wait-FcFocus 'Compact'
            Send-FcKey Up
            Wait-FcFocus 'Comfortable'

            # View is one Tab stop. Its arrows move both focus and selection.
            Send-FcKey Tab
            Wait-FcViewSelection 'List' 'Grid'
            Send-FcKey Right
            Wait-FcViewSelection 'Grid' 'List'
            Send-FcKey Left
            Wait-FcViewSelection 'List' 'Grid'

            $null = Wait-Observation 'Disabled view Grid remains disabled and selected' {
                $grid = Find-FcNode 'Grid' 'ControlType.RadioButton' -ParentName 'Disabled view' -IncludeOffscreen
                $grid -and -not $grid.Current.IsEnabled -and (Get-FcRadioSelected $grid)
            } 6

            Send-FcKey Tab
            Wait-FcFocus 'Name'
        }

        fc-text-fields-and-privacy {
            Start-Yard $feature.tour 1
            Trace form-controls-tour-init

            # Error toggle on Name.
            # accesskit_windows 0.34.0 maps description to UIA_FullDescriptionPropertyId (30159),
            # while HelpText carries placeholder.
            $nameEl = Wait-FcNode 'Name'
            Capture-FcCrop name-normal $nameEl 1 4 28
            Click-FcNode (Wait-FcNode 'Toggle required error' 'ControlType.Button')
            $null = Wait-Observation 'Name error FullDescription Required' {
                ([FcNativeUia]::GetFullDescription($script:yardHandle, 'Name')) -like '*Required*'
            } 6
            Start-Sleep -Milliseconds 150
            Capture-FcCrop name-error (Wait-FcNode 'Name') 1 4 28
            Invoke-FcCheck diff-images (Join-Path $caseDir 'name-normal.png') (Join-Path $caseDir 'name-error.png') 30 'Name error state'
            Capture-FcBelowCrop name-error-2x (Wait-FcNode 'Name') 2 16 34
            Invoke-FcCheck ocr $tesseract (Join-Path $caseDir 'name-error-2x.png') '--present' 'Required'
            Click-FcNode (Wait-FcNode 'Toggle required error' 'ControlType.Button')
            $null = Wait-Observation 'Name error cleared' {
                ([FcNativeUia]::GetFullDescription($script:yardHandle, 'Name')) -notlike '*Required*'
            } 6

            # Password field: UIA value is bullets, copy refused.
            $pwEl = Wait-FcNode 'Password'
            if (-not $pwEl.Current.IsPassword) {
                Driver-Log "Note: Password IsPassword=$($pwEl.Current.IsPassword) ControlType=$($pwEl.Current.ControlType.ProgrammaticName)"
            }
            Click-FcNode $pwEl
            Start-Sleep -Milliseconds 100
            Type-FcText 'S3cr3tP4ss!'
            Start-Sleep -Milliseconds 200
            $pwVal = Get-FcStringValue (Wait-FcNode 'Password')
            $bullets = [string]::new([char]0x2022, 11)
            if ($pwVal -cne $bullets) {
                throw "Expected Password UIA ValuePattern to be 11 bullets, got len=$($pwVal.Length) (contains plaintext=$($pwVal.Contains('S3cr3t')))."
            }
            Send-FcKey A @('Ctrl')
            Start-Sleep -Milliseconds 80
            Send-FcKey C @('Ctrl')
            Start-Sleep -Milliseconds 100
            Click-FcNode (Wait-FcNode 'Name')
            Start-Sleep -Milliseconds 100
            Send-FcKey V @('Ctrl')
            Start-Sleep -Milliseconds 150
            if ((Get-FcStringValue (Wait-FcNode 'Name')) -like '*S3cr3t*') {
                throw 'Password field unexpectedly allowed copying plaintext!'
            }

            # Code field: max_length(6).
            Click-FcNode (Wait-FcNode 'Code')
            Start-Sleep -Milliseconds 100
            Type-FcText '84729163'
            Trace text-field-limit
            Start-Sleep -Milliseconds 200
            $codeVal = Get-FcStringValue (Wait-FcNode 'Code')
            if ($codeVal -cne '847291') {
                throw "Expected Code value truncated to '847291', got '$codeVal'."
            }
            Capture-FcBelowCrop code-limit (Wait-FcNode 'Code') 2 16 38
            Invoke-FcCheck ocr $tesseract (Join-Path $caseDir 'code-limit.png') '--present' '6/6'

            # Read-only and Disabled fields.
            $roEl = Wait-FcNode 'Read-only'
            $roVp = Get-Pattern $roEl ([System.Windows.Automation.ValuePattern]::Pattern)
            if (-not $roVp.Current.IsReadOnly) { throw 'Expected Read-only TextField IsReadOnly=true.' }
            $disEl = Wait-FcNode 'Disabled'
            if ($disEl.Current.IsEnabled) { throw 'Expected Disabled TextField IsEnabled=false.' }
            Click-FcNode $roEl
            Start-Sleep -Milliseconds 100
            Send-FcKey A @('Ctrl')
            Start-Sleep -Milliseconds 80
            Send-FcKey C @('Ctrl')
            Start-Sleep -Milliseconds 80
            Type-FcText 'NOEDIT_SENTINEL'
            Start-Sleep -Milliseconds 150
            if ((Get-FcStringValue (Wait-FcNode 'Read-only')) -cne 'You can select and copy this') {
                throw 'Read-only TextField unexpectedly changed after typing.'
            }
            Click-FcNode (Wait-FcNode 'Name')
            Start-Sleep -Milliseconds 100
            Send-FcKey V @('Ctrl')
            Start-Sleep -Milliseconds 150
            $null = Wait-Observation 'read-only copied text pasted into Name' {
                (Get-FcStringValue (Wait-FcNode 'Name')) -like '*You can select and copy this*'
            } 6

            Invoke-FcCheck trace no-leaks $homePath 'S3cr3tP4ss!' '84729163' '847291' 'NOEDIT_SENTINEL'
        }

        fc-number-fields {
            Start-Yard $feature.tour 1
            Trace form-controls-tour-init

            $fsEl = Wait-FcNode 'Font size'
            Click-FcNode $fsEl
            $fsEl = Wait-FcNode 'Font size'
            $fsY = $fsEl.Current.BoundingRectangle.Y
            $fsRv = Wait-FcRangeValue 'Font size' 14
            if ($fsRv.Minimum -ne 6 -or $fsRv.Maximum -ne 72) {
                throw "Unexpected Font size range: $($fsRv.Minimum)..$($fsRv.Maximum)"
            }
            [void](Wait-FcRangeValue 'Line height' 1.5)

            # Font size keys and min/max clamping with disabled stepper buttons.
            Click-FcNode $fsEl
            Start-Sleep -Milliseconds 100
            Send-FcKey Up
            [void](Wait-FcRangeValue 'Font size' 15)
            Send-FcKey Down
            [void](Wait-FcRangeValue 'Font size' 14)
            Send-FcKey PageUp
            [void](Wait-FcRangeValue 'Font size' 24)
            Send-FcKey PageDown
            [void](Wait-FcRangeValue 'Font size' 14)
            Send-FcKey PageDown
            [void](Wait-FcRangeValue 'Font size' 6)
            $decBtn = Wait-FcNode 'Decrement' 'ControlType.Button' $fsY
            if ($decBtn.Current.IsEnabled) { throw 'Expected Font size Decrement button disabled at min=6.' }

            for ($i = 0; $i -lt 7; $i++) { Send-FcKey PageUp }
            [void](Wait-FcRangeValue 'Font size' 72)
            $incBtn = Wait-FcNode 'Increment' 'ControlType.Button' $fsY
            if ($incBtn.Current.IsEnabled) { throw 'Expected Font size Increment button disabled at max=72.' }

            # Wheel over Font size must not change value.
            $b = (Wait-FcNode 'Font size').Current.BoundingRectangle
            [FcInput]::Wheel([int]($b.X + $b.Width / 2), [int]($b.Y + $b.Height / 2), -120, 5)
            Start-Sleep -Milliseconds 200
            [void](Wait-FcRangeValue 'Font size' 72)

            # Line height typing, commits, invalid revert, clamp, and decimal precision.
            Click-FcNode (Wait-FcNode 'Line height')
            Start-Sleep -Milliseconds 100
            Send-FcKey A @('Ctrl')
            Type-FcText '2.5'
            Send-FcKey Return
            [void](Wait-FcRangeValue 'Line height' 2.5)

            Send-FcKey A @('Ctrl')
            Type-FcText 'qzNotNum'
            Send-FcKey Tab
            [void](Wait-FcRangeValue 'Line height' 2.5)

            Click-FcNode (Wait-FcNode 'Line height')
            Start-Sleep -Milliseconds 100
            Send-FcKey A @('Ctrl')
            Type-FcText '7,89'
            Send-FcKey Tab
            [void](Wait-FcRangeValue 'Line height' 2.5)

            Click-FcNode (Wait-FcNode 'Line height')
            Start-Sleep -Milliseconds 100
            Send-FcKey A @('Ctrl')
            Type-FcText '9'
            Send-FcKey Tab
            [void](Wait-FcRangeValue 'Line height' 3.0)

            Click-FcNode (Wait-FcNode 'Line height')
            Start-Sleep -Milliseconds 100
            Send-FcKey A @('Ctrl')
            Type-FcText '1'
            Send-FcKey Return
            [void](Wait-FcRangeValue 'Line height' 1.0)
            Send-FcKey Up
            Send-FcKey Up
            Send-FcKey Up
            [void](Wait-FcRangeValue 'Line height' 1.3)
            $lhText = Get-FcStringValue (Wait-FcNode 'Line height')
            if ($lhText -cne '1.3') {
                throw "Expected Line height formatted string '1.3' without float drift, got '$lhText'."
            }

            Invoke-FcCheck trace number-commits $homePath
            Invoke-FcCheck trace no-leaks $homePath 'qzNotNum' '7,89'
        }

        fc-number-typed-stepping {
            Start-Yard $feature.tour 1
            Trace form-controls-tour-init
            Click-FcNode (Wait-FcNode 'Font size')
            [void](Wait-FcRangeValue 'Font size' 14)
            foreach ($step in @(
                @('13','key',14,0), @('20.4','native',21,1), @('70','key',71,1),
                @('99','key',72,1), @('keep','key',72,0), @('20','native',21,1))) {
                $before = @(Get-Content (Join-Path $homePath logs/lifecycle.jsonl)).Count
                if ($step[0] -ne 'keep') {
                    Send-FcKey A @('Ctrl')
                    Type-FcText $step[0]
                }
                if ($step[1] -eq 'native') {
                    # UIA has RangeValue.SetValue, not Increment. Invoke the
                    # native + button; never calculate and SetValue in the runner.
                    $field = Wait-FcNode 'Font size'
                    $button = Wait-FcNode 'Increment' 'ControlType.Button' $field.Current.BoundingRectangle.Y
                    if (-not $button.Current.IsEnabled) { throw 'Increment disabled by stale committed value' }
                    $invoke = Get-Pattern $button ([System.Windows.Automation.InvokePattern]::Pattern)
                    if (-not $invoke) { throw 'Increment button lacks InvokePattern' }
                    $invoke.Invoke()
                } else {
                    Send-FcKey Up
                }
                [void](Wait-FcRangeValue 'Font size' $step[2])
                $null = Wait-Observation 'typed stepping shown text equals new value' {
                    if ((Get-FcStringValue (Wait-FcNode 'Font size')) -ceq [string]$step[2]) { $true }
                } 6
                Capture-FcCrop "typed-step-$($step[2])-$($step[0])" (Wait-FcNode 'Font size') 2 4 0
                Invoke-FcCheck trace typed-step $homePath $before $step[3]
            }
        }

        fc-sliders {
            Start-Yard $feature.tour 1
            Trace form-controls-tour-init

            $volRv = Wait-FcRangeValue 'Volume' 50
            if ($volRv.Minimum -ne 0 -or $volRv.Maximum -ne 100) {
                throw "Unexpected Volume range: $($volRv.Minimum)..$($volRv.Maximum)"
            }
            $disSlider = Wait-FcNode 'Disabled slider'
            if ($disSlider.Current.IsEnabled) { throw 'Expected Disabled slider IsEnabled=false.' }
            [void](Wait-FcRangeValue 'Disabled slider' 25)

            # Focus Volume by tabbing from Line height.
            Click-FcNode (Wait-FcNode 'Line height')
            Start-Sleep -Milliseconds 100
            Send-FcKey Tab
            Wait-FcFocus 'Volume'

            Send-FcKey Right
            [void](Wait-FcRangeValue 'Volume' 51)
            Send-FcKey Left
            [void](Wait-FcRangeValue 'Volume' 50)
            Send-FcKey PageUp
            [void](Wait-FcRangeValue 'Volume' 60)
            Send-FcKey PageDown
            $before = Wait-FcRangeValue 'Volume' 50

            # Grab the centred thumb. DesktopInput.Drag uses SetCursorPos and
            # SendInput with twelve moves and releases the button in finally.
            Ensure-FcVisible (Wait-FcNode 'Volume')
            $vb = (Wait-FcNode 'Volume').Current.BoundingRectangle
            $cy = [int]($vb.Y + $vb.Height / 2)
            $start = [int]($vb.X + $vb.Width / 2)
            $right = [int]($vb.X + $vb.Width * 0.8)
            $left = [int]($vb.X + $vb.Width * 0.2)
            foreach ($x in @($start, $right, $left)) {
                [void](Assert-PointInWindowAndWorkArea $x $cy $script:yardHandle 'Volume')
            }
            [DesktopInput]::Drag($start, $cy, $right, $cy)
            Start-Sleep -Milliseconds 200
            $released = Get-FcRangeValue (Wait-FcNode 'Volume')
            if (-not [DesktopInput]::SetCursorPos($left, $cy)) { throw 'Unpressed pointer move failed' }
            Start-Sleep -Milliseconds 300
            $moved = Get-FcRangeValue (Wait-FcNode 'Volume')
            Invoke-FcCheck thumb-drag $before.Value $released.Value $moved.Value

            Send-FcKey Home
            [void](Wait-FcRangeValue 'Volume' 0)
            Start-Sleep -Milliseconds 150
            Capture-FcCrop slider-min (Wait-FcNode 'Volume') 1 6 0

            Send-FcKey End
            [void](Wait-FcRangeValue 'Volume' 100)
            Start-Sleep -Milliseconds 150
            Capture-FcCrop slider-max (Wait-FcNode 'Volume') 1 6 0
            Invoke-FcCheck diff-images (Join-Path $caseDir 'slider-min.png') (Join-Path $caseDir 'slider-max.png') 40 'Slider 0 vs 100'

            # Space must do nothing on Slider.
            Send-FcKey Space
            Start-Sleep -Milliseconds 150
            [void](Wait-FcRangeValue 'Volume' 100)

            # Drag track to left (~20%) then past right end (+40px -> clamps at 100).
            $vb = (Wait-FcNode 'Volume').Current.BoundingRectangle
            $cy = [int]($vb.Y + $vb.Height / 2)
            [DesktopInput]::Drag([int]($vb.X + $vb.Width / 2), $cy, [int]($vb.X + $vb.Width * 0.2), $cy)
            Start-Sleep -Milliseconds 200
            $midRv = Get-FcRangeValue (Wait-FcNode 'Volume')
            if ($midRv.Value -ge 40) { throw "Expected slider drag left to drop value < 40, got $($midRv.Value)." }
            [DesktopInput]::Drag([int]($vb.X + $vb.Width * 0.2), $cy, [int]($vb.X + $vb.Width + 40), $cy)
            [void](Wait-FcRangeValue 'Volume' 100)
            Trace form-control-change --field control=slider --message 'reporting form control change'

            # Disabled slider ignores drag.
            $disabled = Wait-FcNode 'Disabled slider'
            Ensure-FcVisible $disabled
            $db = $disabled.Current.BoundingRectangle
            $dcy = [int]($db.Y + $db.Height / 2)
            [DesktopInput]::Drag([int]($db.X + $db.Width * 0.25), $dcy, [int]($db.X + $db.Width * 0.75), $dcy)
            Start-Sleep -Milliseconds 200
            [void](Wait-FcRangeValue 'Disabled slider' 25)
            Invoke-FcCheck trace no-disabled-change $homePath
        }

        default { throw "Unknown form-controls case '$Name'" }
    }
    if ($script:app) {
        if (-not $script:app.CloseMainWindow()) { throw 'Could not close YARD window cleanly.' }
        if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
            throw "YARD did not exit cleanly (HasExited=$($script:app.HasExited))."
        }
        $script:app.Dispose()
        $script:app = $null
        $script:yardWindow = $null
        $script:yardHandle = [IntPtr]::Zero
    }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-FcCase $Name })
}
