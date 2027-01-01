$ambChecks = Join-Path $PSScriptRoot checks.py

if (-not ('AmbNative' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading;

public static class AmbNative {
    const uint INPUT_KEYBOARD = 1;
    const uint KEYEVENTF_EXTENDEDKEY = 0x0001;
    const uint KEYEVENTF_KEYUP = 0x0002;
    const uint KEYEVENTF_UNICODE = 0x0004;
    const uint SPI_GETKEYBOARDCUES = 0x100A;
    const uint SPI_SETKEYBOARDCUES = 0x100B;
    const uint SPIF_UPDATEINIFILE = 0x01;
    const uint SPIF_SENDCHANGE = 0x02;
    const uint WM_CLOSE = 0x0010;
    const uint WM_INPUTLANGCHANGEREQUEST = 0x0050;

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
    [StructLayout(LayoutKind.Sequential)]
    struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    struct POINT { public int X, Y; }

    [DllImport("user32.dll", SetLastError = true)]
    static extern uint SendInput(uint count, Input[] inputs, int size);
    [DllImport("user32.dll")]
    static extern uint MapVirtualKeyW(uint code, uint mapType);
    [DllImport("user32.dll")]
    public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool MoveWindow(IntPtr hWnd, int x, int y, int width, int height, bool repaint);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetClientRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool ClientToScreen(IntPtr hWnd, ref POINT point);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool PostMessageW(IntPtr hWnd, uint msg, UIntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool SystemParametersInfoW(uint action, uint param, out int value, uint winIni);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool SystemParametersInfoW(uint action, uint param, IntPtr value, uint winIni);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern IntPtr LoadKeyboardLayoutW(string klid, uint flags);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool UnloadKeyboardLayout(IntPtr hkl);
    [DllImport("user32.dll")]
    static extern int GetKeyboardLayoutList(int nBuff, [Out] IntPtr[] lpList);

    static bool IsExtended(ushort vk) {
        return vk == 0x21 || vk == 0x22 || vk == 0x23 || vk == 0x24 ||
               vk == 0x25 || vk == 0x26 || vk == 0x27 || vk == 0x28 ||
               vk == 0x2D || vk == 0x2E || vk == 0x5D || vk == 0xA3 || vk == 0xA5;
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
        Thread.Sleep(55);
    }

    public static void TapModifier(ushort[] modifiers) {
        foreach (ushort m in modifiers) {
            var down = new Input[] { KeyEvent(m, false) };
            if (SendInput(1, down, Marshal.SizeOf(typeof(Input))) != 1)
                throw new System.ComponentModel.Win32Exception();
        }
        Thread.Sleep(60);
        for (int i = modifiers.Length - 1; i >= 0; i--) {
            var up = new Input[] { KeyEvent(modifiers[i], true) };
            if (SendInput(1, up, Marshal.SizeOf(typeof(Input))) != 1)
                throw new System.ComponentModel.Win32Exception();
        }
        Thread.Sleep(60);
    }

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

    public static bool GetKeyboardCues() {
        int val = 0;
        if (!SystemParametersInfoW(SPI_GETKEYBOARDCUES, 0, out val, 0))
            throw new System.ComponentModel.Win32Exception();
        return val != 0;
    }

    public static bool SetKeyboardCues(bool enabled) {
        return SystemParametersInfoW(
            SPI_SETKEYBOARDCUES,
            0,
            enabled ? new IntPtr(1) : IntPtr.Zero,
            SPIF_UPDATEINIFILE | SPIF_SENDCHANGE
        );
    }

    public static void CloseWindow(IntPtr hwnd) {
        PostMessageW(hwnd, WM_CLOSE, UIntPtr.Zero, IntPtr.Zero);
    }

    public static bool RequestLayout(IntPtr hwnd, IntPtr hkl) {
        return PostMessageW(hwnd, WM_INPUTLANGCHANGEREQUEST, UIntPtr.Zero, hkl);
    }

    public static IntPtr[] ListLayouts() {
        int count = GetKeyboardLayoutList(0, null);
        if (count <= 0) return new IntPtr[0];
        var list = new IntPtr[count];
        int filled = GetKeyboardLayoutList(count, list);
        if (filled <= 0) return new IntPtr[0];
        if (filled == count) return list;
        var trimmed = new IntPtr[filled];
        Array.Copy(list, trimmed, filled);
        return trimmed;
    }
}
'@ -ReferencedAssemblies System.Drawing
}

if (-not ('AmbNativeUia' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class AmbNativeUia {
    public const int Name = 30005;
    public const int AriaRole = 30101;
    public const int PositionInSet = 30152;
    public const int SizeOfSet = 30153;
    const int Descendants = 4;

    public static object[] ReadByName(IntPtr hwnd, string name, params int[] properties) {
        var clsid = new Guid("ff48dba4-60ef-4201-aa87-54103eef594e");
        var client = (IAutomation)Activator.CreateInstance(Type.GetTypeFromCLSID(clsid));
        var window = client.ElementFromHandle(hwnd);
        var condition = client.CreatePropertyCondition(Name, name);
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

$ambVk = @{
    Back = 0x08; Tab = 0x09; Return = 0x0D; Escape = 0x1B; Space = 0x20
    End = 0x23; Home = 0x24; Left = 0x25; Up = 0x26; Right = 0x27; Down = 0x28
    A = 0x41; C = 0x43; K = 0x4B; P = 0x50; Q = 0x51; R = 0x52; V = 0x56
    F4 = 0x73; F6 = 0x75; F10 = 0x79
    Shift = 0x10; Ctrl = 0x11; LAlt = 0xA4; RAlt = 0xA5; LCtrl = 0xA2
}

function Send-AmbKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$ambVk[$_] })
    [AmbNative]::SendChord($mods, [UInt16]$ambVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Send-AmbModifierTap([string[]]$Modifiers) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$ambVk[$_] })
    [AmbNative]::TapModifier($mods)
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-AmbCheck {
    $ErrorActionPreference = 'Continue'
    $argv = @($args)
    for ($i = 0; $i -lt $argv.Count; $i++) {
        $s = [string]$argv[$i]
        if ($s.StartsWith('{') -or $s.StartsWith('[')) {
            $argv[$i] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($s))
        }
    }
    $output = & python $ambChecks @argv 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Get-AmbCheckStdout {
    $ErrorActionPreference = 'Continue'
    $output = & python $ambChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    return ($output -join "`n").Trim()
}

function Get-AmbScale {
    $dpi = [DesktopInput]::GetDpiForWindow($script:yardHandle)
    if ($dpi -le 0) { return 1.0 }
    return ($dpi / 96.0)
}

function Get-AmbRect($Bounds) {
    @{
        x = [int]$Bounds.X
        y = [int]$Bounds.Y
        w = [int]$Bounds.Width
        h = [int]$Bounds.Height
    }
}

function Get-AmbWindowRect {
    $r = [AmbNative]::GetOuterRect($script:yardHandle)
    return @{ x = [int]$r.X; y = [int]$r.Y; w = [int]$r.Width; h = [int]$r.Height }
}

function Set-AmbWindowBox([int]$LogicalW, [int]$LogicalH, [int]$OffsetX = 40, [int]$OffsetY = 40) {
    $scale = Get-AmbScale
    $wa = [System.Windows.Forms.Screen]::FromHandle($script:yardHandle).WorkingArea
    $outer = [AmbNative]::GetOuterRect($script:yardHandle)
    $client = [AmbNative]::GetClientScreenRect($script:yardHandle)
    $extraW = [Math]::Max(0, $outer.Width - $client.Width)
    $extraH = [Math]::Max(0, $outer.Height - $client.Height)
    $targetW = [Math]::Min($wa.Width - 20, [int][Math]::Round($LogicalW * $scale) + $extraW)
    $targetH = [Math]::Min($wa.Height - 20, [int][Math]::Round($LogicalH * $scale) + $extraH)
    $x = [Math]::Min($wa.Right - $targetW - 4, $wa.X + $OffsetX)
    $y = [Math]::Min($wa.Bottom - $targetH - 4, $wa.Y + $OffsetY)
    $x = [Math]::Max($wa.X + 4, $x)
    $y = [Math]::Max($wa.Y + 4, $y)
    if (-not [AmbNative]::MoveWindow($script:yardHandle, $x, $y, $targetW, $targetH, $true)) {
        throw "MoveWindow($x,$y,$targetW,$targetH) failed."
    }
    Start-Sleep -Milliseconds 300
    Focus-Window $script:yardHandle
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    Driver-Log "Sized YARD window to ($x,$y ${targetW}x${targetH}) (logical ${LogicalW}x${LogicalH}, scale=$scale, workArea=$($wa.X),$($wa.Y) $($wa.Width)x$($wa.Height))."
}

function Clamp-AmbPoint([int]$X, [int]$Y) {
    $w = Get-AmbWindowRect
    $cx = [Math]::Max($w.x + 2, [Math]::Min($w.x + $w.w - 3, $X))
    $cy = [Math]::Max($w.y + 2, [Math]::Min($w.y + $w.h - 3, $Y))
    return @{ x = $cx; y = $cy }
}

function Move-AmbCursor([int]$X, [int]$Y) {
    $p = Clamp-AmbPoint $X $Y
    if (-not [AmbNative]::SetCursorPos($p.x, $p.y)) { throw "SetCursorPos($($p.x), $($p.y)) failed" }
    return $p
}

function Click-AmbPoint([int]$X, [int]$Y, [switch]$Right) {
    Focus-Window $script:yardHandle
    $p = Clamp-AmbPoint $X $Y
    [DesktopInput]::ClickWithSendInput($p.x, $p.y, $Right.IsPresent)
    [System.Windows.Forms.Application]::DoEvents()
    return $p
}

function DoubleClick-AmbPoint([int]$X, [int]$Y) {
    Focus-Window $script:yardHandle
    $p = Clamp-AmbPoint $X $Y
    [DesktopInput]::ClickWithSendInput($p.x, $p.y, $false)
    Start-Sleep -Milliseconds 60
    [DesktopInput]::ClickWithSendInput($p.x, $p.y, $false)
    Start-Sleep -Milliseconds 120
    [System.Windows.Forms.Application]::DoEvents()
}

function Find-AmbNode([string]$Name = '', [string]$ControlType = '') {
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

function Wait-AmbNode([string]$Name = '', [string]$ControlType = '', [int]$Seconds = 8) {
    Wait-Observation "UIA node (name='$Name' type='$ControlType')" {
        Find-AmbNode -Name $Name -ControlType $ControlType
    } $Seconds
}

function Wait-AmbAbsent([string]$Name = '', [string]$ControlType = '', [int]$Seconds = 8) {
    $null = Wait-Observation "absence of UIA node (name='$Name' type='$ControlType')" {
        $null -eq (Find-AmbNode -Name $Name -ControlType $ControlType)
    } $Seconds
}

function Find-AmbMenuBar([string]$ExpectedName = '', [int]$ExpectedCount = -1) {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen) { continue }
            if ($c.ControlType.ProgrammaticName -cne 'ControlType.MenuBar') { continue }
            if ($ExpectedName -and $c.Name -cne $ExpectedName) { continue }
            $items = [System.Collections.Generic.List[object]]::new()
            for ($child = $walker.GetFirstChild($el); $child; $child = $walker.GetNextSibling($child)) {
                $items.Add($child)
            }
            if ($ExpectedCount -ge 0 -and $items.Count -ne $ExpectedCount) { continue }
            return @{ bar = $el; items = $items.ToArray() }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    return $null
}

function Wait-AmbMenuBar([string]$ExpectedName = '', [int]$ExpectedCount = -1, [int]$Seconds = 8) {
    Wait-Observation "UIA MenuBar (name='$ExpectedName' count=$ExpectedCount)" {
        Find-AmbMenuBar -ExpectedName $ExpectedName -ExpectedCount $ExpectedCount
    } $Seconds
}

function Find-AmbMenu([string]$ContainsItem = '') {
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
            return @{ menu = $el; items = $items.ToArray() }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    return $null
}

function Wait-AmbMenu([string]$ContainsItem = '', [int]$Seconds = 8) {
    Wait-Observation "UIA Menu (contains='$ContainsItem')" {
        Find-AmbMenu -ContainsItem $ContainsItem
    } $Seconds
}

function Wait-AmbMenuAbsent([string]$ContainsItem = '', [int]$Seconds = 8) {
    $null = Wait-Observation "absence of UIA Menu (contains='$ContainsItem')" {
        $null -eq (Find-AmbMenu -ContainsItem $ContainsItem)
    } $Seconds
}

function Click-AmbElement($El, [switch]$Right) {
    $b = $El.Current.BoundingRectangle
    if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0) {
        throw "Empty bounds for '$($El.Current.Name)'"
    }
    return (Click-AmbPoint ([int]($b.X + $b.Width / 2)) ([int]($b.Y + $b.Height / 2)) -Right:$Right)
}

function Hover-AmbElement($El) {
    $b = $El.Current.BoundingRectangle
    if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0) {
        throw "Empty bounds for hover '$($El.Current.Name)'"
    }
    return (Move-AmbCursor ([int]($b.X + $b.Width / 2)) ([int]($b.Y + $b.Height / 2)))
}

function Get-AmbFocusInfo {
    $el = [System.Windows.Automation.AutomationElement]::FocusedElement
    if (-not $el) { return $null }
    try {
        $c = $el.Current
        $rid = [string]::Join('.', $el.GetRuntimeId())
        return @{
            element = $el
            identity = $rid
            name = $c.Name
            controlType = $c.ControlType.ProgrammaticName
        }
    } catch [System.Windows.Automation.ElementNotAvailableException] {
        return $null
    }
}

function Wait-AmbFocus([string]$Name = '', [string]$Identity = '', [string]$ControlType = '', [int]$Seconds = 6) {
    $lastFocus = $null
    try {
        Wait-Observation "UIA focus (name='$Name' type='$ControlType' id='$Identity')" {
            $f = Get-AmbFocusInfo
            if (-not $f) { return $null }
            $lastFocus = $f
            if ($Name -and $f.name -cne $Name) { return $null }
            if ($ControlType -and $f.controlType -cne $ControlType) { return $null }
            if ($Identity -and $f.identity -cne $Identity) { return $null }
            return $f
        } $Seconds
    } catch {
        if ($lastFocus) {
            Driver-Log "Last UIA focus on timeout: name='$($lastFocus.name)' type='$($lastFocus.controlType)' id='$($lastFocus.identity)'"
        } else {
            Driver-Log 'Last UIA focus on timeout: <null>'
        }
        throw
    }
}

function Get-AmbEditValue($EditEl) {
    $vp = Get-Pattern $EditEl ([System.Windows.Automation.ValuePattern]::Pattern)
    if ($vp) { return $vp.Current.Value }
    $tp = Get-Pattern $EditEl ([System.Windows.Automation.TextPattern]::Pattern)
    if ($tp) { return $tp.DocumentRange.GetText(-1) }
    throw "Edit element '$($EditEl.Current.Name)' exposes neither ValuePattern nor TextPattern."
}

function Capture-AmbWindow([string]$Name) {
    $w = Get-AmbWindowRect
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $rect = [Drawing.Rectangle]::Intersect($screen, [Drawing.Rectangle]::new($w.x, $w.y, $w.w, $w.h))
    if ($rect.Width -le 0 -or $rect.Height -le 0) { throw "Empty window capture rect for $Name" }
    $bitmap = [Drawing.Bitmap]::new($rect.Width, $rect.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($rect.Location, [Drawing.Point]::Empty, $rect.Size)
        $bitmap.Save((Join-Path $caseDir "$Name.png"), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
    return @{ x = [int]$rect.X; y = [int]$rect.Y; w = [int]$rect.Width; h = [int]$rect.Height }
}

function Capture-AmbBelow([string]$Image, $El, [int]$Height = 56) {
    $b = $El.Current.BoundingRectangle
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $raw = [Drawing.Rectangle]::new([int]$b.X - 4, [int]($b.Y + $b.Height + 2), [int]$b.Width + 8, $Height)
    $rect = [Drawing.Rectangle]::Intersect($screen, $raw)
    if ($rect.Width -le 0 -or $rect.Height -le 0) { throw "Empty crop rect for $Image" }
    $bitmap = [Drawing.Bitmap]::new($rect.Width, $rect.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($rect.Location, [Drawing.Point]::Empty, $rect.Size)
        $scaled = [Drawing.Bitmap]::new($rect.Width * 2, $rect.Height * 2)
        $sg = [Drawing.Graphics]::FromImage($scaled)
        try {
            $sg.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $sg.DrawImage($bitmap, 0, 0, $scaled.Width, $scaled.Height)
            $scaled.Save((Join-Path $caseDir "$Image.png"), [Drawing.Imaging.ImageFormat]::Png)
        } finally {
            $sg.Dispose()
            $scaled.Dispose()
        }
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

function Wait-AmbRunsOcr([string]$Image, [string]$Pattern) {
    $heading = Wait-AmbNode -Name 'Sample commands'
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Capture-AmbBelow $Image $heading 56
        try {
            Invoke-AmbCheck ocr $tesseract (Join-Path $caseDir "$Image.png") --psm 6 --present $Pattern
            return
        } catch {
            $last = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 8)
    throw $last
}

function Assert-AmbBarGeometry($BarInfo, [string[]]$ExpectedNames) {
    $win = Get-AmbWindowRect
    $scale = Get-AmbScale
    $items = @($BarInfo.items | ForEach-Object {
        @{ name = $_.Current.Name; bounds = (Get-AmbRect $_.Current.BoundingRectangle) }
    })
    $mid = $win.x + ($win.w / 2.0)
    $leftCaps = [System.Collections.Generic.List[object]]::new()
    $rightCaps = [System.Collections.Generic.List[object]]::new()
    foreach ($capName in @('Minimize', 'Maximize', 'Restore', 'Close')) {
        $cap = Find-AmbNode -Name $capName -ControlType 'ControlType.Button'
        if ($cap) {
            $r = Get-AmbRect $cap.Current.BoundingRectangle
            if ($r.w -gt 0 -and $r.h -gt 0) {
                if ($r.x -lt $mid) { $leftCaps.Add($r) } else { $rightCaps.Add($r) }
            }
        }
    }
    $spec = @{
        window = $win
        items = $items
        expected_names = $ExpectedNames
        left_captions = $leftCaps.ToArray()
        right_captions = $rightCaps.ToArray()
        scale = $scale
    } | ConvertTo-Json -Depth 6 -Compress
    Invoke-AmbCheck bar-geometry $spec
}

function Find-AmbMenuItem($MenuObj, [string]$Name) {
    foreach ($it in $MenuObj.items) {
        if ($it.Current.Name -ceq $Name) { return $it }
    }
    $names = ($MenuObj.items | ForEach-Object { $_.Current.Name }) -join ', '
    throw "Menu item '$Name' not found; items=[$names]"
}

function Assert-AmbNoLabels([string]$HomePath) {
    Invoke-AmbCheck trace no-labels $HomePath `
        'Review' '&Review' 'Run Sample' 'Unavailable Command' 'Run Nested Sample' `
        'Unavailable' 'Select and copy this text' 'Switch to Vietnamese' `
        'New Window' 'Close Window' 'Select All'
}

function Get-AmbYardWindows {
    # EnumWindows also includes visible tooltip and helper HWNDs owned by the process.
    foreach ($handle in [DesktopInput]::TopLevelWindows([uint32]$script:app.Id)) {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
        if ($window.Current.ClassName -ceq 'Zed::Window') { $handle }
    }
}

function Close-AmbAllWindows {
    if (-not $script:app) { return }
    try {
        $script:app.Refresh()
        if ($script:app.HasExited) { return }
        $wins = [DesktopInput]::TopLevelWindowsOfClass([uint32]$script:app.Id, 'Zed::Window')
        foreach ($h in $wins) {
            [AmbNative]::CloseWindow($h)
        }
        if (-not $script:app.WaitForExit(10000)) {
            $script:app.Kill()
            [void]$script:app.WaitForExit(5000)
        }
    } catch {
        Driver-Log "Close-AmbAllWindows warning: $_"
    }
}

function Reactivate-AmbWindow {
    # Show and activate a brief WinForms window so YARD genuinely loses and regains Win32 activation.
    $dummy = New-Object System.Windows.Forms.Form
    $dummy.Text = 'yard-reactivate-helper'
    $dummy.Width = 180
    $dummy.Height = 80
    $dummy.StartPosition = [System.Windows.Forms.FormStartPosition]::Manual
    $wa = [System.Windows.Forms.Screen]::FromHandle($script:yardHandle).WorkingArea
    $dummy.Location = New-Object System.Drawing.Point ($wa.Right - 200), ($wa.Bottom - 100)
    try {
        $dummy.Show()
        $dummy.Activate()
        [DesktopInput]::TryForeground($dummy.Handle)
        [System.Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 200
    } finally {
        $dummy.Close()
        $dummy.Dispose()
    }
    Start-Sleep -Milliseconds 150
    Focus-Window $script:yardHandle
    [System.Windows.Forms.Application]::DoEvents()
    Start-Sleep -Milliseconds 300
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $homePath = Join-Path $caseDir home
        switch ($Name) {
            amb-inactive {
                Start-Yard $feature.tour ''
                Set-AmbWindowBox 1000 640
                Start-Sleep -Milliseconds 350
                if (Find-AmbNode -Name 'Switch to Vietnamese' -ControlType 'ControlType.Button') {
                    throw 'Inactive APP_MENU_BAR_TOUR exposed Switch to Vietnamese.'
                }
                if (Find-AmbNode -Name 'Review' -ControlType 'ControlType.MenuItem') {
                    throw 'Inactive APP_MENU_BAR_TOUR exposed Review menu.'
                }
                if (Find-AmbNode -Name 'Unavailable' -ControlType 'ControlType.MenuItem') {
                    throw 'Inactive APP_MENU_BAR_TOUR exposed Unavailable menu.'
                }
                $bar = Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 6
                Assert-AmbBarGeometry $bar @('yard', 'File', 'Edit', 'View', 'Window', 'Help')
                [void](Capture-AmbWindow inactive)
                Invoke-AmbCheck trace inactive $homePath
                Assert-AmbNoLabels $homePath
                Close-AmbAllWindows
            }

            amb-bar-pointer-items {
                Start-Yard $feature.tour '1'
                Trace app-menu-bar-tour-init
                Set-AmbWindowBox 1000 640 80 60

                $bar = Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 8
                Assert-AmbBarGeometry $bar @('yard', 'File', 'Edit', 'View', 'Window', 'Help', 'Review', 'Unavailable')
                Trace menu-bar-build --field menus=8 --field collapsed=False
                [void](Capture-AmbWindow bar-wide)

                # Click Review -> opens; second click -> closes (toggle).
                $reviewBtn = Wait-AmbNode -Name 'Review' -ControlType 'ControlType.MenuItem'
                [void](Click-AmbElement $reviewBtn)
                Trace menu-bar-enter --field via=pointer
                Trace menu-open --field id=app-menu-6 --field via=pointer
                $menu = Wait-AmbMenu 'Run Sample'
                $runSample = Find-AmbMenuItem $menu 'Run Sample'
                $tp = Get-Pattern $runSample ([System.Windows.Automation.TogglePattern]::Pattern)
                if (-not $tp -or $tp.Current.ToggleState -ne [System.Windows.Automation.ToggleState]::On) {
                    throw "Expected Run Sample checked (ToggleState=On), got $tp"
                }
                $unavailCmd = Find-AmbMenuItem $menu 'Unavailable Command'
                if ($unavailCmd.Current.IsEnabled) {
                    throw 'Expected Unavailable Command IsEnabled=false.'
                }
                [void](Find-AmbMenuItem $menu 'Samples')
                # Pointer open starts with no row highlighted: Enter does nothing; Down selects first row.
                $f = Get-AmbFocusInfo
                if ($f -and ($menu.items | Where-Object { ($_.GetRuntimeId() -join '.') -ceq $f.identity })) {
                    throw "Expected no menu row focused after pointer open, got $($f | ConvertTo-Json -Compress)"
                }
                Send-AmbKey Return
                [void](Wait-AmbMenu 'Run Sample')
                Send-AmbKey Down
                [void](Wait-AmbFocus -Name 'Run Sample')
                [void](Capture-AmbWindow review-open)

                [void](Click-AmbElement $reviewBtn)
                Wait-AmbMenuAbsent
                Invoke-AmbCheck trace closed-menu $homePath toggle 1
                Invoke-AmbCheck trace left-bar $homePath toggle 1

                # Click File -> hover Edit switches -> hover Review switches -> click Run Sample -> count=1.
                $fileBtn = Wait-AmbNode -Name 'File' -ControlType 'ControlType.MenuItem'
                $editBtn = Wait-AmbNode -Name 'Edit' -ControlType 'ControlType.MenuItem'
                $reviewBtn = Wait-AmbNode -Name 'Review' -ControlType 'ControlType.MenuItem'
                [void](Click-AmbElement $fileBtn)
                Trace menu-open --field id=app-menu-1 --field via=pointer
                [void](Wait-AmbMenu 'New Window')

                [void](Hover-AmbElement $editBtn)
                Trace menu-open --field id=app-menu-2 --field via=hover
                [void](Wait-AmbMenu 'Copy')

                [void](Hover-AmbElement $reviewBtn)
                Trace menu-open --field id=app-menu-6 --field via=hover
                $menu = Wait-AmbMenu 'Run Sample'
                [void](Click-AmbElement (Find-AmbMenuItem $menu 'Run Sample'))
                Wait-AmbMenuAbsent
                Trace menu-run --field id=app-menu-6 --field item=0
                Invoke-AmbCheck trace left-bar $homePath run 1
                Wait-AmbRunsOcr runs-1 'Sample runs:\s*1'

                # Open Review -> hover Samples -> click Run Nested Sample -> count=2.
                $reviewBtn = Wait-AmbNode -Name 'Review' -ControlType 'ControlType.MenuItem'
                [void](Click-AmbElement $reviewBtn)
                $menu = Wait-AmbMenu 'Samples'
                [void](Hover-AmbElement (Find-AmbMenuItem $menu 'Samples'))
                $sub = Wait-AmbMenu 'Run Nested Sample'
                [void](Click-AmbElement (Find-AmbMenuItem $sub 'Run Nested Sample'))
                Wait-AmbMenuAbsent
                Wait-AmbRunsOcr runs-2 'Sample runs:\s*2'

                # Click disabled Unavailable -> does not open.
                $unavailBtn = Wait-AmbNode -Name 'Unavailable' -ControlType 'ControlType.MenuItem'
                if ($unavailBtn.Current.IsEnabled) { throw 'Expected Unavailable menu IsEnabled=false.' }
                [void](Click-AmbElement $unavailBtn)
                Start-Sleep -Milliseconds 300
                Wait-AmbMenuAbsent

                # Dragging File menu never drags the window.
                $beforeWin = Get-AmbWindowRect
                $fb = (Wait-AmbNode -Name 'File' -ControlType 'ControlType.MenuItem').Current.BoundingRectangle
                $fx0 = [int]($fb.X + $fb.Width / 2)
                $fy0 = [int]($fb.Y + $fb.Height / 2)
                [DesktopInput]::Drag($fx0, $fy0, $fx0 + 120, $fy0 + 60)
                Start-Sleep -Milliseconds 200
                $afterWin = Get-AmbWindowRect
                if ([Math]::Abs($afterWin.x - $beforeWin.x) -gt 3 -or [Math]::Abs($afterWin.y - $beforeWin.y) -gt 3) {
                    throw "Dragging File menu moved window: before=$($beforeWin | ConvertTo-Json -Compress) after=$($afterWin | ConvertTo-Json -Compress)"
                }
                Driver-Log "Verified dragging File menu did not move window."
                Send-AmbKey Escape
                Wait-AmbMenuAbsent

                # Dragging empty title bar moves the window.
                $beforeWin = Get-AmbWindowRect
                $ub = (Wait-AmbNode -Name 'Unavailable' -ControlType 'ControlType.MenuItem').Current.BoundingRectangle
                $minBtn = Find-AmbNode -Name 'Minimize' -ControlType 'ControlType.Button'
                $rightLimit = if ($minBtn) { [int]$minBtn.Current.BoundingRectangle.X } else { $beforeWin.x + $beforeWin.w - 160 }
                $emptyX = [int]((($ub.X + $ub.Width) + $rightLimit) / 2)
                $emptyY = [int]($ub.Y + $ub.Height / 2)
                [DesktopInput]::Drag($emptyX, $emptyY, $emptyX + 100, $emptyY + 50)
                Start-Sleep -Milliseconds 250
                $afterWin = Get-AmbWindowRect
                if ([Math]::Abs($afterWin.x - $beforeWin.x) -lt 30 -and [Math]::Abs($afterWin.y - $beforeWin.y) -lt 20) {
                    throw "Dragging empty title bar did not move window: before=$($beforeWin | ConvertTo-Json -Compress) after=$($afterWin | ConvertTo-Json -Compress)"
                }
                Driver-Log "Verified empty title bar drag moved window: ($($beforeWin.x),$($beforeWin.y)) -> ($($afterWin.x),$($afterWin.y))."

                # Double-click empty title bar maximizes and restores.
                $ub = (Wait-AmbNode -Name 'Unavailable' -ControlType 'ControlType.MenuItem').Current.BoundingRectangle
                $curWin = Get-AmbWindowRect
                $minBtn = Find-AmbNode -Name 'Minimize' -ControlType 'ControlType.Button'
                $rightLimit = if ($minBtn) { [int]$minBtn.Current.BoundingRectangle.X } else { $curWin.x + $curWin.w - 160 }
                $emptyX = [int]((($ub.X + $ub.Width) + $rightLimit) / 2)
                $emptyY = [int]($ub.Y + $ub.Height / 2)
                DoubleClick-AmbPoint $emptyX $emptyY
                Start-Sleep -Milliseconds 300
                $maxWin = Get-AmbWindowRect
                if ($maxWin.w -le $curWin.w + 80 -and $maxWin.h -le $curWin.h + 80) {
                    throw "Double-click empty title bar did not maximize: before=$($curWin | ConvertTo-Json -Compress) after=$($maxWin | ConvertTo-Json -Compress)"
                }
                Driver-Log "Verified empty title bar double-click maximized window ($($curWin.w)x$($curWin.h) -> $($maxWin.w)x$($maxWin.h))."
                $ub = (Wait-AmbNode -Name 'Unavailable' -ControlType 'ControlType.MenuItem').Current.BoundingRectangle
                $minBtn = Find-AmbNode -Name 'Minimize' -ControlType 'ControlType.Button'
                $rightLimit = if ($minBtn) { [int]$minBtn.Current.BoundingRectangle.X } else { $maxWin.x + $maxWin.w - 160 }
                $emptyX = [int]((($ub.X + $ub.Width) + $rightLimit) / 2)
                $emptyY = [int]($ub.Y + $ub.Height / 2)
                DoubleClick-AmbPoint $emptyX $emptyY
                Start-Sleep -Milliseconds 250

                Invoke-AmbCheck trace menu-open-ids $homePath
                Assert-AmbNoLabels $homePath
                Close-AmbAllWindows
            }

            amb-availability-redraw-overlays {
                Start-Yard $feature.tour '1'
                Trace app-menu-bar-tour-init
                Set-AmbWindowBox 1000 640 80 60

                # 1. Before clicking text field: Cut, Copy, Paste are disabled.
                $editBtn = Wait-AmbNode -Name 'Edit' -ControlType 'ControlType.MenuItem'
                [void](Click-AmbElement $editBtn)
                $menu = Wait-AmbMenu 'Copy'
                foreach ($itemName in @('Cut', 'Copy', 'Paste')) {
                    $it = Find-AmbMenuItem $menu $itemName
                    if ($it.Current.IsEnabled) { throw "Expected Edit->$itemName disabled before field focus." }
                }
                Send-AmbKey Escape
                Wait-AmbMenuAbsent
                Send-AmbKey Escape

                # 2. Focus text field, select 'Select', open Edit: Cut/Copy/Paste enabled; Copy copies 'Select'.
                $field = Wait-AmbNode -ControlType 'ControlType.Edit'
                $fb = $field.Current.BoundingRectangle
                [void](Click-AmbPoint ([int]($fb.X + 20)) ([int]($fb.Y + $fb.Height / 2)))
                Start-Sleep -Milliseconds 150
                Send-AmbKey Home
                for ($i = 0; $i -lt 6; $i++) { Send-AmbKey Right @('Shift') }
                Start-Sleep -Milliseconds 100

                $editBtn = Wait-AmbNode -Name 'Edit' -ControlType 'ControlType.MenuItem'
                [void](Click-AmbElement $editBtn)
                $menu = Wait-AmbMenu 'Copy'
                foreach ($itemName in @('Cut', 'Copy', 'Paste')) {
                    $it = Find-AmbMenuItem $menu $itemName
                    if (-not $it.Current.IsEnabled) { throw "Expected Edit->$itemName enabled with text field focused." }
                }
                [void](Click-AmbElement (Find-AmbMenuItem $menu 'Copy'))
                Wait-AmbMenuAbsent
                Start-Sleep -Milliseconds 150
                Send-AmbKey A @('Ctrl')
                Send-AmbKey Back
                Send-AmbKey V @('Ctrl')
                Start-Sleep -Milliseconds 200
                $field = Wait-AmbNode -ControlType 'ControlType.Edit'
                $val = Get-AmbEditValue $field
                if ($val -cne 'Select') {
                    throw "Expected pasted text after Edit->Copy to be 'Select', got '$val'"
                }
                Driver-Log "Verified Edit->Copy copied selected word 'Select' (ValuePattern='$val')."

                # 3. One overlay: Review -> right-click field -> File -> Ctrl+Shift+P palette.
                $reviewBtn = Wait-AmbNode -Name 'Review' -ControlType 'ControlType.MenuItem'
                [void](Click-AmbElement $reviewBtn)
                [void](Wait-AmbMenu 'Run Sample')
                [void](Click-AmbPoint ([int]($fb.X + 20)) ([int]($fb.Y + $fb.Height / 2)) -Right)
                Trace menu-open --field id=text-context-menu --field via=pointer
                [void](Wait-AmbMenu 'Paste')
                Wait-AmbMenuAbsent 'Run Sample'

                $fileBtn = Wait-AmbNode -Name 'File' -ControlType 'ControlType.MenuItem'
                [void](Click-AmbElement $fileBtn)
                Trace menu-open --field id=app-menu-1 --field via=pointer
                [void](Wait-AmbMenu 'New Window')
                Wait-AmbMenuAbsent 'Paste'

                Send-AmbKey P @('Ctrl', 'Shift')
                Wait-AmbMenuAbsent
                [void](Wait-AmbNode -Name 'Command' -ControlType 'ControlType.Edit')
                Send-AmbKey Escape
                Wait-AmbAbsent -Name 'Command' -ControlType 'ControlType.Edit'

                # 4. Redraw in Vietnamese, Alt+K opens Kiểm tra, then return to English.
                $switchBtn = Wait-AmbNode -Name 'Switch to Vietnamese' -ControlType 'ControlType.Button'
                [void](Click-AmbElement $switchBtn)
                $viBar = Wait-AmbMenuBar -ExpectedName 'Trình đơn ứng dụng' -ExpectedCount 8
                Assert-AmbBarGeometry $viBar @('yard', 'Tệp', 'Sửa', 'Xem', 'Cửa sổ', 'Trợ giúp', 'Kiểm tra', 'Không khả dụng')
                $backBtn = Wait-AmbNode -Name 'Chuyển sang tiếng Anh' -ControlType 'ControlType.Button'
                [void](Capture-AmbWindow bar-vietnamese)

                Send-AmbKey K @('LAlt')
                Trace menu-open --field id=app-menu-6 --field via=access-key
                [void](Wait-AmbMenu 'Chạy mẫu')
                Send-AmbKey Escape
                Wait-AmbMenuAbsent
                Send-AmbKey Escape

                [void](Click-AmbElement $backBtn)
                $enBar = Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 8
                Assert-AmbBarGeometry $enBar @('yard', 'File', 'Edit', 'View', 'Window', 'Help', 'Review', 'Unavailable')
                [void](Wait-AmbNode -Name 'Switch to Vietnamese' -ControlType 'ControlType.Button')

                Assert-AmbNoLabels $homePath
                Close-AmbAllWindows
            }

            amb-collapse {
                Start-Yard $feature.tour '1'
                Trace app-menu-bar-tour-init
                Set-AmbWindowBox 1000 640 80 60
                [void](Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 8)

                # Narrow window collapses to one "Application menu" button clear of caption buttons.
                Set-AmbWindowBox 360 640 80 60
                Trace menu-bar-build --field menus=8 --field collapsed=True
                $collapsedBar = Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 1
                Assert-AmbBarGeometry $collapsedBar @('Application menu')
                [void](Capture-AmbWindow bar-collapsed)

                # Open "Application menu" -> Review -> inline "Samples" header + Run Nested Sample runs.
                $overflowBtn = Wait-AmbNode -Name 'Application menu' -ControlType 'ControlType.MenuItem'
                [void](Click-AmbElement $overflowBtn)
                Trace menu-open --field id=yard-menu-bar-overflow --field via=pointer
                $menu = Wait-AmbMenu 'Review'
                $unavail = Find-AmbMenuItem $menu 'Unavailable'
                if ($unavail.Current.IsEnabled) { throw 'Expected Unavailable disabled inside collapsed overflow menu.' }
                [void](Hover-AmbElement (Find-AmbMenuItem $menu 'Review'))
                $sub = Wait-AmbMenu 'Run Nested Sample'
                [void](Find-AmbMenuItem $sub 'Samples')
                [void](Capture-AmbWindow collapsed-review-open)
                [void](Click-AmbElement (Find-AmbMenuItem $sub 'Run Nested Sample'))
                Wait-AmbMenuAbsent
                Wait-AmbRunsOcr collapsed-runs-1 'Sample runs:\s*1'

                # Widen again -> expands back to 8 menus.
                Set-AmbWindowBox 1000 640 80 60
                Trace menu-bar-build --field menus=8 --field collapsed=False --minimum 2
                [void](Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 8)

                Assert-AmbNoLabels $homePath
                Close-AmbAllWindows
            }

            amb-keyboard {
                Start-Yard $feature.tour '1'
                Trace app-menu-bar-tour-init
                Set-AmbWindowBox 1000 640 80 60

                $win = Get-AmbWindowRect
                $scale = Get-AmbScale
                $field = Wait-AmbNode -ControlType 'ControlType.Edit'
                $fb = $field.Current.BoundingRectangle
                [void](Click-AmbPoint ([int]($fb.X + 20)) ([int]($fb.Y + $fb.Height / 2)))
                $fieldFocus = Wait-AmbFocus -ControlType 'ControlType.Edit'
                $fieldId = $fieldFocus.identity
                [void](Move-AmbCursor ($win.x + $win.w - 40) ($win.y + $win.h - 40))
                Start-Sleep -Milliseconds 150

                # 1. Tab and F6 never land on the menu bar.
                $enterBefore = [int](Get-AmbCheckStdout trace count-group $homePath menu-bar-enter)
                for ($s = 0; $s -lt 6; $s++) {
                    Send-AmbKey Tab
                    Start-Sleep -Milliseconds 80
                    $f = Get-AmbFocusInfo
                    if ($f -and ($f.controlType -ceq 'ControlType.MenuBar' -or $f.controlType -ceq 'ControlType.MenuItem')) {
                        throw "Tab landed on menu bar: $($f | ConvertTo-Json -Compress)"
                    }
                }
                for ($s = 0; $s -lt 4; $s++) {
                    Send-AmbKey F6
                    Start-Sleep -Milliseconds 80
                    $f = Get-AmbFocusInfo
                    if ($f -and ($f.controlType -ceq 'ControlType.MenuBar' -or $f.controlType -ceq 'ControlType.MenuItem')) {
                        throw "F6 landed on menu bar: $($f | ConvertTo-Json -Compress)"
                    }
                }
                Invoke-AmbCheck trace assert-group-count $homePath menu-bar-enter $enterBefore

                # Re-focus text field, park pointer, capture resting bar.
                [void](Click-AmbPoint ([int]($fb.X + 20)) ([int]($fb.Y + $fb.Height / 2)))
                [void](Wait-AmbFocus -Identity $fieldId)
                [void](Move-AmbCursor ($win.x + $win.w - 40) ($win.y + $win.h - 40))
                Start-Sleep -Milliseconds 200
                $bar = Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 8
                $origin = Capture-AmbWindow bar-rest
                $uButtons = @($bar.items | Where-Object { $_.Current.Name -cin @('File', 'Edit', 'Review') } | ForEach-Object {
                    $r = Get-AmbRect $_.Current.BoundingRectangle
                    @{ name = $_.Current.Name; x = $r.x; y = $r.y; w = $r.w; h = $r.h }
                })
                $uSpec = @{
                    origin = @{ x = $origin.x; y = $origin.y }
                    buttons = $uButtons
                    expect_present = $true
                    scale = $scale
                } | ConvertTo-Json -Depth 5 -Compress

                # 2. F10 enters without opening + underlines visible + Escape restores focus.
                Send-AmbKey F10
                Trace menu-bar-enter --field via=f10
                Wait-AmbMenuAbsent
                Start-Sleep -Milliseconds 200
                [void](Capture-AmbWindow bar-f10)
                Invoke-AmbCheck underlines (Join-Path $caseDir bar-rest.png) (Join-Path $caseDir bar-f10.png) $uSpec
                Send-AmbKey Escape
                Invoke-AmbCheck trace left-bar $homePath escape 1
                [void](Wait-AmbFocus -Identity $fieldId)

                # 3. Lone Alt tap enters without opening + underlines visible + Escape restores focus.
                $altBefore = [int](Get-AmbCheckStdout trace count-group-field $homePath menu-bar-enter via alt)
                Send-AmbModifierTap @('LAlt')
                Trace menu-bar-enter --field via=alt --minimum ($altBefore + 1)
                Wait-AmbMenuAbsent
                Start-Sleep -Milliseconds 200
                [void](Capture-AmbWindow bar-alt)
                Invoke-AmbCheck underlines (Join-Path $caseDir bar-rest.png) (Join-Path $caseDir bar-alt.png) $uSpec
                Send-AmbKey Escape
                Invoke-AmbCheck trace left-bar $homePath escape 2
                [void](Wait-AmbFocus -Identity $fieldId)

                # 4. Move (Right/Left/End/Home) and open (Down/Return/Space) + Escape twice.
                Send-AmbKey F10
                Send-AmbKey Right
                Send-AmbKey Left
                Send-AmbKey End
                Send-AmbKey Home
                Send-AmbKey Right
                Send-AmbKey Down
                Trace menu-open --field id=app-menu-1 --field via=keyboard
                [void](Wait-AmbMenu 'New Window')

                Send-AmbKey Escape
                Wait-AmbMenuAbsent
                Invoke-AmbCheck trace closed-menu $homePath escape 1
                Send-AmbKey Right
                Send-AmbKey Return
                Trace menu-open --field id=app-menu-2 --field via=keyboard
                [void](Wait-AmbMenu 'Copy')

                Send-AmbKey Escape
                Wait-AmbMenuAbsent
                Send-AmbKey Escape
                Invoke-AmbCheck trace left-bar $homePath escape 3
                [void](Wait-AmbFocus -Identity $fieldId)

                Send-AmbKey F10
                Send-AmbKey Right
                Send-AmbKey Space
                Trace menu-open --field id=app-menu-1 --field via=keyboard --minimum 2
                [void](Wait-AmbMenu 'New Window')
                Send-AmbKey Escape
                Wait-AmbMenuAbsent
                Send-AmbKey Escape
                [void](Wait-AmbFocus -Identity $fieldId)

                # 5. Alt+R opens Review; Left/Right across menus; Samples Right opens submenu; 'r' runs Run Sample.
                Send-AmbKey R @('LAlt')
                Trace menu-bar-enter --field via=access-key
                Trace menu-open --field id=app-menu-6 --field via=access-key
                [void](Wait-AmbMenu 'Run Sample')

                Send-AmbKey Left
                Trace menu-open --field id=app-menu-5 --field via=keyboard
                [void](Wait-AmbMenu 'Copy System Information')
                Send-AmbKey Left
                Trace menu-open --field id=app-menu-4 --field via=keyboard
                $windowMenu = Wait-AmbMenu 'Select Next Page'
                $pageActions = @($windowMenu.items | Where-Object { $_.Current.ControlType -eq [System.Windows.Automation.ControlType]::MenuItem } | Select-Object -First 4 | ForEach-Object { $_.Current.Name })
                if (($pageActions -join '|') -cne 'Select Next Page|Select Previous Page|Close Tab|Reopen Closed Tab') { throw "Window menu page actions are missing or out of order: $($pageActions -join ', ')" }
                ConvertTo-Json -InputObject $pageActions | Set-Content -Encoding UTF8 (Join-Path $caseDir window-menu.json)

                Send-AmbKey Right
                Trace menu-open --field id=app-menu-5 --field via=keyboard
                [void](Wait-AmbMenu 'Copy System Information')
                Send-AmbKey Right
                Trace menu-open --field id=app-menu-6 --field via=keyboard
                [void](Wait-AmbMenu 'Run Sample')

                Send-AmbKey Down
                [void](Wait-AmbFocus -Name 'Samples')
                Send-AmbKey Right
                [void](Wait-AmbMenu 'Run Nested Sample')
                [void](Wait-AmbFocus -Name 'Run Nested Sample')
                Send-AmbKey Left
                Wait-AmbMenuAbsent 'Run Nested Sample'

                Send-AmbKey R
                Wait-AmbMenuAbsent
                Invoke-AmbCheck trace left-bar $homePath run 1
                Wait-AmbRunsOcr kbd-runs-1 'Sample runs:\s*1'
                [void](Wait-AmbFocus -Identity $fieldId)

                # 6. Focus return: select 'Select' in text field, F10 -> Right -> Right (Edit) -> Down -> Copy.
                Send-AmbKey Home
                for ($k = 0; $k -lt 6; $k++) { Send-AmbKey Right @('Shift') }
                Start-Sleep -Milliseconds 100
                Send-AmbKey F10
                Send-AmbKey Right
                Send-AmbKey Right
                Send-AmbKey Down
                [void](Wait-AmbMenu 'Copy')
                for ($k = 0; $k -lt 6; $k++) {
                    $f = Get-AmbFocusInfo
                    if ($f -and $f.name -ceq 'Copy') { break }
                    Send-AmbKey Down
                    Start-Sleep -Milliseconds 60
                }
                [void](Wait-AmbFocus -Name 'Copy')
                Send-AmbKey Return
                Wait-AmbMenuAbsent
                [void](Wait-AmbFocus -Identity $fieldId)
                Send-AmbKey A @('Ctrl')
                Send-AmbKey Back
                Send-AmbKey V @('Ctrl')
                Start-Sleep -Milliseconds 200
                $field = Wait-AmbNode -ControlType 'ControlType.Edit'
                $copied = Get-AmbEditValue $field
                if ($copied -cne 'Select') {
                    throw "Focus return Edit->Copy expected 'Select', got '$copied'"
                }
                Driver-Log "Verified keyboard Edit->Copy copied 'Select' and returned focus to text field."

                # 7. AltGr (Ctrl+Alt) never enters the bar; on German layout Ctrl+Alt+Q types '@'.
                $enterBefore = [int](Get-AmbCheckStdout trace count-group $homePath menu-bar-enter)
                Send-AmbModifierTap @('LCtrl', 'RAlt')
                Send-AmbKey R @('LCtrl', 'RAlt')
                Start-Sleep -Milliseconds 200
                Wait-AmbMenuAbsent
                Invoke-AmbCheck trace assert-group-count $homePath menu-bar-enter $enterBefore

                $initialLayouts = @([AmbNative]::ListLayouts())
                $deHkl = [AmbNative]::LoadKeyboardLayoutW('00000407', 1)
                $usHkl = [AmbNative]::LoadKeyboardLayoutW('00000409', 1)
                $deWasLoaded = ($deHkl -ne [IntPtr]::Zero) -and ($initialLayouts -contains $deHkl)
                if ($deHkl -ne [IntPtr]::Zero -and $usHkl -ne [IntPtr]::Zero) {
                    try {
                        [void][AmbNative]::RequestLayout($script:yardHandle, $deHkl)
                        Start-Sleep -Milliseconds 250
                        Send-AmbKey End
                        Send-AmbKey Q @('LCtrl', 'RAlt')
                        Start-Sleep -Milliseconds 200
                        Wait-AmbMenuAbsent
                        Invoke-AmbCheck trace assert-group-count $homePath menu-bar-enter $enterBefore
                        $valAfterAltGr = Get-AmbEditValue (Wait-AmbNode -ControlType 'ControlType.Edit')
                        Driver-Log "After German AltGr+Q: field='$valAfterAltGr' (menu-bar-enter still $enterBefore)."
                        if (-not $valAfterAltGr.Contains('@')) {
                            throw "Expected German AltGr+Q to insert '@' into text field, got '$valAfterAltGr'"
                        }
                    } finally {
                        [void][AmbNative]::RequestLayout($script:yardHandle, $usHkl)
                        Start-Sleep -Milliseconds 150
                        if (-not $deWasLoaded) { [void][AmbNative]::UnloadKeyboardLayout($deHkl) }
                    }
                }

                Invoke-AmbCheck trace menu-open-ids $homePath
                Assert-AmbNoLabels $homePath
                Close-AmbAllWindows
            }

            amb-accessibility {
                Start-Yard $feature.tour '1'
                Trace app-menu-bar-tour-init
                Set-AmbWindowBox 1000 640 80 60

                $bar = Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 8
                $expected = @('yard', 'File', 'Edit', 'View', 'Window', 'Help', 'Review', 'Unavailable')
                $setSizeErrors = [System.Collections.Generic.List[string]]::new()
                for ($i = 0; $i -lt $expected.Count; $i++) {
                    $it = $bar.items[$i]
                    $c = $it.Current
                    if ($c.Name -cne $expected[$i]) {
                        throw "MenuBar child $i expected '$($expected[$i])', got '$($c.Name)'"
                    }
                    if ($c.Name.Contains('&')) { throw "MenuBar child '$($c.Name)' retained '&'" }
                    if ($c.ControlType.ProgrammaticName -cne 'ControlType.MenuItem') {
                        throw "MenuBar child '$($c.Name)' expected ControlType.MenuItem, got $($c.ControlType.ProgrammaticName)"
                    }
                    $props = [AmbNativeUia]::ReadByName($script:yardHandle, $c.Name,
                        [AmbNativeUia]::PositionInSet, [AmbNativeUia]::SizeOfSet)
                    $pos = $props[0]; $size = $props[1]
                    if ($pos -ne ($i + 1) -or $size -ne $expected.Count) {
                        $setSizeErrors.Add("MenuBar child '$($c.Name)' expected PositionInSet=$($i + 1)/$($expected.Count), got $pos/$size")
                    }
                    if ($c.Name -ceq 'Unavailable') {
                        if ($c.IsEnabled) { throw 'Expected Unavailable IsEnabled=false.' }
                    } else {
                        if (-not $c.IsEnabled) { throw "Expected '$($c.Name)' IsEnabled=true." }
                    }
                }
                if ($setSizeErrors.Count -gt 0) {
                    Driver-Log "UIA PositionInSet/SizeOfSet mismatch (continuing with remaining accessibility checks): $($setSizeErrors -join '; ')"
                } else {
                    Driver-Log 'Verified UIA MenuBar "Application menu", 8 clean MenuItem names, PositionInSet/SizeOfSet 1..8, and disabled Unavailable.'
                }

                # Verify ExpandCollapsePattern on Review.
                $reviewBtn = Wait-AmbNode -Name 'Review' -ControlType 'ControlType.MenuItem'
                $ec = Get-Pattern $reviewBtn ([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
                if (-not $ec) { throw 'Review MenuItem does not expose ExpandCollapsePattern.' }
                if ($ec.Current.ExpandCollapseState -ne [System.Windows.Automation.ExpandCollapseState]::Collapsed) {
                    throw "Expected Review initially Collapsed, got $($ec.Current.ExpandCollapseState)"
                }
                $ec.Expand()
                [void](Wait-AmbMenu 'Run Sample')
                $reviewBtn = Wait-AmbNode -Name 'Review' -ControlType 'ControlType.MenuItem'
                $ec = Get-Pattern $reviewBtn ([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
                if ($ec.Current.ExpandCollapseState -ne [System.Windows.Automation.ExpandCollapseState]::Expanded) {
                    throw "Expected Review Expanded after Expand(), got $($ec.Current.ExpandCollapseState)"
                }
                $ec.Collapse()
                Wait-AmbMenuAbsent
                $reviewBtn = Wait-AmbNode -Name 'Review' -ControlType 'ControlType.MenuItem'
                $ec = Get-Pattern $reviewBtn ([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
                if ($ec.Current.ExpandCollapseState -ne [System.Windows.Automation.ExpandCollapseState]::Collapsed) {
                    throw "Expected Review Collapsed after Collapse(), got $($ec.Current.ExpandCollapseState)"
                }
                Driver-Log 'Verified UIA ExpandCollapsePattern Expand/Collapse on Review.'

                # Narrow window -> UIA Expand "Application menu" -> File -> New Window -> close second window.
                Set-AmbWindowBox 360 640 80 60
                [void](Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 1)
                $overflowBtn = Wait-AmbNode -Name 'Application menu' -ControlType 'ControlType.MenuItem'
                $oec = Get-Pattern $overflowBtn ([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
                if (-not $oec) { throw 'Collapsed Application menu does not expose ExpandCollapsePattern.' }
                $oec.Expand()
                $omenu = Wait-AmbMenu 'File'
                [void](Hover-AmbElement (Find-AmbMenuItem $omenu 'File'))
                $fsub = Wait-AmbMenu 'New Window'
                Invoke-Element (Find-AmbMenuItem $fsub 'New Window')
                Trace window-open --minimum 2

                $wins = Wait-Observation '2 YARD top-level windows' {
                    $list = @(Get-AmbYardWindows)
                    if ($list.Length -ge 2) { $list }
                } 8
                foreach ($h in $wins) {
                    if ($h.ToInt64() -ne [long]$script:yardHandle) {
                        Focus-Window $h
                        [Windows.Forms.SendKeys]::SendWait('^+w')
                    }
                }
                $null = Wait-Observation 'second YARD window closed' {
                    @(Get-AmbYardWindows).Count -eq 1
                } 8
                Driver-Log 'Verified collapsed UIA Expand -> File -> New Window opened and closed second window cleanly.'

                Assert-AmbNoLabels $homePath
                Close-AmbAllWindows
                if ($setSizeErrors.Count -gt 0) {
                    throw ($setSizeErrors -join '; ')
                }
            }

            amb-windows-underlines {
                $origCues = [AmbNative]::GetKeyboardCues()
                Driver-Log "Initial SPI_GETKEYBOARDCUES=$origCues"
                try {
                    if (-not [AmbNative]::SetKeyboardCues($false)) {
                        throw [DesktopInputUnavailableException]::new('SPI_SETKEYBOARDCUES(false) failed on this runner.')
                    }
                    if ([AmbNative]::GetKeyboardCues()) {
                        throw [DesktopInputUnavailableException]::new('SPI_GETKEYBOARDCUES remained true after SPI_SETKEYBOARDCUES(false).')
                    }

                    Start-Yard $feature.tour '1'
                    Trace app-menu-bar-tour-init
                    Set-AmbWindowBox 1000 640 80 60
                    $win = Get-AmbWindowRect
                    $scale = Get-AmbScale
                    [void](Move-AmbCursor ($win.x + $win.w - 40) ($win.y + $win.h - 40))
                    Start-Sleep -Milliseconds 200

                    $bar = Wait-AmbMenuBar -ExpectedName 'Application menu' -ExpectedCount 8
                    $origin = Capture-AmbWindow bar-cues-off
                    $uButtons = @($bar.items | Where-Object { $_.Current.Name -cin @('File', 'Edit', 'Review') } | ForEach-Object {
                        $r = Get-AmbRect $_.Current.BoundingRectangle
                        @{ name = $_.Current.Name; x = $r.x; y = $r.y; w = $r.w; h = $r.h }
                    })

                    # Turn on SPI_SETKEYBOARDCUES and re-activate the window: underlines must appear at rest.
                    if (-not [AmbNative]::SetKeyboardCues($true)) {
                        throw 'SPI_SETKEYBOARDCUES(true) failed.'
                    }
                    if (-not [AmbNative]::GetKeyboardCues()) {
                        throw 'SPI_GETKEYBOARDCUES remained false after SPI_SETKEYBOARDCUES(true).'
                    }
                    Reactivate-AmbWindow
                    [void](Move-AmbCursor ($win.x + $win.w - 40) ($win.y + $win.h - 40))
                    Start-Sleep -Milliseconds 250
                    [void](Capture-AmbWindow bar-cues-on)

                    $specOn = @{
                        origin = @{ x = $origin.x; y = $origin.y }
                        buttons = $uButtons
                        expect_present = $true
                        scale = $scale
                    } | ConvertTo-Json -Depth 5 -Compress
                    Invoke-AmbCheck underlines (Join-Path $caseDir bar-cues-off.png) (Join-Path $caseDir bar-cues-on.png) $specOn

                    # Turn off SPI_SETKEYBOARDCUES and re-activate: resting underlines must disappear.
                    if (-not [AmbNative]::SetKeyboardCues($false)) {
                        throw 'SPI_SETKEYBOARDCUES(false) restore failed.'
                    }
                    Reactivate-AmbWindow
                    [void](Move-AmbCursor ($win.x + $win.w - 40) ($win.y + $win.h - 40))
                    Start-Sleep -Milliseconds 250
                    [void](Capture-AmbWindow bar-cues-restored)

                    $specOff = @{
                        origin = @{ x = $origin.x; y = $origin.y }
                        buttons = $uButtons
                        expect_present = $false
                        scale = $scale
                    } | ConvertTo-Json -Depth 5 -Compress
                    Invoke-AmbCheck underlines (Join-Path $caseDir bar-cues-off.png) (Join-Path $caseDir bar-cues-restored.png) $specOff

                    Assert-AmbNoLabels $homePath
                    Close-AmbAllWindows
                } finally {
                    [void][AmbNative]::SetKeyboardCues($origCues)
                    Driver-Log "Restored SPI_GETKEYBOARDCUES=$([AmbNative]::GetKeyboardCues()) (original=$origCues)."
                }
            }

            default {
                throw "Unknown app-menu-bar case '$Name'"
            }
        }
    })
}
