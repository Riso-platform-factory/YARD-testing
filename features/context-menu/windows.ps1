$cmChecks = Join-Path $PSScriptRoot checks.py

if (-not ('CmInput' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Threading;

public static class CmInput {
    const uint INPUT_KEYBOARD = 1;
    const uint KEYEVENTF_EXTENDEDKEY = 0x0001;
    const uint KEYEVENTF_KEYUP = 0x0002;
    const uint KEYEVENTF_UNICODE = 0x0004;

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
               vk == 0x2D || vk == 0x2E || vk == 0x5D;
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

    public static void MoveSequence(int[] xs, int[] ys, int stepMs) {
        for (int i = 0; i < xs.Length; i++) {
            if (!SetCursorPos(xs[i], ys[i])) throw new InvalidOperationException("SetCursorPos failed");
            Thread.Sleep(stepMs);
        }
    }
}
'@
}

if (-not ('CmNativeUia' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

// Read UIA AriaRole (30101) and Name (30005) through the native COM UIA client.
public static class CmNativeUia {
    public const int ControlType = 30003;
    public const int Name = 30005;
    public const int AriaRole = 30101;
    const int Descendants = 4;

    public static object[] ReadByProperty(IntPtr hwnd, int matchProp, object matchVal, params int[] properties) {
        var clsid = new Guid("ff48dba4-60ef-4201-aa87-54103eef594e");
        var client = (IAutomation)Activator.CreateInstance(Type.GetTypeFromCLSID(clsid));
        var window = client.ElementFromHandle(hwnd);
        var condition = client.CreatePropertyCondition(matchProp, matchVal);
        var element = window.FindFirst(Descendants, condition);
        var values = new object[properties.Length];
        if (element != null) {
            for (int i = 0; i < properties.Length; i++) {
                var value = element.GetCurrentPropertyValue(properties[i]);
                if (value is int || value is string) values[i] = value;
            }
        }
        return values;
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

$cmVk = @{
    Back = 0x08; Tab = 0x09; Return = 0x0D; Escape = 0x1B; Space = 0x20
    End = 0x23; Home = 0x24; Left = 0x25; Up = 0x26; Right = 0x27; Down = 0x28
    A = 0x41; C = 0x43; D = 0x44; V = 0x56; X = 0x58
    Apps = 0x5D; F6 = 0x75; F10 = 0x79
    Shift = 0x10; Ctrl = 0x11
}

function Send-CmKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$cmVk[$_] })
    [CmInput]::SendChord($mods, [UInt16]$cmVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Type-CmText([string]$Text) {
    Focus-Window $script:yardHandle
    [CmInput]::TypeUnicode($Text)
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-CmCheck {
    $ErrorActionPreference = 'Continue'
    $argv = @($args)
    for ($i = 0; $i -lt $argv.Count; $i++) {
        $s = [string]$argv[$i]
        if ($s.StartsWith('{') -or $s.StartsWith('[')) {
            $argv[$i] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($s))
        }
    }
    $output = & python $cmChecks @argv 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Fit-CmWindowToWorkArea {
    $wa = [System.Windows.Forms.Screen]::FromHandle($script:yardHandle).WorkingArea
    if (-not [CmInput]::MoveWindow($script:yardHandle, $wa.X, $wa.Y, $wa.Width, $wa.Height, $true)) {
        throw "MoveWindow to WorkingArea ($($wa.X),$($wa.Y) $($wa.Width)x$($wa.Height)) failed."
    }
    Start-Sleep -Milliseconds 300
    Focus-Window $script:yardHandle
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    Driver-Log "Fitted YARD window to WorkingArea ($($wa.X),$($wa.Y) $($wa.Width)x$($wa.Height))."
}

function Get-CmRect($Bounds) {
    @{
        x = [int]$Bounds.X
        y = [int]$Bounds.Y
        w = [int]$Bounds.Width
        h = [int]$Bounds.Height
    }
}

function Get-CmWindowRect {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    return (Get-CmRect $script:yardWindow.Current.BoundingRectangle)
}

function Clamp-CmPoint([int]$X, [int]$Y) {
    $w = Get-CmWindowRect
    $cx = [Math]::Max($w.x + 2, [Math]::Min($w.x + $w.w - 3, $X))
    $cy = [Math]::Max($w.y + 2, [Math]::Min($w.y + $w.h - 3, $Y))
    return @{ x = $cx; y = $cy }
}

function Move-CmCursor([int]$X, [int]$Y) {
    $p = Clamp-CmPoint $X $Y
    if (-not [CmInput]::SetCursorPos($p.x, $p.y)) { throw "SetCursorPos($($p.x), $($p.y)) failed" }
    return $p
}

function Click-CmPoint([int]$X, [int]$Y, [switch]$Right) {
    Focus-Window $script:yardHandle
    $p = Clamp-CmPoint $X $Y
    [DesktopInput]::ClickWithSendInput($p.x, $p.y, $Right.IsPresent)
    [System.Windows.Forms.Application]::DoEvents()
    return $p
}

function Find-CmNode([string]$Name = '', [string]$ControlType = '') {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen) { continue }
            if ($Name -and $c.Name -cne $Name) { continue }
            if ($ControlType -and $c.ControlType.ProgrammaticName -cne $ControlType) { continue }
            return $el
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    return $null
}

function Wait-CmNode([string]$Name = '', [string]$ControlType = '', [int]$Seconds = 8) {
    Wait-Observation "UIA node (name='$Name' type='$ControlType')" {
        Find-CmNode -Name $Name -ControlType $ControlType
    } $Seconds
}

function Wait-CmAbsent([string]$Name = '', [string]$ControlType = '', [int]$Seconds = 8) {
    $null = Wait-Observation "absence of UIA node (name='$Name' type='$ControlType')" {
        $null -eq (Find-CmNode -Name $Name -ControlType $ControlType)
    } $Seconds
}

function Find-CmMenu([string]$ContainsItem = '') {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            if ($el.Current.IsOffscreen) { continue }
            if ($el.Current.ControlType.ProgrammaticName -cne 'ControlType.Menu') { continue }
            $items = [System.Collections.Generic.List[object]]::new()
            for ($child = $walker.GetFirstChild($el); $child; $child = $walker.GetNextSibling($child)) {
                $items.Add($child)
            }
            if ($ContainsItem) {
                $hit = $false
                foreach ($it in $items) {
                    if ($it.Current.Name -ceq $ContainsItem) { $hit = $true; break }
                }
                if (-not $hit) { continue }
            }
            $valid = @($items | Where-Object { -not $_.Current.BoundingRectangle.IsEmpty -and $_.Current.BoundingRectangle.Width -gt 0 })
            $ib = $null
            if ($valid.Count -gt 0) {
                $lx = ($valid | ForEach-Object { [int]$_.Current.BoundingRectangle.Left } | Measure-Object -Minimum).Minimum
                $ty = ($valid | ForEach-Object { [int]$_.Current.BoundingRectangle.Top } | Measure-Object -Minimum).Minimum
                $rx = ($valid | ForEach-Object { [int]$_.Current.BoundingRectangle.Right } | Measure-Object -Maximum).Maximum
                $by = ($valid | ForEach-Object { [int]$_.Current.BoundingRectangle.Bottom } | Measure-Object -Maximum).Maximum
                $ib = @{ x = $lx; y = $ty; w = ($rx - $lx); h = ($by - $ty) }
            } else {
                $ib = Get-CmRect $el.Current.BoundingRectangle
            }
            return @{ element = $el; items = $items; items_bounds = $ib }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    return $null
}

function Wait-CmMenu([string]$ContainsItem = '', [int]$Seconds = 8) {
    Wait-Observation "UIA Menu (contains='$ContainsItem')" { Find-CmMenu $ContainsItem } $Seconds
}

function Wait-CmMenuAbsent([string]$ContainsItem = '', [int]$Seconds = 8) {
    $null = Wait-Observation "absence of UIA Menu (contains='$ContainsItem')" {
        $null -eq (Find-CmMenu $ContainsItem)
    } $Seconds
}

function Get-CmMenuItem($Menu, [string]$ItemName) {
    foreach ($it in $Menu.items) {
        if ($it.Current.Name -ceq $ItemName) { return $it }
    }
    throw "Menu item '$ItemName' not found in menu."
}

function Click-CmNode($Element, [switch]$Right) {
    $b = $Element.Current.BoundingRectangle
    if ($b.IsEmpty) { throw "Empty bounds for '$($Element.Current.Name)'" }
    [void](Click-CmPoint ([int]($b.X + $b.Width / 2)) ([int]($b.Y + $b.Height / 2)) -Right:$Right)
}

function Get-CmFocusInfo {
    $el = [System.Windows.Automation.AutomationElement]::FocusedElement
    if (-not $el) { return $null }
    try {
        $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
        $inside = $false
        for ($node = $el; $node; $node = $walker.GetParent($node)) {
            if ($node.Current.NativeWindowHandle -eq $script:yardHandle.ToInt64()) {
                $inside = $true
                break
            }
        }
        if (-not $inside) { return $null }
        return @{
            identity = ($el.GetRuntimeId() -join '.')
            name = $el.Current.Name
            control_type = $el.Current.ControlType.ProgrammaticName
        }
    } catch [System.Windows.Automation.ElementNotAvailableException] {
        return $null
    }
}

function Wait-CmFocus([string]$Name = '', [string]$ControlType = '', [string]$Identity = '', [int]$Seconds = 6) {
    Wait-Observation "UIA focus (name='$Name' type='$ControlType' id='$Identity')" {
        $f = Get-CmFocusInfo
        if (-not $f) { return $null }
        if ($Name -and $f.name -cne $Name) { return $null }
        if ($ControlType -and $f.control_type -cne $ControlType) { return $null }
        if ($Identity -and $f.identity -cne $Identity) { return $null }
        return $f
    } $Seconds
}

function Tab-ToCmTarget([string]$Name, [string]$ControlType = '') {
    for ($step = 1; $step -le 16; $step++) {
        Send-CmKey Tab
        Start-Sleep -Milliseconds 80
        $f = Get-CmFocusInfo
        if ($f -and $f.name -ceq $Name -and (-not $ControlType -or $f.control_type -ceq $ControlType)) {
            return $f
        }
    }
    $last = Get-CmFocusInfo
    throw "Failed to Tab to '$Name' ($ControlType); last focus=$($last | ConvertTo-Json -Compress)"
}

function Get-CmValue($Element) {
    $vp = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    if (-not $vp) { throw "Element '$($Element.Current.Name)' exposes no ValuePattern." }
    return [string]$vp.Current.Value
}

function Wait-CmValue([string]$Name, [string]$Expected, [int]$Seconds = 6) {
    $last = ''
    try {
        $null = Wait-Observation "UIA ValuePattern '$Name' == '$Expected'" {
            $el = Find-CmNode -Name $Name
            if (-not $el) { return $false }
            $last = Get-CmValue $el
            return ($last -ceq $Expected)
        } $Seconds
    } catch {
        throw "Expected UIA ValuePattern '$Name' == '$Expected', observed '$last'."
    }
    Driver-Log "Verified UIA ValuePattern '$Name' == '$Expected'."
}

function Get-CmToggleState($Element) {
    $tp = Get-Pattern $Element ([System.Windows.Automation.TogglePattern]::Pattern)
    if (-not $tp) { throw "Element '$($Element.Current.Name)' exposes no TogglePattern." }
    return $tp.Current.ToggleState.ToString()
}

function Capture-CmScreen([string]$Image) {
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

function Capture-CmBelowOcr([string]$Image, $Element, [int]$BelowHeight, [string[]]$OcrArgs) {
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $b = $Element.Current.BoundingRectangle
    $raw = [Drawing.Rectangle]::new([int]$b.X - 4, [int]($b.Y + $b.Height + 2), [int]$b.Width + 8, $BelowHeight)
    $rect = [Drawing.Rectangle]::Intersect($screen, $raw)
    if ($rect.Width -le 0 -or $rect.Height -le 0) { throw "Empty crop below '$($Element.Current.Name)'." }
    $path = Join-Path $caseDir "$Image.png"
    $lastErr = ''
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $bitmap = [Drawing.Bitmap]::new($rect.Width, $rect.Height)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        try {
            $graphics.CopyFromScreen($rect.Location, [Drawing.Point]::Empty, $rect.Size)
            $scaled = [Drawing.Bitmap]::new($bitmap, ($rect.Width * 2), ($rect.Height * 2))
            try { $scaled.Save($path, [Drawing.Imaging.ImageFormat]::Png) } finally { $scaled.Dispose() }
        } finally {
            $graphics.Dispose()
            $bitmap.Dispose()
        }
        $ErrorActionPreference = 'Continue'
        $output = & python $cmChecks ocr $tesseract $path --psm 6 @OcrArgs 2>&1
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        $joined = ($output -join ' ')
        if ($code -eq 0) {
            Driver-Log $joined
            return
        }
        $lastErr = $joined
        Start-Sleep -Milliseconds 180
    } while ($timer.Elapsed.TotalSeconds -lt 8)
    throw $lastErr
}

function Capture-CmElementOcr([string]$Image, $Element, [string[]]$OcrArgs) {
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $b = $Element.Current.BoundingRectangle
    $raw = [Drawing.Rectangle]::new([int]$b.X + 2, [int]$b.Y + 2, [Math]::Max(1, [int]$b.Width - 4), [Math]::Max(1, [int]$b.Height - 4))
    $rect = [Drawing.Rectangle]::Intersect($screen, $raw)
    if ($rect.Width -le 0 -or $rect.Height -le 0) { throw "Empty crop for '$($Element.Current.Name)'." }
    $path = Join-Path $caseDir "$Image.png"
    $lastErr = ''
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $bitmap = [Drawing.Bitmap]::new($rect.Width, $rect.Height)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        try {
            $graphics.CopyFromScreen($rect.Location, [Drawing.Point]::Empty, $rect.Size)
            $scaled = [Drawing.Bitmap]::new($bitmap, ($rect.Width * 2), ($rect.Height * 2))
            try { $scaled.Save($path, [Drawing.Imaging.ImageFormat]::Png) } finally { $scaled.Dispose() }
        } finally {
            $graphics.Dispose()
            $bitmap.Dispose()
        }
        $ErrorActionPreference = 'Continue'
        $output = & python $cmChecks ocr $tesseract $path --psm 6 @OcrArgs 2>&1
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        $joined = ($output -join ' ')
        if ($code -eq 0) {
            Driver-Log $joined
            return
        }
        $lastErr = $joined
        Start-Sleep -Milliseconds 180
    } while ($timer.Elapsed.TotalSeconds -lt 8)
    throw $lastErr
}

function Close-CmClean {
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

function Run-CmCase([string]$Name) {
    $homePath = Join-Path $caseDir home

    switch ($Name) {
        cm-inactive {
            Start-Yard $feature.tour ''
            Start-Sleep -Milliseconds 400
            Wait-CmAbsent 'File actions'
            Wait-CmAbsent 'Actions'
            Wait-CmAbsent 'Preview' 'ControlType.Button'
            Wait-CmAbsent 'Single-line text'
            Wait-CmAbsent 'Multi-line text'
            Capture inactive $script:yardWindow
            Invoke-CmCheck trace inactive $homePath
            Close-CmClean
        }

        cm-open-and-placement {
            Start-Yard $feature.tour 1
            Trace context-menu-tour-init
            Fit-CmWindowToWorkArea

            $winRect = Get-CmWindowRect
            $target = Wait-CmNode 'File actions' 'ControlType.Button'
            $actions = Wait-CmNode 'Actions' 'ControlType.Button'
            $tb = Get-CmRect $target.Current.BoundingRectangle
            $ab = Get-CmRect $actions.Current.BoundingRectangle

            # 1. Right-click target near left: opens at pointer (right & below), never under it.
            $px = $tb.x + 80
            $py = [int]($tb.y + $tb.h / 2)
            [void](Move-CmCursor $px $py)
            Start-Sleep -Milliseconds 100
            $origin = Capture-CmScreen before-rclick
            [void](Click-CmPoint $px $py -Right)
            Trace menu-open --field id=context-menu --field via=pointer
            $menu = Wait-CmMenu 'Rename'
            Start-Sleep -Milliseconds 150
            [void](Capture-CmScreen after-rclick)
            $spec = (@{
                mode = 'pointer-right-below'; origin = $origin; window = $winRect
                pointer = @{ x = $px; y = $py }; a11y_menu = $menu.items_bounds
            } | ConvertTo-Json -Depth 5 -Compress)
            Invoke-CmCheck placement (Join-Path $caseDir before-rclick.png) (Join-Path $caseDir after-rclick.png) $spec
            # Pointer open starts with no row highlighted: Enter and Right do nothing; Down selects first row.
            $f = Get-CmFocusInfo
            if ($f -and ($menu.items | Where-Object { ($_.GetRuntimeId() -join '.') -ceq $f.identity })) {
                throw "Expected no menu row focused after pointer open, got $($f | ConvertTo-Json -Compress)"
            }
            Send-CmKey Return
            [void](Wait-CmMenu 'Rename')
            Invoke-CmCheck trace menu-run-count $homePath 0
            Send-CmKey Right
            [void](Wait-CmMenu 'Rename')
            Wait-CmMenuAbsent 'Mail'
            Send-CmKey Down
            [void](Wait-CmFocus 'Rename')
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # 2. Right-click target near right window edge: flips LEFT of pointer, stays inside margin.
            $px = $tb.x + $tb.w - 30
            $py = [int]($tb.y + $tb.h / 2)
            [void](Move-CmCursor $px $py)
            Start-Sleep -Milliseconds 100
            $origin = Capture-CmScreen before-rclick-edge
            [void](Click-CmPoint $px $py -Right)
            Trace menu-open --field id=context-menu --field via=pointer --minimum 2
            $menu = Wait-CmMenu 'Rename'
            Start-Sleep -Milliseconds 150
            [void](Capture-CmScreen after-rclick-edge)
            $spec = (@{
                mode = 'pointer-flip-left'; origin = $origin; window = $winRect
                pointer = @{ x = $px; y = $py }; a11y_menu = $menu.items_bounds
            } | ConvertTo-Json -Depth 5 -Compress)
            Invoke-CmCheck placement (Join-Path $caseDir before-rclick-edge.png) (Join-Path $caseDir after-rclick-edge.png) $spec
            $f = Get-CmFocusInfo
            if ($f -and ($menu.items | Where-Object { ($_.GetRuntimeId() -join '.') -ceq $f.identity })) {
                throw "Expected no menu row focused after edge pointer open, got $($f | ConvertTo-Json -Compress)"
            }
            Send-CmKey Up
            [void](Wait-CmFocus 'Share')
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # 3. Keyboard open on File actions: Shift+F10 and Menu key (VK_APPS).
            [void](Tab-ToCmTarget 'File actions' 'ControlType.Button')
            $parkX = $winRect.x + $winRect.w - 60
            $parkY = $winRect.y + $winRect.h - 60
            [void](Move-CmCursor $parkX $parkY)
            Start-Sleep -Milliseconds 100
            $origin = Capture-CmScreen before-kbd-open
            Send-CmKey F10 @('Shift')
            Trace menu-open --field id=context-menu --field via=keyboard
            $menu = Wait-CmMenu 'Rename'
            [void](Wait-CmFocus 'Rename')
            Start-Sleep -Milliseconds 150
            [void](Capture-CmScreen after-kbd-open)
            $spec = (@{
                mode = 'keyboard-target'; origin = $origin; window = $winRect
                trigger = $tb; parked_pointer = @{ x = $parkX; y = $parkY }
            } | ConvertTo-Json -Depth 5 -Compress)
            Invoke-CmCheck placement (Join-Path $caseDir before-kbd-open.png) (Join-Path $caseDir after-kbd-open.png) $spec
            Send-CmKey Escape
            Wait-CmMenuAbsent

            Send-CmKey Apps
            Trace menu-open --field id=context-menu --field via=keyboard --minimum 2
            [void](Wait-CmMenu 'Rename')
            [void](Wait-CmFocus 'Rename')
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # 4. Menu button Actions: click opens under button, second click closes, Enter/Space/Down open it.
            [void](Move-CmCursor $parkX $parkY)
            Start-Sleep -Milliseconds 100
            $origin = Capture-CmScreen before-menubutton
            Click-CmNode (Wait-CmNode 'Actions' 'ControlType.Button')
            Trace menu-open --field id=context-tour-menu --field via=button
            $menu = Wait-CmMenu 'Rename'
            Start-Sleep -Milliseconds 150
            [void](Capture-CmScreen after-menubutton)
            $spec = (@{
                mode = 'below-trigger'; origin = $origin; window = $winRect; trigger = $ab
            } | ConvertTo-Json -Depth 5 -Compress)
            Invoke-CmCheck placement (Join-Path $caseDir before-menubutton.png) (Join-Path $caseDir after-menubutton.png) $spec
            $f = Get-CmFocusInfo
            if ($f -and ($menu.items | Where-Object { ($_.GetRuntimeId() -join '.') -ceq $f.identity })) {
                throw "Expected no menu row focused after pointer button open, got $($f | ConvertTo-Json -Compress)"
            }

            Click-CmNode (Wait-CmNode 'Actions' 'ControlType.Button')
            Wait-CmMenuAbsent
            Invoke-CmCheck trace closed-menu $homePath toggle 1

            [void](Tab-ToCmTarget 'Actions' 'ControlType.Button')
            Send-CmKey Return
            Trace menu-open --field id=context-tour-menu --field via=button --minimum 2
            [void](Wait-CmMenu 'Rename')
            [void](Wait-CmFocus 'Rename')
            Send-CmKey Escape
            Wait-CmMenuAbsent

            Send-CmKey Space
            Trace menu-open --field id=context-tour-menu --field via=button --minimum 3
            [void](Wait-CmMenu 'Rename')
            [void](Wait-CmFocus 'Rename')
            Send-CmKey Escape
            Wait-CmMenuAbsent

            Send-CmKey Down
            Trace menu-open --field id=context-tour-menu --field via=button --minimum 4
            [void](Wait-CmMenu 'Rename')
            [void](Wait-CmFocus 'Rename')
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # 5. Bottom-edge vertical flip: shorten window within WorkingArea so Multi-line text sits near bottom edge.
            $area = Wait-CmNode 'Multi-line text'
            $ar = Get-CmRect $area.Current.BoundingRectangle
            $wa = [System.Windows.Forms.Screen]::FromHandle($script:yardHandle).WorkingArea
            $targetH = [Math]::Max(320, [Math]::Min($wa.Height, ($ar.y - $winRect.y + $ar.h + 36)))
            $targetW = [Math]::Min(960, $wa.Width)
            if (-not [CmInput]::MoveWindow($script:yardHandle, $wa.X, $wa.Y, $targetW, $targetH, $true)) {
                throw "MoveWindow for bottom-edge flip failed."
            }
            Start-Sleep -Milliseconds 300
            Focus-Window $script:yardHandle
            $winRect = Get-CmWindowRect
            $area = Wait-CmNode 'Multi-line text'
            $ar = Get-CmRect $area.Current.BoundingRectangle
            $px = $ar.x + 80
            $py = $ar.y + $ar.h - 10
            [void](Move-CmCursor $px $py)
            Start-Sleep -Milliseconds 100
            $origin = Capture-CmScreen before-bottom-flip
            [void](Click-CmPoint $px $py -Right)
            Trace menu-open --field id=text-context-menu --field via=pointer
            $menu = Wait-CmMenu 'Paste'
            Start-Sleep -Milliseconds 150
            [void](Capture-CmScreen after-bottom-flip)
            $spec = (@{
                mode = 'pointer-flip-above'; origin = $origin; window = $winRect
                pointer = @{ x = $px; y = $py }; min_height = 120; a11y_menu = $menu.items_bounds
            } | ConvertTo-Json -Depth 5 -Compress)
            Invoke-CmCheck placement (Join-Path $caseDir before-bottom-flip.png) (Join-Path $caseDir after-bottom-flip.png) $spec
            Send-CmKey Escape
            Wait-CmMenuAbsent

            Close-CmClean
        }

        cm-keys-run-submenu {
            Start-Yard $feature.tour 1
            Trace context-menu-tour-init
            Fit-CmWindowToWorkArea

            $area = Wait-CmNode 'Multi-line text'
            Capture-CmBelowOcr last-initial $area 48 @('--present', 'No menu event')

            $targetFocus = Tab-ToCmTarget 'File actions' 'ControlType.Button'
            $targetId = $targetFocus.identity

            # Open with Shift+F10: Rename selected.
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Rename')
            [void](Wait-CmFocus 'Rename')

            # Keys: Down skips Delete, separator, Sort by header -> Name -> Date -> Share -> wraps to Rename.
            Send-CmKey Down; [void](Wait-CmFocus 'Name')
            Send-CmKey Down; [void](Wait-CmFocus 'Date')
            Send-CmKey Down; [void](Wait-CmFocus 'Share')
            Send-CmKey Down; [void](Wait-CmFocus 'Rename')

            # Up wraps to Share; Home -> Rename; End -> Share; typing 'd' -> Date.
            Send-CmKey Up;   [void](Wait-CmFocus 'Share')
            Send-CmKey Home; [void](Wait-CmFocus 'Rename')
            Send-CmKey End;  [void](Wait-CmFocus 'Share')
            Send-CmKey D;    [void](Wait-CmFocus 'Date')

            # Run Date: closes, returns focus to target, updates last event, logs item=5.
            Send-CmKey Return
            Wait-CmMenuAbsent
            [void](Wait-CmFocus -Identity $targetId)
            Trace menu-run --field id=context-menu --field item=5
            Capture-CmBelowOcr last-date (Wait-CmNode 'Multi-line text') 48 @('--present', 'Sorted by date')

            # Reopen: Date checked, Name unchecked; run Name -> item=4 -> Sorted by name.
            Send-CmKey F10 @('Shift')
            $menu = Wait-CmMenu 'Rename'
            if ((Get-CmToggleState (Get-CmMenuItem $menu 'Date')) -cne 'On') { throw 'Expected Date ToggleState=On.' }
            if ((Get-CmToggleState (Get-CmMenuItem $menu 'Name')) -cne 'Off') { throw 'Expected Name ToggleState=Off.' }
            Send-CmKey Down; [void](Wait-CmFocus 'Name')
            Send-CmKey Return
            Wait-CmMenuAbsent
            [void](Wait-CmFocus -Identity $targetId)
            Trace menu-run --field id=context-menu --field item=4
            Capture-CmBelowOcr last-name (Wait-CmNode 'Multi-line text') 48 @('--present', 'Sorted by name')

            # Reopen: Name checked, Date unchecked; run Rename (item=0) in target's focus context.
            Send-CmKey F10 @('Shift')
            $menu = Wait-CmMenu 'Rename'
            if ((Get-CmToggleState (Get-CmMenuItem $menu 'Name')) -cne 'On') { throw 'Expected Name ToggleState=On.' }
            if ((Get-CmToggleState (Get-CmMenuItem $menu 'Date')) -cne 'Off') { throw 'Expected Date ToggleState=Off.' }
            [void](Wait-CmFocus 'Rename')
            Send-CmKey Return
            Wait-CmMenuAbsent
            [void](Wait-CmFocus -Identity $targetId)
            Trace menu-run --field id=context-menu --field item=0
            Capture-CmBelowOcr last-renamed (Wait-CmNode 'Multi-line text') 48 @('--present', 'Renamed')

            # Submenu via keyboard: End -> Share, Right -> Mail focused, Left -> Share focused.
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Rename')
            Send-CmKey End;   [void](Wait-CmFocus 'Share')
            Send-CmKey Right; [void](Wait-CmMenu 'Mail'); [void](Wait-CmFocus 'Mail')
            Send-CmKey Left;  Wait-CmMenuAbsent 'Mail'; [void](Wait-CmFocus 'Share')
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # Submenu via hover + diagonal move across Date to Mail -> click Mail -> Shared by mail.
            $tb = Get-CmRect (Wait-CmNode 'File actions' 'ControlType.Button').Current.BoundingRectangle
            [void](Click-CmPoint ($tb.x + 80) ([int]($tb.y + $tb.h / 2)) -Right)
            $menu = Wait-CmMenu 'Share'
            $shareEl = Get-CmMenuItem $menu 'Share'
            $dateEl = Get-CmMenuItem $menu 'Date'
            $sb = Get-CmRect $shareEl.Current.BoundingRectangle
            $db = Get-CmRect $dateEl.Current.BoundingRectangle
            [void](Move-CmCursor ([int]($sb.x + $sb.w / 2)) ([int]($sb.y + $sb.h / 2)))
            Start-Sleep -Milliseconds 250
            $sub = Wait-CmMenu 'Mail'
            Capture submenu-hover $script:yardWindow
            $mailEl = Get-CmMenuItem $sub 'Mail'
            $mb = Get-CmRect $mailEl.Current.BoundingRectangle
            $xs = [int[]]@(
                [int]($sb.x + $sb.w / 2),
                [int]($db.x + ($db.w * 3) / 4),
                [int]($mb.x + $mb.w / 2)
            )
            $ys = [int[]]@(
                [int]($sb.y + $sb.h / 2),
                [int]($db.y + $db.h / 2),
                [int]($mb.y + $mb.h / 2)
            )
            [CmInput]::MoveSequence($xs, $ys, 25)
            Start-Sleep -Milliseconds 220
            $sub = Wait-CmMenu 'Mail'
            Click-CmNode (Get-CmMenuItem $sub 'Mail')
            Wait-CmMenuAbsent
            Trace menu-run --field id=context-menu --field item=0 --minimum 2
            Capture-CmBelowOcr last-shared (Wait-CmNode 'Multi-line text') 48 @('--present', 'Shared by mail')

            Invoke-CmCheck trace menu-run-no-labels $homePath Rename Delete Name Date Share Mail
            Close-CmClean
        }

        cm-closing-and-focus {
            Start-Yard $feature.tour 1
            Trace context-menu-tour-init
            Fit-CmWindowToWorkArea

            $targetFocus = Tab-ToCmTarget 'File actions' 'ControlType.Button'
            $targetId = $targetFocus.identity

            # Escape closes menu and returns focus to targetId.
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Rename')
            Send-CmKey Escape
            Wait-CmMenuAbsent
            [void](Wait-CmFocus -Identity $targetId)
            Invoke-CmCheck trace closed-menu $homePath escape 1

            # Tab closes menu and returns focus to targetId.
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Rename')
            Send-CmKey Tab
            Wait-CmMenuAbsent
            [void](Wait-CmFocus -Identity $targetId)
            Invoke-CmCheck trace closed-menu $homePath tab 1

            # Shift+Tab closes menu and returns focus to targetId.
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Rename')
            Send-CmKey Tab @('Shift')
            Wait-CmMenuAbsent
            [void](Wait-CmFocus -Identity $targetId)
            Invoke-CmCheck trace closed-menu $homePath tab 2

            # Running an item returns focus to targetId.
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Rename')
            Send-CmKey Return
            Wait-CmMenuAbsent
            [void](Wait-CmFocus -Identity $targetId)
            Invoke-CmCheck trace closed-menu $homePath run 1

            # F6 closes menu (reason=focus-out).
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Rename')
            Send-CmKey F6
            Wait-CmMenuAbsent
            Invoke-CmCheck trace closed-menu $homePath focus-out 1

            # Click outside closes menu AND reaches what was clicked (Single-line text takes focus).
            $targetFocus = Tab-ToCmTarget 'File actions' 'ControlType.Button'
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Rename')
            $fb = Get-CmRect (Wait-CmNode 'Single-line text').Current.BoundingRectangle
            [void](Click-CmPoint ($fb.x + $fb.w - 40) ([int]($fb.y + $fb.h / 2)))
            Wait-CmMenuAbsent
            [void](Wait-CmFocus 'Single-line text')
            Invoke-CmCheck trace closed-menu $homePath outside 1

            Close-CmClean
        }

        cm-popover-and-overlays {
            Start-Yard $feature.tour 1
            Trace context-menu-tour-init
            Fit-CmWindowToWorkArea

            $winRect = Get-CmWindowRect
            $previewBtn = Wait-CmNode 'Preview' 'ControlType.Button'
            $pb = Get-CmRect $previewBtn.Current.BoundingRectangle
            $previewFocus = Tab-ToCmTarget 'Preview' 'ControlType.Button'
            $previewId = $previewFocus.identity

            # 1. Popover: open, >= 200px wide, placeholder visible, Tab in, type, Done -> focus returns.
            $origin = Capture-CmScreen before-popover
            Click-CmNode (Wait-CmNode 'Preview' 'ControlType.Button')
            Trace popover-open --field id=context-tour-popover
            $dlg = Wait-CmNode 'Preview' 'ControlType.Window'
            $dlgRect = Get-CmRect $dlg.Current.BoundingRectangle
            if ($dlgRect.w -lt 200) { throw "Expected Preview popover width >= 200px, got $($dlgRect.w)." }
            Start-Sleep -Milliseconds 150
            [void](Capture-CmScreen after-popover)
            $spec = (@{
                mode = 'popover'; origin = $origin; window = $winRect; trigger = $pb
                min_width = 190; min_height = 40; min_row_px = 140; min_col_px = 25
            } | ConvertTo-Json -Depth 5 -Compress)
            Invoke-CmCheck placement (Join-Path $caseDir before-popover.png) (Join-Path $caseDir after-popover.png) $spec
            Capture-CmElementOcr popover-placeholder (Wait-CmNode 'Preview text') @('--present', '\b\S?review text\b')

            Send-CmKey Tab
            [void](Wait-CmFocus 'Preview text')
            Type-CmText 'popcheck'
            Wait-CmValue 'Preview text' 'popcheck'
            Click-CmNode (Wait-CmNode 'Done' 'ControlType.Button')
            Wait-CmAbsent 'Preview' 'ControlType.Window'
            [void](Wait-CmFocus -Identity $previewId)

            # Open again, Escape closes and returns focus to Preview button.
            Click-CmNode (Wait-CmNode 'Preview' 'ControlType.Button')
            [void](Wait-CmNode 'Preview' 'ControlType.Window')
            Send-CmKey Escape
            Wait-CmAbsent 'Preview' 'ControlType.Window'
            [void](Wait-CmFocus -Identity $previewId)
            Invoke-CmCheck trace closed-popover $homePath escape 1

            # Open again, Tab past Done closes popover (focus-out).
            Click-CmNode (Wait-CmNode 'Preview' 'ControlType.Button')
            [void](Wait-CmNode 'Preview' 'ControlType.Window')
            Send-CmKey Tab; [void](Wait-CmFocus 'Preview text')
            Send-CmKey Tab; [void](Wait-CmFocus 'Done' 'ControlType.Button')
            Send-CmKey Tab
            Wait-CmAbsent 'Preview' 'ControlType.Window'
            Invoke-CmCheck trace closed-popover $homePath focus-out 1

            # 2. Menu above a popover: open Preview, type & select, right-click -> Copy, Escape, outside click.
            Click-CmNode (Wait-CmNode 'Preview' 'ControlType.Button')
            [void](Wait-CmNode 'Preview' 'ControlType.Window')
            Send-CmKey Tab
            $inputFocus = Wait-CmFocus 'Preview text'
            $inputId = $inputFocus.identity
            Type-CmText 'popcopy'
            Wait-CmValue 'Preview text' 'popcopy'
            Send-CmKey A @('Ctrl')
            Start-Sleep -Milliseconds 100
            $ib = Get-CmRect (Wait-CmNode 'Preview text').Current.BoundingRectangle
            [void](Click-CmPoint ($ib.x + 18) ([int]($ib.y + $ib.h / 2)) -Right)
            Trace menu-open --field id=text-context-menu --field via=pointer
            $menu = Wait-CmMenu 'Copy'
            [void](Wait-CmNode 'Preview' 'ControlType.Window')
            Capture menu-above-popover $script:yardWindow

            # Run Copy: menu closes, popover stays open and keeps its text.
            Click-CmNode (Get-CmMenuItem $menu 'Copy')
            Wait-CmMenuAbsent
            Trace menu-run --field id=text-context-menu --field item=3
            [void](Wait-CmNode 'Preview' 'ControlType.Window')
            Wait-CmValue 'Preview text' 'popcopy'

            # Open menu again, press Escape: ONLY menu closes, popover stays open, focus back in Preview text.
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Copy')
            Send-CmKey Escape
            Wait-CmMenuAbsent
            [void](Wait-CmNode 'Preview' 'ControlType.Window')
            [void](Wait-CmFocus -Identity $inputId)

            # Open menu again, click outside BOTH menu and popover -> both close.
            Send-CmKey F10 @('Shift')
            [void](Wait-CmMenu 'Copy')
            [void](Click-CmPoint ($winRect.x + $winRect.w - 30) ($winRect.y + 60))
            Wait-CmMenuAbsent
            Wait-CmAbsent 'Preview' 'ControlType.Window'

            # Prove Copy from Preview text placed 'popcopy' on clipboard.
            Click-CmNode (Wait-CmNode 'Single-line text')
            Start-Sleep -Milliseconds 100
            Send-CmKey V @('Ctrl')
            Wait-CmValue 'Single-line text' 'popcopy'

            # 3. One overlay: open menu -> click Preview -> menu closes, popover opens; right-click target -> popover closes, menu opens.
            Click-CmNode (Wait-CmNode 'Actions' 'ControlType.Button')
            [void](Wait-CmMenu 'Rename')
            Click-CmNode (Wait-CmNode 'Preview' 'ControlType.Button')
            Wait-CmMenuAbsent
            [void](Wait-CmNode 'Preview' 'ControlType.Window')
            $tb = Get-CmRect (Wait-CmNode 'File actions' 'ControlType.Button').Current.BoundingRectangle
            [void](Click-CmPoint ($tb.x + 80) ([int]($tb.y + $tb.h / 2)) -Right)
            Wait-CmAbsent 'Preview' 'ControlType.Window'
            [void](Wait-CmMenu 'Rename')
            Send-CmKey Escape
            Wait-CmMenuAbsent

            Invoke-CmCheck trace no-leaks $homePath popcheck popcopy
            Close-CmClean
        }

        cm-text-menu {
            Start-Yard $feature.tour 1
            Trace context-menu-tour-init
            Fit-CmWindowToWorkArea

            $winRect = Get-CmWindowRect
            $field = Wait-CmNode 'Single-line text'
            $fb = Get-CmRect $field.Current.BoundingRectangle

            # 1. Text menu states on empty field: Undo, Redo, Cut, Copy, Select All disabled; Paste enabled.
            [void](Click-CmPoint ($fb.x + 20) ([int]($fb.y + $fb.h / 2)) -Right)
            Trace menu-open --field id=text-context-menu --field via=pointer
            $menu = Wait-CmMenu 'Paste'
            foreach ($label in @('Undo', 'Redo', 'Cut', 'Copy', 'Select All')) {
                $it = Get-CmMenuItem $menu $label
                if ($it.Current.IsEnabled) { throw "Expected '$label' to be disabled on empty field (IsEnabled=true)." }
            }
            if (-not (Get-CmMenuItem $menu 'Paste').Current.IsEnabled) {
                throw "Expected 'Paste' to stay enabled on empty field."
            }
            Click-CmNode (Get-CmMenuItem $menu 'Cut')
            Start-Sleep -Milliseconds 100
            [void](Wait-CmMenu 'Paste')
            Invoke-CmCheck trace menu-run-count $homePath 0
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # 2. Single-line text: inside vs outside selection, Cut, Undo, Select All, Paste.
            Click-CmNode (Wait-CmNode 'Single-line text')
            Start-Sleep -Milliseconds 100
            Type-CmText 'amberquartz copperstone'
            Wait-CmValue 'Single-line text' 'amberquartz copperstone'
            Send-CmKey Home
            Send-CmKey Right @('Ctrl', 'Shift')
            Start-Sleep -Milliseconds 100

            # Right-click INSIDE selected 'amberquartz': Cut & Copy enabled.
            [void](Click-CmPoint ($fb.x + 24) ([int]($fb.y + $fb.h / 2)) -Right)
            $menu = Wait-CmMenu 'Cut'
            if (-not (Get-CmMenuItem $menu 'Cut').Current.IsEnabled) { throw 'Expected Cut enabled inside selection.' }
            if (-not (Get-CmMenuItem $menu 'Copy').Current.IsEnabled) { throw 'Expected Copy enabled inside selection.' }
            if (-not (Get-CmMenuItem $menu 'Select All').Current.IsEnabled) { throw 'Expected Select All enabled.' }

            # Cut (item=2) -> ' copperstone'.
            Click-CmNode (Get-CmMenuItem $menu 'Cut')
            Wait-CmMenuAbsent
            Trace menu-run --field id=text-context-menu --field item=2
            Wait-CmValue 'Single-line text' ' copperstone'

            # Undo (item=0) -> 'amberquartz copperstone'.
            [void](Click-CmPoint ($fb.x + 24) ([int]($fb.y + $fb.h / 2)) -Right)
            $menu = Wait-CmMenu 'Undo'
            if (-not (Get-CmMenuItem $menu 'Undo').Current.IsEnabled) { throw 'Expected Undo enabled after Cut.' }
            Click-CmNode (Get-CmMenuItem $menu 'Undo')
            Wait-CmMenuAbsent
            Trace menu-run --field id=text-context-menu --field item=0
            Wait-CmValue 'Single-line text' 'amberquartz copperstone'

            # Re-select 'amberquartz', right-click OUTSIDE selection -> selection clears, Cut & Copy disabled.
            Send-CmKey Home
            Send-CmKey Right @('Ctrl', 'Shift')
            Start-Sleep -Milliseconds 100
            [void](Click-CmPoint ($fb.x + 140) ([int]($fb.y + $fb.h / 2)) -Right)
            $menu = Wait-CmMenu 'Paste'
            if ((Get-CmMenuItem $menu 'Cut').Current.IsEnabled) { throw 'Expected Cut disabled outside selection.' }
            if ((Get-CmMenuItem $menu 'Copy').Current.IsEnabled) { throw 'Expected Copy disabled outside selection.' }
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # Select All (item=5) -> Paste (item=4) replaces with 'amberquartz'.
            [void](Click-CmPoint ($fb.x + 24) ([int]($fb.y + $fb.h / 2)) -Right)
            $menu = Wait-CmMenu 'Select All'
            Click-CmNode (Get-CmMenuItem $menu 'Select All')
            Wait-CmMenuAbsent
            Trace menu-run --field id=text-context-menu --field item=5
            Send-CmKey F10 @('Shift')
            $menu = Wait-CmMenu 'Paste'
            if (-not (Get-CmMenuItem $menu 'Cut').Current.IsEnabled) { throw 'Expected Cut enabled after Select All.' }
            Click-CmNode (Get-CmMenuItem $menu 'Paste')
            Wait-CmMenuAbsent
            Trace menu-run --field id=text-context-menu --field item=4
            Wait-CmValue 'Single-line text' 'amberquartz'

            # 3. Field padding: left and right padding clear selection and Paste inserts at start / end.
            Send-CmKey A @('Ctrl')
            Send-CmKey Back
            Type-CmText 'MARK'
            Send-CmKey A @('Ctrl')
            Send-CmKey C @('Ctrl')
            Start-Sleep -Milliseconds 100
            Type-CmText 'center'
            Wait-CmValue 'Single-line text' 'center'
            Send-CmKey A @('Ctrl')
            Start-Sleep -Milliseconds 100

            [void](Click-CmPoint ($fb.x - 4) ([int]($fb.y + $fb.h / 2)) -Right)
            $menu = Wait-CmMenu 'Paste'
            if ((Get-CmMenuItem $menu 'Cut').Current.IsEnabled) { throw 'Expected Cut disabled after left-padding right-click.' }
            Click-CmNode (Get-CmMenuItem $menu 'Paste')
            Wait-CmMenuAbsent
            Wait-CmValue 'Single-line text' 'MARKcenter'

            Send-CmKey A @('Ctrl')
            Start-Sleep -Milliseconds 100
            [void](Click-CmPoint ($fb.x + $fb.w + 4) ([int]($fb.y + $fb.h / 2)) -Right)
            $menu = Wait-CmMenu 'Paste'
            if ((Get-CmMenuItem $menu 'Cut').Current.IsEnabled) { throw 'Expected Cut disabled after right-padding right-click.' }
            Click-CmNode (Get-CmMenuItem $menu 'Paste')
            Wait-CmMenuAbsent
            Wait-CmValue 'Single-line text' 'MARKcenterMARK'

            # 4. Text menu by keyboard at caret far along Single-line text.
            Send-CmKey A @('Ctrl')
            Send-CmKey Back
            Type-CmText '0123456789012345678901234567890123456789'
            Wait-CmValue 'Single-line text' '0123456789012345678901234567890123456789'
            Start-Sleep -Milliseconds 150
            $origin = Capture-CmScreen before-caret-single
            Send-CmKey F10 @('Shift')
            Trace menu-open --field id=text-context-menu --field via=keyboard
            [void](Wait-CmMenu 'Paste')
            Start-Sleep -Milliseconds 150
            [void](Capture-CmScreen after-caret-single)
            $spec = (@{
                mode = 'caret-right'; origin = $origin; window = $winRect; field = $fb; min_offset_x = 100
            } | ConvertTo-Json -Depth 5 -Compress)
            Invoke-CmCheck placement (Join-Path $caseDir before-caret-single.png) (Join-Path $caseDir after-caret-single.png) $spec
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # 5. Multi-line text: keyboard at scrolled caret, then Cut, Undo, Select All, Copy, Paste.
            $area = Wait-CmNode 'Multi-line text'
            $ar = Get-CmRect $area.Current.BoundingRectangle
            Click-CmNode $area
            Start-Sleep -Milliseconds 100
            for ($ln = 1; $ln -le 7; $ln++) {
                Type-CmText "row$ln"
                Send-CmKey Return
            }
            Type-CmText 'row8 scrolled caret end'
            Start-Sleep -Milliseconds 150
            $origin = Capture-CmScreen before-caret-multi
            Send-CmKey F10 @('Shift')
            Trace menu-open --field id=text-context-menu --field via=keyboard --minimum 2
            [void](Wait-CmMenu 'Paste')
            Start-Sleep -Milliseconds 150
            [void](Capture-CmScreen after-caret-multi)
            $spec = (@{
                mode = 'caret-multiline'; origin = $origin; window = $winRect; field = $ar
            } | ConvertTo-Json -Depth 5 -Compress)
            Invoke-CmCheck placement (Join-Path $caseDir before-caret-multi.png) (Join-Path $caseDir after-caret-multi.png) $spec
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # Multi-line text items: Cut, Undo, Select All, Copy, Paste verified via UIA ValuePattern.
            Send-CmKey A @('Ctrl')
            Send-CmKey Back
            Type-CmText 'delta'
            Send-CmKey Return
            Type-CmText 'echo'
            Wait-CmValue 'Multi-line text' "delta`necho"

            Send-CmKey Home @('Shift')
            Start-Sleep -Milliseconds 100
            Send-CmKey F10 @('Shift')
            $menu = Wait-CmMenu 'Cut'
            Click-CmNode (Get-CmMenuItem $menu 'Cut')
            Wait-CmMenuAbsent
            Wait-CmValue 'Multi-line text' "delta`n"

            Send-CmKey F10 @('Shift')
            $menu = Wait-CmMenu 'Undo'
            Click-CmNode (Get-CmMenuItem $menu 'Undo')
            Wait-CmMenuAbsent
            Wait-CmValue 'Multi-line text' "delta`necho"

            Send-CmKey F10 @('Shift')
            $menu = Wait-CmMenu 'Select All'
            Click-CmNode (Get-CmMenuItem $menu 'Select All')
            Wait-CmMenuAbsent
            Send-CmKey F10 @('Shift')
            $menu = Wait-CmMenu 'Copy'
            Click-CmNode (Get-CmMenuItem $menu 'Copy')
            Wait-CmMenuAbsent
            Send-CmKey Right
            Send-CmKey Space
            Send-CmKey F10 @('Shift')
            $menu = Wait-CmMenu 'Paste'
            Click-CmNode (Get-CmMenuItem $menu 'Paste')
            Wait-CmMenuAbsent
            Wait-CmValue 'Multi-line text' "delta`necho delta`necho"

            Invoke-CmCheck trace no-leaks $homePath amberquartz copperstone MARK center 0123456789 scrolled delta echo
            Close-CmClean
        }

        cm-accessibility {
            Start-Yard $feature.tour 1
            Trace context-menu-tour-init
            Fit-CmWindowToWorkArea

            [void](Tab-ToCmTarget 'File actions' 'ControlType.Button')
            Send-CmKey F10 @('Shift')
            $menu = Wait-CmMenu 'Rename'

            $menuAria = [CmNativeUia]::ReadByProperty($script:yardHandle, [CmNativeUia]::ControlType, 50009, [CmNativeUia]::AriaRole)
            if ($menuAria[0] -cne 'menu') { throw "Expected UIA Menu AriaRole='menu', got '$($menuAria[0])'." }

            $rename = Get-CmMenuItem $menu 'Rename'
            if ($rename.Current.ControlType.ProgrammaticName -cne 'ControlType.MenuItem') {
                throw "Expected Rename ControlType.MenuItem, got $($rename.Current.ControlType.ProgrammaticName)."
            }
            if (-not $rename.Current.IsEnabled) { throw 'Expected Rename IsEnabled=true.' }
            [void](Wait-CmFocus 'Rename' 'ControlType.MenuItem')

            $del = Get-CmMenuItem $menu 'Delete'
            if ($del.Current.ControlType.ProgrammaticName -cne 'ControlType.MenuItem') {
                throw "Expected Delete ControlType.MenuItem, got $($del.Current.ControlType.ProgrammaticName)."
            }
            if ($del.Current.IsEnabled) { throw 'Expected disabled Delete IsEnabled=false in UIA.' }

            $nameItem = Get-CmMenuItem $menu 'Name'
            $dateItem = Get-CmMenuItem $menu 'Date'
            if ($nameItem.Current.ControlType.ProgrammaticName -cne 'ControlType.CheckBox') {
                throw "Expected Name ControlType.CheckBox (MenuItemCheckBox), got $($nameItem.Current.ControlType.ProgrammaticName)."
            }
            $nameAria = [CmNativeUia]::ReadByProperty($script:yardHandle, [CmNativeUia]::Name, 'Name', [CmNativeUia]::AriaRole)
            if ($nameAria[0] -cne 'menuitemcheckbox') {
                throw "Expected Name AriaRole='menuitemcheckbox', got '$($nameAria[0])'."
            }
            if ((Get-CmToggleState $nameItem) -cne 'On') { throw 'Expected Name ToggleState=On.' }
            if ((Get-CmToggleState $dateItem) -cne 'Off') { throw 'Expected Date ToggleState=Off.' }

            $share = Get-CmMenuItem $menu 'Share'
            if ($share.Current.ControlType.ProgrammaticName -cne 'ControlType.MenuItem') {
                throw "Expected Share ControlType.MenuItem, got $($share.Current.ControlType.ProgrammaticName)."
            }

            # Moving selection moves UIA keyboard focus to Name.
            Send-CmKey Down
            [void](Wait-CmFocus 'Name' 'ControlType.CheckBox')
            Send-CmKey Escape
            Wait-CmMenuAbsent

            # Open Preview popover and verify Dialog (UIA Window with AriaRole='dialog' named 'Preview').
            Click-CmNode (Wait-CmNode 'Preview' 'ControlType.Button')
            $dlg = Wait-CmNode 'Preview' 'ControlType.Window'
            $dlgProps = [CmNativeUia]::ReadByProperty($script:yardHandle, [CmNativeUia]::ControlType, 50032, [CmNativeUia]::Name, [CmNativeUia]::AriaRole)
            Driver-Log "Preview popover UIA dialog: Name='$($dlgProps[0])' AriaRole='$($dlgProps[1])' Bounds=$($dlg.Current.BoundingRectangle)"
            if ($dlgProps[0] -cne 'Preview' -or $dlgProps[1] -cne 'dialog') {
                throw "Expected Preview popover UIA Window with Name='Preview' AriaRole='dialog', got Name='$($dlgProps[0])' AriaRole='$($dlgProps[1])'."
            }
            Send-CmKey Escape
            Wait-CmAbsent 'Preview' 'ControlType.Window'

            Close-CmClean
        }

        default { throw "Unknown context-menu case '$Name'" }
    }
}

function Run-FeatureCase([string]$Name) {
    if ($Name -ceq 'cm-show-context-menu') {
        $dir = Join-Path $results $Name
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
        Write-Result $dir BLOCKED "AccessKit at YARD's pin (accesskit_windows 0.34.0) does not forward Action::ShowContextMenu to UIA; use Shift+F10 or the Menu key."
    } else {
        [void](Run-Case $Name { Run-CmCase $Name })
    }
}
