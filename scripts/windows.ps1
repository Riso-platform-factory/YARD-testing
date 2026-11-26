# Windows PowerShell 5.1 projects the WinRT APIs used here.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing, System.Windows.Forms
Add-Type -TypeDefinition @'
using System;
using System.Linq;
using System.Linq.Expressions;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

public static class DesktopInput {
    delegate bool WindowVisitor(IntPtr window, IntPtr state);
    [DllImport("user32.dll")] static extern bool EnumWindows(WindowVisitor visit, IntPtr state);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetClassName(IntPtr window, StringBuilder name, int capacity);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetWindowText(IntPtr window, StringBuilder text, int capacity);
    [DllImport("user32.dll")] static extern void keybd_event(byte key, byte scan, uint flags, UIntPtr extra);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr window);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint from, uint to, bool attach);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool PostMessage(IntPtr window, uint message, UIntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr SendMessageTimeout(IntPtr window, uint message, UIntPtr wParam,
        IntPtr lParam, uint flags, uint timeout, out UIntPtr result);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);
    [DllImport("user32.dll", SetLastError = true)]
    static extern uint SendInput(uint count, Input[] input, int size);
    [StructLayout(LayoutKind.Sequential)]
    struct MouseInput { public int X, Y; public uint Data, Flags, Time; public UIntPtr Extra; }
    [StructLayout(LayoutKind.Sequential)]
    struct Input { public uint Type; public MouseInput Mouse; }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    public static extern int SetCurrentProcessExplicitAppUserModelID(string appId);
    public static IntPtr FindWindow(uint processId, string windowClass, string title) {
        IntPtr result = IntPtr.Zero;
        EnumWindows(delegate(IntPtr window, IntPtr state) {
            uint windowProcess;
            GetWindowThreadProcessId(window, out windowProcess);
            if (windowProcess != processId || !IsWindowVisible(window)) return true;
            var name = new StringBuilder(256);
            GetClassName(window, name, name.Capacity);
            if (!String.IsNullOrEmpty(windowClass) && name.ToString() != windowClass) return true;
            if (!String.IsNullOrEmpty(title)) {
                var text = new StringBuilder(256);
                GetWindowText(window, text, text.Capacity);
                if (text.ToString() != title) return true;
            }
            result = window;
            return false;
        }, IntPtr.Zero);
        return result;
    }
    public static IntPtr[] TopLevelWindows(uint processId) {
        var windows = new System.Collections.Generic.List<IntPtr>();
        EnumWindows(delegate(IntPtr window, IntPtr state) {
            uint owner;
            GetWindowThreadProcessId(window, out owner);
            if (owner == processId && IsWindowVisible(window)) windows.Add(window);
            return true;
        }, IntPtr.Zero);
        return windows.ToArray();
    }
    public static void TryForeground(IntPtr window) {
        if (SetForegroundWindow(window) || GetForegroundWindow() == window) return;
        uint process;
        uint foregroundThread = GetWindowThreadProcessId(GetForegroundWindow(), out process);
        uint currentThread = GetCurrentThreadId();
        if (foregroundThread == 0 || foregroundThread == currentThread ||
            !AttachThreadInput(currentThread, foregroundThread, true)) return;
        try { SetForegroundWindow(window); }
        finally { AttachThreadInput(currentThread, foregroundThread, false); }
    }
    public static void ClickNativeButton(IntPtr window) {
        // Deliver BM_CLICK on the dialog thread. Save may enter a modal overwrite prompt.
        if (!PostMessage(window, 0x00f5, UIntPtr.Zero, IntPtr.Zero))
            throw new System.ComponentModel.Win32Exception();
    }
    static UIntPtr SendEditMessage(IntPtr window, uint message, UIntPtr size, IntPtr text) {
        UIntPtr result;
        if (SendMessageTimeout(window, message, size, text, 2, 2000, out result) == IntPtr.Zero)
            throw new System.ComponentModel.Win32Exception();
        return result;
    }
    public static string ReadEdit(IntPtr window) {
        const int capacity = 32768;
        IntPtr text = Marshal.AllocHGlobal(capacity * 2);
        try {
            int length = (int)SendEditMessage(window, 0x000d, new UIntPtr(capacity), text).ToUInt32();
            return Marshal.PtrToStringUni(text, length);
        } finally { Marshal.FreeHGlobal(text); }
    }
    public static void WriteEdit(IntPtr window, string value) {
        IntPtr text = Marshal.StringToHGlobalUni(value);
        try {
            if (SendEditMessage(window, 0x000c, UIntPtr.Zero, text) == UIntPtr.Zero)
                throw new InvalidOperationException("WM_SETTEXT was rejected");
        } finally { Marshal.FreeHGlobal(text); }
    }
    public static void OpenNotificationCenter() {
        keybd_event(0x5b, 0, 0, UIntPtr.Zero); // Left Windows
        keybd_event(0x4e, 0, 0, UIntPtr.Zero); // N
        keybd_event(0x4e, 0, 2, UIntPtr.Zero);
        keybd_event(0x5b, 0, 2, UIntPtr.Zero);
    }
    public static void Click(int x, int y) {
        if (!SetCursorPos(x, y)) throw new InvalidOperationException("SetCursorPos failed");
        mouse_event(2, 0, 0, 0, UIntPtr.Zero);
        mouse_event(4, 0, 0, 0, UIntPtr.Zero);
    }
    public static void ClickWithSendInput(int x, int y) { ClickWithSendInput(x, y, false); }
    public static void ClickWithSendInput(int x, int y, bool right) {
        if (!SetCursorPos(x, y)) throw new InvalidOperationException("SetCursorPos failed");
        var input = new Input[] {
            new Input { Mouse = new MouseInput { Flags = right ? 8u : 2u } },
            new Input { Mouse = new MouseInput { Flags = right ? 16u : 4u } }
        };
        if (SendInput((uint)input.Length, input, Marshal.SizeOf(typeof(Input))) != input.Length)
            throw new System.ComponentModel.Win32Exception();
    }
}

// Windows PowerShell's managed UIA client does not expose the legacy control
// pattern. These COM interface prefixes follow UIAutomationClient.h in order.
public static class LegacyUia {
    [StructLayout(LayoutKind.Sequential)]
    struct Point { public int X, Y; }
    [ComImport, Guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAutomation {
        void CompareElements();
        void CompareRuntimeIds();
        void GetRootElement();
        void ElementFromHandle();
        IElement ElementFromPoint(Point point);
    }
    [ComImport, Guid("d22108aa-8ac5-49a5-837b-37bbb3d7591e"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IElement {
        void SetFocus();
        void GetRuntimeId();
        void FindFirst();
        void FindAll();
        void FindFirstBuildCache();
        void FindAllBuildCache();
        void BuildUpdatedCache();
        [return: MarshalAs(UnmanagedType.Struct)]
        object GetCurrentPropertyValue(int property);
        void GetCurrentPropertyValueEx();
        void GetCachedPropertyValue();
        void GetCachedPropertyValueEx();
        void GetCurrentPatternAs();
        void GetCachedPatternAs();
        [return: MarshalAs(UnmanagedType.IUnknown)]
        object GetCurrentPattern(int pattern);
    }
    [ComImport, Guid("828055ad-355b-4435-86d5-3b51c14a9b1b"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ILegacyPattern {
        void Select(int flags);
        void DoDefaultAction();
    }
    public static bool TryDefaultAction(int x, int y, int processId, string automationId) {
        var type = Type.GetTypeFromCLSID(new Guid("ff48dba4-60ef-4201-aa87-54103eef594e"));
        var client = (IAutomation)Activator.CreateInstance(type);
        var element = client.ElementFromPoint(new Point { X = x, Y = y });
        if (element == null || !Equals(element.GetCurrentPropertyValue(30002), processId))
            return false;
        if ((string)element.GetCurrentPropertyValue(30011) != automationId &&
            !("CCPushButton".Equals(element.GetCurrentPropertyValue(30012)) &&
              "Yes".Equals(element.GetCurrentPropertyValue(30005))))
            return false;
        var pattern = element.GetCurrentPattern(10018) as ILegacyPattern;
        if (pattern == null) return false;
        pattern.DoDefaultAction();
        return true;
    }
}

public sealed class ToastSurfaceUnavailableException : Exception {
    public ToastSurfaceUnavailableException(string message) : base(message) {}
}

// Use the token-returning WinRT event accessors. The callback can run on a
// COM thread without a PowerShell runspace.
public sealed class ToastActivation : IDisposable {
    readonly object toast;
    readonly EventInfo activation;
    readonly object token;
    readonly Delegate handler;
    int fired;
    public ToastActivation(Type type, object toast) {
        this.toast = toast;
        activation = type.GetEvent("Activated");
        var parameters = activation.EventHandlerType.GetMethod("Invoke").GetParameters()
            .Select(p => Expression.Parameter(p.ParameterType)).ToArray();
        handler = Expression.Lambda(activation.EventHandlerType,
            Expression.Call(Expression.Constant(this), typeof(ToastActivation).GetMethod("Signal")),
            parameters).Compile();
        token = activation.GetAddMethod().Invoke(toast, new object[] { handler });
    }
    public void Signal() { Interlocked.Exchange(ref fired, 1); }
    public bool Fired { get { return Volatile.Read(ref fired) == 1; } }
    public void Dispose() { activation.GetRemoveMethod().Invoke(toast, new[] { token }); }
}
'@

$root = [System.Windows.Automation.AutomationElement]::RootElement
$children = [System.Windows.Automation.TreeScope]::Children
$descendants = [System.Windows.Automation.TreeScope]::Descendants
$buttonType = [System.Windows.Automation.ControlType]::Button
$editType = [System.Windows.Automation.ControlType]::Edit
$yardId = 'vn.risotech.yard'
$yardRegistrationPath = "HKCU:\Software\Classes\AppUserModelId\$yardId"
$results = $env:RESULTS
$source = Join-Path $env:GITHUB_WORKSPACE yard
$exe = Join-Path $env:CARGO_TARGET_DIR 'debug/yard.exe'
$report = Join-Path $PSScriptRoot results.py
$tesseract = Join-Path $env:ProgramFiles 'Tesseract-OCR/tesseract.exe'
if (-not (Test-Path $tesseract)) { $tesseract = (Get-Command tesseract.exe).Source }
$env:YARD_LIFECYCLE = 'info,yard_shell=debug,yard_ui=debug,file_dialog_tour=debug,notification_tour=debug'

function Wait-Observation([string]$Description, [scriptblock]$Read, [int]$Seconds = 12) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        try {
            $value = & $Read
            if ($value) { return $value }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            # Shell providers replace elements during layout.
        }
        [System.Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 150
    } while ($timer.Elapsed.TotalSeconds -lt $Seconds)
    throw "Timed out observing $Description"
}

function Find-Elements($Parent, $Scope, [hashtable]$Properties) {
    $conditions = @(
        foreach ($key in $Properties.Keys) {
            $property = [System.Windows.Automation.AutomationElement].GetField($key + 'Property').GetValue($null)
            [System.Windows.Automation.PropertyCondition]::new($property, $Properties[$key])
        }
    )
    $condition = if ($conditions.Count -eq 1) { $conditions[0] } else {
        [System.Windows.Automation.AndCondition]::new([System.Windows.Automation.Condition[]]$conditions)
    }
    $Parent.FindAll($Scope, $condition)
}

function Find-Element($Parent, [hashtable]$Properties, $Scope = $descendants) {
    Find-Elements $Parent $Scope $Properties | Select-Object -First 1
}

function Get-Pattern($Element, $Pattern) {
    $value = $null
    if ($Element.TryGetCurrentPattern($Pattern, [ref]$value)) { return $value }
}

function Click-Element($Element) {
    $bounds = $Element.Current.BoundingRectangle
    if ($bounds.IsEmpty -or $Element.Current.IsOffscreen) {
        throw "No visible bounds for '$($Element.Current.Name)'"
    }
    [DesktopInput]::Click([int]($bounds.X + $bounds.Width / 2), [int]($bounds.Y + $bounds.Height / 2))
}

function Invoke-Element($Element) {
    $invoke = Get-Pattern $Element ([System.Windows.Automation.InvokePattern]::Pattern)
    if ($invoke) { $invoke.Invoke() } else { Click-Element $Element }
}

function Focus-Window([IntPtr]$Handle) {
    [DesktopInput]::TryForeground($Handle)
    if ([DesktopInput]::GetForegroundWindow() -ne $Handle) {
        $element = [System.Windows.Automation.AutomationElement]::FromHandle($Handle)
        $bounds = $element.Current.BoundingRectangle
        if (-not $bounds.IsEmpty) {
            [DesktopInput]::Click([int]($bounds.X + $bounds.Width / 2), [int]($bounds.Y + 12))
        }
    }
    [void](Wait-Observation "foreground window $Handle" { [DesktopInput]::GetForegroundWindow() -eq $Handle } 4)
}

function Driver-Log([string]$Message) {
    Add-Content -LiteralPath (Join-Path $caseDir checks.txt) -Encoding UTF8 -Value $Message
}

function Trace([string]$Group) {
    $ErrorActionPreference = 'Continue'
    $output = & python $report trace $caseDir $Group @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function File-Trace {
    Trace file-dialog --field extension=file_dialog_tour --field "kind=$dialogKind" @args
}

function Notify-Trace {
    Trace notification --field extension=notification_tour @args
}

function Get-RawUiaDescendants($Window) {
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $pending = [System.Collections.Generic.Stack[System.Windows.Automation.AutomationElement]]::new()
    $first = $walker.GetFirstChild($Window)
    if ($first) { $pending.Push($first) }
    while ($pending.Count) {
        $node = $pending.Pop()
        $node
        $sibling = $walker.GetNextSibling($node)
        if ($sibling) { $pending.Push($sibling) }
        $child = $walker.GetFirstChild($node)
        if ($child) { $pending.Push($child) }
    }
}

function Find-YardButton($Window, [string]$Label, [switch]$AnyControlType) {
    $properties = @{ Name = $Label; IsOffscreen = $false }
    if (-not $AnyControlType) { $properties.ControlType = $buttonType }
    $button = Find-Element $Window $properties
    if ($button) { return $button }
    Get-RawUiaDescendants $Window | Where-Object {
        $_.Current.Name -ceq $Label -and -not $_.Current.IsOffscreen -and
            ($AnyControlType -or $_.Current.ControlType -eq $buttonType)
    } | Select-Object -First 1
}

function Click-Yard([string]$Label, [switch]$Mouse) {
    $handle = $script:yardHandle
    Focus-Window $handle
    $button = $null
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        try {
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
            $button = Find-YardButton $script:yardWindow $Label -AnyControlType:$Mouse
            if ($button) { break }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            # GPUI can rebuild its accessibility tree between queries.
        }
        [System.Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 150
    } while ($timer.Elapsed.TotalSeconds -lt 12)
    if ($button) {
        if ($Mouse) {
            $bounds = $button.Current.BoundingRectangle
            if ($bounds.IsEmpty) { throw "Cannot send a mouse click to '$Label' without UIA bounds" }
            $scale = [DesktopInput]::GetDpiForWindow($handle) / 96.0
            $x = [int]($bounds.Left + [Math]::Min(16 * $scale, $bounds.Width / 2))
            $y = [int]($bounds.Y + $bounds.Height / 2)
            Focus-Window $handle
            [DesktopInput]::ClickWithSendInput($x, $y)
            Driver-Log "YARD button '$Label': SendInput mouse click at ($x, $y), near the left-aligned label"
        } else {
            $invoke = Get-Pattern $button ([System.Windows.Automation.InvokePattern]::Pattern)
            if ($invoke) {
                $invoke.Invoke()
                Driver-Log "UI Automation invoked YARD button '$Label'"
            } else {
                Click-Element $button
                Driver-Log "YARD button '$Label': coordinate fallback because InvokePattern was unavailable"
            }
        }
        return
    }

    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
    $fileName = 'yard-' + ($Label -replace '[^A-Za-z0-9]+', '-').ToLowerInvariant() + '-uia.csv'
    try { Write-UiaTree $script:yardWindow $fileName -Raw }
    catch {
        Driver-Log "Raw UIA dump failed: $_"
        try { Write-UiaTree $script:yardWindow $fileName }
        catch { Driver-Log "Could not dump YARD UIA tree: $_" }
    }
    Driver-Log "UIA did not expose the button '$Label' as a visible Button after 12 seconds (FindAll and RawView)."
    if ($Mouse) { throw "Cannot compare mouse input for '$Label' without its UIA BoundingRectangle" }
    $uiaFallbacks.Add($Label)

    Focus-Window $handle
    $hint = $null
    try { $hint = Find-YardButton $script:yardWindow $Label -AnyControlType }
    catch [System.Windows.Automation.ElementNotAvailableException] {
        Driver-Log 'The provider replaced the UIA tree while checking fallback bounds.'
    }
    if ($hint -and -not $hint.Current.BoundingRectangle.IsEmpty) {
        Driver-Log "Coordinate fallback: click '$Label' at the named UIA element's bounds."
        Click-Element $hint
        return
    }
    $bounds = $script:yardWindow.Current.BoundingRectangle
    if ($bounds.IsEmpty) { throw "YARD HWND $handle has no visible bounds for '$Label'" }
    # Both pinned tours stack the buttons at the upper-left. Dismiss is
    # the only second button. Offsets are measured from the runner screenshots.
    $scale = [DesktopInput]::GetDpiForWindow($handle) / 96.0
    if ($scale -le 0) { throw "Could not read DPI for YARD HWND $handle" }
    $row = if ($Label -eq 'Dismiss') { 74 } else { 48 }
    $x = [int]($bounds.Left + 24 * $scale)
    $y = [int]($bounds.Top + $row * $scale)
    if ($x -ge $bounds.Right -or $y -ge $bounds.Bottom) { throw "Fallback point is outside YARD HWND $handle" }
    Driver-Log "Coordinate fallback: no usable UIA bounds for '$Label'; click its card row at ($x, $y)."
    [DesktopInput]::ClickWithSendInput($x, $y)
}

function Capture([string]$Name, $Window) {
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $bounds = $screen
    if ($Window) {
        $area = $Window.Current.BoundingRectangle
        $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
        $bounds = [Drawing.Rectangle]::Intersect($screen, $pixels)
    }
    if ($bounds.Width -le 0 -or $bounds.Height -le 0) { throw "Empty screenshot rectangle for $Name" }
    $bitmap = [Drawing.Bitmap]::new($bounds.Width, $bounds.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($bounds.Location, [Drawing.Point]::Empty, $bounds.Size)
        $path = Join-Path $caseDir "$Name.png"
        if ($Window) {
            $scaled = [Drawing.Bitmap]::new($bitmap, (2 * $bounds.Width), (2 * $bounds.Height))
            try { $scaled.Save($path, [Drawing.Imaging.ImageFormat]::Png) } finally { $scaled.Dispose() }
        } else {
            $bitmap.Save($path, [Drawing.Imaging.ImageFormat]::Png)
        }
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

function Read-Card([string]$Image, [string[]]$Expected) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Capture $Image $script:yardWindow
        $ErrorActionPreference = 'Continue'
        $output = & python $report ocr $tesseract (Join-Path $caseDir "$Image.png") @Expected 2>&1
        $ErrorActionPreference = 'Stop'
        if ($LASTEXITCODE -eq 0) {
            Driver-Log ($output -join ' ')
            return
        }
        Start-Sleep -Milliseconds 200
    } while ($timer.Elapsed.TotalSeconds -lt 6)
    throw ($output -join ' ')
}

function Start-Yard([string]$Feature, [string]$Tour) {
    $env:YARD_HOME = Join-Path $caseDir home
    $env:FILE_DIALOG_TOUR = $null
    $env:NOTIFICATION_TOUR = $null
    if ($Feature -eq 'file') { $env:FILE_DIALOG_TOUR = $Tour } else {
        $env:NOTIFICATION_TOUR = $Tour
        $env:YARD_LOG = 'trace'
        # zlog gives ZED_LOG and the CI default precedence over YARD_LOG.
        $env:ZED_LOG = 'trace'
    }
    New-Item -Path $env:YARD_HOME -ItemType Directory -Force | Out-Null
    $options = @{
        ArgumentList = 'dev'; WorkingDirectory = $source; PassThru = $true
        RedirectStandardOutput = (Join-Path $caseDir stdout.log)
        RedirectStandardError = (Join-Path $caseDir stderr.log)
    }
    $script:app = Start-Process $exe @options
    Trace window-open --timeout 45
    $processId = $script:app.Id
    Driver-Log "YARD PID $processId in session $($script:app.SessionId), harness session $((Get-Process -Id $PID).SessionId)"
    $handle = Wait-Observation "visible Zed::Window for YARD PID $processId" {
        $script:app.Refresh()
        if ($script:app.HasExited) { throw "YARD exited with $($script:app.ExitCode)" }
        $window = [DesktopInput]::FindWindow($processId, 'Zed::Window', '')
        if ($window -ne [IntPtr]::Zero) { $window }
    } 20
    Driver-Log "Found YARD HWND $handle"
    Focus-Window $handle
    $script:yardHandle = $handle
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
}

function Stop-TestProcess($Process) {
    if (-not $Process) { return }
    $Process.Refresh()
    if (-not $Process.HasExited) {
        if (-not $Process.CloseMainWindow() -or -not $Process.WaitForExit(3000)) {
            $Process.Kill()
            if (-not $Process.WaitForExit(5000)) { throw "Process $($Process.Id) did not exit" }
        }
    }
    $Process.Dispose()
}

function Native-Dialog([string]$Title) {
    $handle = [DesktopInput]::FindWindow($script:app.Id, '#32770', $Title)
    if ($handle -ne [IntPtr]::Zero) {
        [System.Windows.Automation.AutomationElement]::FromHandle($handle)
    }
}

function Write-UiaTree($Window, [string]$FileName, [switch]$Raw) {
    $path = Join-Path $caseDir $FileName
    $all = [System.Windows.Automation.Condition]::TrueCondition
    $scope = [System.Windows.Automation.TreeScope]::Subtree
    $elements = if ($Raw) { $Window; Get-RawUiaDescendants $Window } else { $Window.FindAll($scope, $all) }
    $rows = foreach ($element in $elements) {
        try {
            $current = $element.Current
            [pscustomobject]@{
                ControlType = $current.ControlType.ProgrammaticName
                Name = $current.Name
                AutomationId = $current.AutomationId
                ClassName = $current.ClassName
                IsOffscreen = $current.IsOffscreen
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            # Explorer can replace controls while populating the view.
        }
    }
    $rows | Export-Csv -LiteralPath $path -NoTypeInformation -Encoding UTF8
    Driver-Log "HWND $($Window.Current.NativeWindowHandle) UIA subtree: $FileName"
}

function Dialog-Button($Dialog, [string]$Id, [string]$Label) {
    Wait-Observation "native dialog button '$Label' (ID $Id)" {
        $candidate = Find-Element $Dialog @{ AutomationId = $Id; ClassName = 'Button'; IsOffscreen = $false }
        if ($candidate) { return $candidate }
        $candidate = Find-Element $Dialog @{ Name = $Label; ClassName = 'Button'; IsOffscreen = $false }
        if ($candidate) { return $candidate }
        Find-Element $Dialog @{ Name = $Label; ControlType = $buttonType; IsOffscreen = $false }
    }
}

function Invoke-DialogButton($Button) {
    $invoke = Get-Pattern $Button ([System.Windows.Automation.InvokePattern]::Pattern)
    if ($Button.Current.ClassName -eq 'Button' -and $Button.Current.NativeWindowHandle) {
        [DesktopInput]::ClickNativeButton([IntPtr]$Button.Current.NativeWindowHandle)
    } elseif ($invoke) {
        $invoke.Invoke()
    } else {
        Click-Element $Button
    }
}

function Get-EditValue($Element) {
    $value = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    if ($value) { return $value.Current.Value }
    if ($Element.Current.ClassName -eq 'Edit' -and $Element.Current.NativeWindowHandle) {
        return [DesktopInput]::ReadEdit([IntPtr]$Element.Current.NativeWindowHandle)
    }
}

function Set-EditValue($Element, [string]$Text) {
    $value = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    if ($value -and -not $value.Current.IsReadOnly) {
        $value.SetValue($Text)
    } elseif ($Element.Current.ClassName -eq 'Edit' -and $Element.Current.NativeWindowHandle) {
        [DesktopInput]::WriteEdit([IntPtr]$Element.Current.NativeWindowHandle, $Text)
    } else {
        throw 'File dialog edit exposes neither writable ValuePattern nor a native Edit HWND'
    }
}

function File-Name($Dialog) {
    Wait-Observation 'writable native file name field' {
        $fields = @(
            foreach ($id in @('1148', '1001')) {
                Find-Elements $Dialog $descendants @{ AutomationId = $id; ClassName = 'Edit'; IsOffscreen = $false }
                Find-Elements $Dialog $descendants @{ AutomationId = $id; IsOffscreen = $false }
            }
            foreach ($name in @('File name:', 'File name')) {
                foreach ($type in @($editType, [System.Windows.Automation.ControlType]::ComboBox)) {
                    Find-Elements $Dialog $descendants @{ Name = $name; ControlType = $type; IsOffscreen = $false }
                }
            }
        )
        foreach ($field in $fields) {
            $edit = Find-Element $field @{ ClassName = 'Edit'; IsOffscreen = $false }
            foreach ($element in @($edit, $field)) {
                if (-not $element) { continue }
                if ($element.Current.ClassName -eq 'Edit' -and $element.Current.NativeWindowHandle) { return $element }
                $value = Get-Pattern $element ([System.Windows.Automation.ValuePattern]::Pattern)
                if ($value -and -not $value.Current.IsReadOnly) { return $element }
            }
        }
    }
}

function Address-Edit($Dialog) {
    Focus-Window ([IntPtr]$Dialog.Current.NativeWindowHandle)
    [System.Windows.Forms.SendKeys]::SendWait('%d')
    Wait-Observation 'native dialog address bar path' {
        $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
        if ($focused.Current.ProcessId -eq $script:app.Id) {
            if ((Get-EditValue $focused) -match '^[A-Za-z]:\\') { $focused }
        }
    }
}

function Choose-Items($Dialog, [string]$Directory, [string[]]$Names) {
    Set-EditValue (Address-Edit $Dialog) $Directory
    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    for ($index = 0; $index -lt $Names.Count; $index++) {
        $name = $Names[$index]
        $item = Wait-Observation "chooser list item '$name' in $Directory" {
            $list = Find-Element $Dialog @{ Name = 'Items View' }
            if ($list) {
                $listType = [System.Windows.Automation.ControlType]::ListItem
                $candidate = Find-Element $list @{ Name = $name; ControlType = $listType }
                if ($candidate) { return $candidate }
                $baseName = [IO.Path]::GetFileNameWithoutExtension($name)
                if ($baseName -ne $name) {
                    Find-Element $list @{ Name = $baseName; ControlType = $listType }
                }
            }
        }
        $scroll = Get-Pattern $item ([System.Windows.Automation.ScrollItemPattern]::Pattern)
        if ($scroll) { $scroll.ScrollIntoView() }
        $selection = $item.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern)
        if ($index -eq 0) { $selection.Select() } else { $selection.AddToSelection() }
        if (-not $selection.Current.IsSelected) { throw "File dialog did not select $name" }
    }
}

function Assert-Chosen([string[]]$Paths) {
    $options = @('--message', 'chosen')
    foreach ($path in $Paths) { $options += @('--path', $path) }
    File-Trace @options
    Read-Card card $Paths
}

function File-Case([string]$Name) {
    $dialogKind = 'open'
    $tour = $Name
    $label = switch ($Name) {
        'open' { 'Open file' }
        'open-many' { 'Open files' }
        'folders' { 'Open folders' }
        'mixed' { 'Open files and folders' }
        'cancel' { $tour = 'open'; 'Open file' }
        'save' { $dialogKind = 'save'; 'Choose save path' }
        'overwrite' { $dialogKind = 'save'; $tour = 'save'; 'Choose save path' }
    }
    $fixtures = Join-Path $caseDir fixtures
    New-Item -ItemType Directory -Path $fixtures -Force | Out-Null
    Start-Yard file $tour
    Click-Yard $label
    File-Trace --message shown
    $dialog = Wait-Observation "common item dialog for '$label'" { Native-Dialog }
    Focus-Window ([IntPtr]$dialog.Current.NativeWindowHandle)
    Capture chooser
    Write-UiaTree $dialog chooser-uia.csv
    if ($Name -ne 'cancel') {
        $confirmLabel = switch ($Name) {
            { $_ -in 'folders', 'mixed' } { 'Select Folder' }
            { $_ -in 'save', 'overwrite' } { 'Save' }
            default { 'Open' }
        }
        $ok = Dialog-Button $dialog '1' $confirmLabel
        Driver-Log "Native #32770 dialog '$($dialog.Current.Name)', confirm button '$($ok.Current.Name)'"
    }
    switch ($Name) {
        'open' {
            $file = Join-Path $fixtures alpha.txt
            New-Item -ItemType File -Path $file | Out-Null
            Set-EditValue (File-Name $dialog) $file
            Invoke-DialogButton $ok
            Assert-Chosen @($file)
        }
        { $_ -in 'open-many', 'folders', 'mixed' } {
            $names = @('alpha.txt', 'bravo.txt')
            $type = 'File'
            if ($Name -ne 'open-many') {
                $names = @('alpha', 'bravo')
                $type = 'Directory'
                if ($ok.Current.Name -ne 'Select Folder') {
                    throw "Expected folder chooser, found confirm button '$($ok.Current.Name)'"
                }
            }
            if ($Name -eq 'mixed') { File-Trace --level WARN --message 'showing a folder chooser' }
            $paths = @($names | ForEach-Object { Join-Path $fixtures $_ })
            foreach ($path in $paths) { New-Item -ItemType $type -Path $path | Out-Null }
            Choose-Items $dialog $fixtures $names
            Capture selection
            Invoke-DialogButton $ok
            Assert-Chosen $paths
        }
        'cancel' {
            Invoke-DialogButton (Dialog-Button $dialog '2' Cancel)
            File-Trace --level INFO --message cancelled
            Read-Card card @('cancelled')
        }
        { $_ -in 'save', 'overwrite' } {
            $profileDir = $env:USERPROFILE.TrimEnd('\')
            $profileName = Split-Path -Leaf $profileDir
            $value = Get-EditValue (File-Name $dialog)
            $explorer = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -ErrorAction SilentlyContinue
            if ($value -cne 'Untitled.txt' -and ($value -cne 'Untitled' -or $explorer.HideFileExt -ne 1)) {
                throw "Expected Untitled.txt, found '$value' (HideFileExt=$($explorer.HideFileExt))"
            }
            # ID 1001 also belongs to the filename Edit. The breadcrumb
            # toolbar shows a folder name, which need not be an editable path.
            $address = Wait-Observation 'native Save As breadcrumb toolbar' {
                $bar = Find-Element $dialog @{
                    AutomationId = '1001'; ClassName = 'ToolbarWindow32'; IsOffscreen = $false
                }
                if ($bar -and $bar.Current.Name -like 'Address: *') { $bar.Current.Name }
            }
            Capture save-address
            if ($address -ne "Address: $profileName") {
                throw "Expected profile breadcrumb 'Address: $profileName', found '$address'"
            }
            Driver-Log "Initial folder '$address', displayed file name '$value' (HideFileExt=$($explorer.HideFileExt))"
            if ($Name -eq 'save') {
                $file = Join-Path $profileDir Untitled.txt
                if (Test-Path -LiteralPath $file) { throw "Unexpected pre-existing file $file" }
                Invoke-DialogButton $ok
                Assert-Chosen @($file)
                if (Test-Path -LiteralPath $file) { throw "Save unexpectedly wrote $file" }
                Driver-Log "No file exists at $file"
            } else {
                $file = Join-Path $profileDir "yard-overwrite-$($env:GITHUB_RUN_ID).txt"
                if (Test-Path -LiteralPath $file) { throw "Unexpected pre-existing fixture $file" }
                try {
                    Set-Content -LiteralPath $file -Value 'fixture contents'
                    $edit = Wait-Observation 'native Save As filename Edit (ID 1001)' {
                        Find-Element $dialog @{ AutomationId = '1001'; ClassName = 'Edit'; IsOffscreen = $false }
                    }
                    $editHandle = [IntPtr]$edit.Current.NativeWindowHandle
                    if ($editHandle -eq [IntPtr]::Zero) { throw 'Save As filename Edit has no native HWND' }
                    $fixtureName = Split-Path -Leaf $file
                    # Real keystrokes also update the common dialog's filename state.
                    Focus-Window ([IntPtr]$dialog.Current.NativeWindowHandle)
                    Click-Element $edit
                    [System.Windows.Forms.SendKeys]::SendWait('^a')
                    [System.Windows.Forms.SendKeys]::SendWait($fixtureName)
                    try {
                        [void](Wait-Observation "filename Edit to contain '$fixtureName'" {
                            [DesktopInput]::ReadEdit($editHandle) -ceq $fixtureName
                        } 3)
                    } finally {
                        $actualName = [DesktopInput]::ReadEdit($editHandle)
                        Driver-Log "Filename Edit HWND $editHandle before Save: '$actualName'"
                    }
                    if ($actualName -cne $fixtureName) { throw "Expected filename '$fixtureName', found '$actualName'" }
                    Capture overwrite-filename
                    Invoke-DialogButton $ok
                    $confirm = Wait-Observation 'Confirm Save As prompt' {
                        $prompt = Native-Dialog 'Confirm Save As'
                        if ($prompt) { return $prompt }
                        Find-Element $dialog @{ ClassName = '#32770'; Name = 'Confirm Save As' }
                    }
                    Capture confirmation
                    Write-UiaTree $confirm confirmation-uia.csv
                    $content = Wait-Observation 'Confirm Save As ContentText' {
                        $text = Find-Element $confirm @{ AutomationId = 'ContentText'; IsOffscreen = $false }
                        if ($text) { $text.Current.Name }
                    }
                    Driver-Log "Confirm Save As ContentText: $content"
                    if (-not $content.Contains($fixtureName)) { throw "Overwrite prompt does not name '$fixtureName'" }
                    $yes = Wait-Observation 'Confirm Save As Yes task button' {
                        $button = Find-Element $confirm @{ AutomationId = 'CommandButton_6'; IsOffscreen = $false }
                        if ($button) { return $button }
                        Find-Element $confirm @{ ClassName = 'CCPushButton'; Name = 'Yes'; IsOffscreen = $false }
                    }
                    $invoke = Get-Pattern $yes ([System.Windows.Automation.InvokePattern]::Pattern)
                    if ($invoke) {
                        $invoke.Invoke()
                        Driver-Log 'Confirmed Yes through InvokePattern'
                    } else {
                        Focus-Window ([IntPtr]$confirm.Current.NativeWindowHandle)
                        $bounds = $yes.Current.BoundingRectangle
                        if ($bounds.IsEmpty) { throw 'Confirm Save As Yes has no visible bounds' }
                        $x = [int]($bounds.X + $bounds.Width / 2)
                        $y = [int]($bounds.Y + $bounds.Height / 2)
                        $activated = $false
                        try {
                            $activated = [LegacyUia]::TryDefaultAction($x, $y, $script:app.Id, 'CommandButton_6')
                        } catch { Driver-Log "LegacyIAccessiblePattern unavailable: $_" }
                        if ($activated) {
                            Driver-Log 'Confirmed Yes through LegacyIAccessiblePattern'
                        } else {
                            [DesktopInput]::ClickWithSendInput($x, $y)
                            Driver-Log 'Clicked Yes through SendInput'
                        }
                    }
                    Assert-Chosen @($file)
                    if ((Get-Content -LiteralPath $file -Raw).Trim() -cne 'fixture contents') {
                        throw "Existing file contents changed: $file"
                    }
                    Driver-Log 'Confirmed Yes and the fixture contents survived'
                } finally {
                    Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
                }
            }
        }
    }
    $diagnostic = Join-Path $env:YARD_HOME 'logs/yard.log'
    [void](Wait-Observation 'yard.log' { Test-Path -LiteralPath $diagnostic })
    $errors = Select-String -LiteralPath $diagnostic -Pattern 'error.*could not show file dialog:'
    if ($errors) { throw ($errors -join ' ') }
    Driver-Log 'yard.log contains no chooser error'
}

function Toast-History([string]$AppId) {
    [Windows.UI.Notifications.ToastNotificationManager]::History.GetHistory($AppId)
}

function Toast-Xml([string]$Name, [object[]]$Toasts) {
    $document = [xml]"<history count='$($Toasts.Count)' />"
    foreach ($toast in $Toasts) {
        $entry = $document.CreateElement('entry')
        $entry.SetAttribute('tag', $toast.Tag)
        $entry.InnerXml = $toast.Content.GetXml()
        [void]$document.DocumentElement.AppendChild($entry)
    }
    $document.Save((Join-Path $caseDir "$Name.xml"))
    Driver-Log "GetHistory snapshot $Name.xml contains $($Toasts.Count) toast(s)"
    return ,$document
}

function Wait-ToastHistory([string]$AppId, [string]$Title, [string]$Body, [string]$Name) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $samples = 0
    $texts = @()
    do {
        $last = @(Toast-History $AppId)
        $samples++
        $texts = @()
        if ($last.Count -eq 1) {
            $xml = [xml]$last[0].Content.GetXml()
            $texts = @($xml.SelectNodes('//binding/text') | ForEach-Object { $_.InnerText })
            if ($texts -ccontains $Title -and $texts -ccontains $Body) {
                Driver-Log "GetHistory matched '$Title' / '$Body' after $($timer.ElapsedMilliseconds) ms ($samples samples)"
                return (Toast-Xml $Name $last)
            }
        }
        Start-Sleep -Milliseconds 100
    } while ($timer.Elapsed.TotalSeconds -lt 5)
    [void](Toast-Xml $Name $last)
    $detail = "GetHistory expected one toast '$Title' / '$Body' after $($timer.ElapsedMilliseconds) ms ($samples samples); last snapshot $Name.xml has $($last.Count) toast(s), text: $($texts -join ' / ')"
    Driver-Log $detail
    throw $detail
}

function Shell-Windows {
    foreach ($shell in @(Get-Process ShellExperienceHost, ShellHost, explorer -ErrorAction SilentlyContinue)) {
        foreach ($handle in [DesktopInput]::TopLevelWindows($shell.Id)) {
            try { [System.Windows.Automation.AutomationElement]::FromHandle($handle) }
            catch [System.Windows.Automation.ElementNotAvailableException] {}
        }
    }
}

function Center-Item([string]$Title, [string]$Body) {
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    foreach ($window in (Shell-Windows)) {
        try {
            $matches = Get-RawUiaDescendants $window | Where-Object {
                $current = $_.Current
                -not $current.IsOffscreen -and $current.Name -like "*$Title*"
            }
            foreach ($item in $matches) {
                if (-not $Body -or $item.Current.Name -like "*$Body*") { return $item }
                $parent = $walker.GetParent($item)
                for ($depth = 0; $parent -and $depth -lt 4; $depth++) {
                    if ($parent.Current.ControlType -eq [System.Windows.Automation.ControlType]::Window) { break }
                    $bodyNode = Get-RawUiaDescendants $parent | Where-Object {
                        -not $_.Current.IsOffscreen -and $_.Current.Name -like "*$Body*"
                    } | Select-Object -First 1
                    if ($bodyNode) { return $item }
                    $parent = $walker.GetParent($parent)
                }
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            # Skip transient shell windows while looking for the notification.
        }
    }
}

function Write-ShellTrees([string]$Image) {
    $index = 0
    foreach ($window in (Shell-Windows)) {
        $index++
        try {
            $process = Get-Process -Id $window.Current.ProcessId
            Write-UiaTree $window "$Image-$($process.ProcessName)-$index-uia.csv" -Raw
        } catch { Driver-Log "Shell UIA dump $index failed: $_" }
    }
}

function Capture-CenterPanel([string]$Image) {
    Capture $Image
    $path = Join-Path $caseDir "$Image.png"
    $bitmap = [Drawing.Bitmap]::new($path)
    try {
        $left = [Math]::Max(0, $bitmap.Width - 420)
        $panel = $bitmap.Clone([Drawing.Rectangle]::new(
            $left, 0, [Math]::Min(420, $bitmap.Width), $bitmap.Height),
            [Drawing.Imaging.PixelFormat]::Format24bppRgb)
        try { $panel.Save((Join-Path $caseDir "$Image-panel.png")) } finally { $panel.Dispose() }
    } finally { $bitmap.Dispose() }
    return $left
}

function Read-CenterScreen([string]$Image) {
    [void](Capture-CenterPanel $Image)
    $textPath = Join-Path $caseDir "$Image.txt"
    $ErrorActionPreference = 'Continue'
    $ocr = & $tesseract (Join-Path $caseDir "$Image-panel.png") stdout --psm 11 2>$null
    if ($LASTEXITCODE -ne 0) { throw "Notification Center OCR failed for $Image.png" }
    Set-Content -LiteralPath $textPath -Value $ocr -Encoding UTF8
    ($ocr -join ' ') -replace '\s+', ' '
}

function Center-DndPoint([string]$Image, [int]$HeaderY) {
    # When enabled, the toggle is the blue button in the panel header.
    $bitmap = [Drawing.Bitmap]::new((Join-Path $caseDir "$Image.png"))
    try {
        $points = @(
            for ($y = [Math]::Max(0, $HeaderY - 18); $y -lt [Math]::Min($HeaderY + 18, $bitmap.Height); $y++) {
                for ($x = [Math]::Max(0, $bitmap.Width - 190); $x -lt $bitmap.Width - 30; $x++) {
                    $pixel = $bitmap.GetPixel($x, $y)
                    if ($pixel.B -gt 130 -and $pixel.B -gt $pixel.R + 65 -and $pixel.G -gt $pixel.R + 25) {
                        [pscustomobject]@{ X = $x; Y = $y }
                    }
                }
            }
        )
        if ($points.Count -lt 100) { throw 'The blue Do not disturb toggle could not be located in the panel header' }
        $xs = $points | Measure-Object X -Minimum -Maximum
        $ys = $points | Measure-Object Y -Minimum -Maximum
        if ($xs.Maximum - $xs.Minimum -gt 40 -or $ys.Maximum - $ys.Minimum -gt 35) {
            throw 'Blue header pixels do not identify a single Do not disturb toggle'
        }
        $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
        [Drawing.Point]::new([int]($screen.Left + ($xs.Minimum + $xs.Maximum) / 2),
                             [int]($screen.Top + ($ys.Minimum + $ys.Maximum) / 2))
    } finally { $bitmap.Dispose() }
}

$dndEnabled = 'do\s*not\s*disturb\s*is\s*on|banners\s*for\s*priority\s*notifications'

function Disable-DoNotDisturb([string]$Image, [switch]$CenterOpen) {
    $panelMarker = 'do\s*not\s*disturb|notification\s*settings|clear\s*all|no\s*new\s*notifications'
    if (-not $CenterOpen) { [DesktopInput]::OpenNotificationCenter() }
    try {
        $before = Wait-Observation 'Notification Center header before posting' {
            $observed = Read-CenterScreen "$Image-before"
            if ($observed -match '\bNotifications\b' -and $observed -match $panelMarker) { $observed }
        } 4
        if ($before -match $dndEnabled) {
            $dnd = Center-Item 'Do not disturb' ''
            $toggle = if ($dnd) { Get-Pattern $dnd ([System.Windows.Automation.TogglePattern]::Pattern) }
            if ($toggle -and $toggle.Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On) {
                $toggle.Toggle()
            } else {
                $header = Read-CenterPoint "$Image-before" 'Notifications' 'Notifications' 'header'
                if (-not $header.Point) { throw "Notification Center heading not found in OCR: $($header.Observed)" }
                $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
                $point = Center-DndPoint "$Image-before" ($header.Point.Y - $screen.Top)
                Driver-Log "Do not disturb toggle click at ($($point.X), $($point.Y)), anchored to heading at Y=$($header.Point.Y)"
                [DesktopInput]::ClickWithSendInput($point.X, $point.Y)
            }
            Driver-Log 'Do not disturb toggle applied in this case.'
        }
        $after = Wait-Observation 'Notification Center open with Do not disturb off' {
            $observed = Read-CenterScreen "$Image-off"
            if ($observed -match '\bNotifications\b' -and $observed -match $panelMarker -and $observed -notmatch $dndEnabled) { $observed }
        } 4
        Driver-Log "Do not disturb verified off by Notification Center OCR ($Image-off.png): $after"
    } catch {
        $reason = $_.Exception.Message
        Driver-Log "Could not verify Do not disturb off before posting ($Image): $reason"
        try { Write-ShellTrees "$Image-diagnostic" } catch { Driver-Log "Shell UIA discovery failed: $_" }
        throw "Could not verify Do not disturb off ($Image): $reason"
    } finally { [System.Windows.Forms.SendKeys]::SendWait('{ESC}') }
}

function Read-CenterPoint([string]$Image, [string]$Title, [string]$Body, [string]$Target) {
    $left = Capture-CenterPanel $Image
    $tsv = Join-Path $caseDir "$Image-panel.tsv"
    $ErrorActionPreference = 'Continue'
    $rows = & $tesseract (Join-Path $caseDir "$Image-panel.png") stdout --psm 11 tsv 2>$null
    if ($LASTEXITCODE -ne 0) { throw "Tesseract TSV failed for $Image-panel.png" }
    Set-Content -LiteralPath $tsv -Value $rows -Encoding UTF8
    $json = & python $report notification-box $tsv $Title $Body $Target
    if ($LASTEXITCODE -ne 0) { throw "Could not read notification bounding boxes from $Image-panel.tsv" }
    $reading = $json | ConvertFrom-Json
    $point = $null
    if ($reading.point) {
        $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
        $x = $screen.Left + $left + $reading.point[0]
        $y = $screen.Top + $reading.point[1]
        if ($screen.Contains([int]$x, [int]$y)) { $point = [Drawing.Point]::new([int]$x, [int]$y) }
    }
    [pscustomobject]@{ Point = $point; Observed = ($reading.observed -join ' | ') }
}

function Click-CenterPoint($Point, [string]$Target, [string]$Image) {
    Driver-Log "Notification Center SendInput '$Target' at ($($Point.X), $($Point.Y)); see $Image.png and $Image-panel.tsv"
    [DesktopInput]::ClickWithSendInput($Point.X, $Point.Y)
}

function Activate-Toast([string]$Title, [string]$Body, [string]$Sender, [string]$Action, [string]$Image) {
    $observations = [System.Collections.Generic.List[string]]::new()
    try {
        Driver-Log "Opening Notification Center with Win+N for '$Title' from '$Sender'"
        [DesktopInput]::OpenNotificationCenter()
        $timer = [Diagnostics.Stopwatch]::StartNew()
        $recheckedDnd = $false
        do {
            $reading = Read-CenterPoint "$Image-center" $Title $Body 'body'
            if (-not $recheckedDnd -and $Sender -eq 'yard' -and $reading.Observed.Replace(' | ', ' ') -match $dndEnabled) {
                $recheckedDnd = $true
                Driver-Log "Do not disturb returned in $Image-center.png; rechecking platform readiness."
                Disable-DoNotDisturb "$Image-dnd-returned" -CenterOpen
                Test-ToastPlatform "$Image-recovery-history"
                [DesktopInput]::OpenNotificationCenter()
                $timer.Restart()
                continue
            }
            if ($reading.Point) { break }
            Start-Sleep -Milliseconds 150
        } while ($timer.Elapsed.TotalSeconds -lt 5)
        $observations.Add("center: $($reading.Observed)")
        if (-not $reading.Point) { throw "No OCR bounding box for toast '$Title' / '$Body'" }

        if (-not $Action) {
            Click-CenterPoint $reading.Point 'body' "$Image-center"
            return
        }

        [void][DesktopInput]::SetCursorPos($reading.Point.X, $reading.Point.Y)
        Driver-Log "Hovered '$Title' body at ($($reading.Point.X), $($reading.Point.Y))"
        Start-Sleep -Milliseconds 300
        $reading = Read-CenterPoint "$Image-hover" $Title $Body $Action
        $observations.Add("hover: $($reading.Observed)")
        Driver-Log $observations[$observations.Count - 1]
        if ($reading.Point) {
            Click-CenterPoint $reading.Point $Action "$Image-hover"
            return
        }

        $expand = Read-CenterPoint "$Image-collapse" $Title $Body 'expand'
        $observations.Add("before expand: $($expand.Observed)")
        Driver-Log $observations[$observations.Count - 1]
        if ($expand.Point) {
            Click-CenterPoint $expand.Point 'expand' "$Image-collapse"
            $timer.Restart()
            do {
                $reading = Read-CenterPoint "$Image-expanded" $Title $Body $Action
                if ($reading.Point) { break }
                Start-Sleep -Milliseconds 150
            } while ($timer.Elapsed.TotalSeconds -lt 3)
            $observations.Add("expanded: $($reading.Observed)")
            Driver-Log $observations[$observations.Count - 1]
            if ($reading.Point) {
                Click-CenterPoint $reading.Point $Action "$Image-expanded"
                return
            }
        } else {
            Driver-Log "No OCR anchor for the '$Title' toast expansion control."
        }

        for ($attempt = 1; $attempt -le 6; $attempt++) {
            [System.Windows.Forms.SendKeys]::SendWait('{TAB}')
            Start-Sleep -Milliseconds 175
            $reading = Read-CenterPoint "$Image-tab-$attempt" $Title $Body $Action
            $observations.Add("Tab $attempt : $($reading.Observed)")
            Driver-Log $observations[$observations.Count - 1]
            if ($reading.Point) {
                $actionFocused = $false
                try {
                    $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
                    $actionFocused = $focused -and $focused.Current.Name -eq $Action -and
                        $focused.Current.BoundingRectangle.Contains($reading.Point.X, $reading.Point.Y)
                } catch [System.Windows.Automation.ElementNotAvailableException] {
                    Driver-Log "UIA could not confirm keyboard focus on '$Action'; using its OCR bounds."
                }
                if ($actionFocused) {
                    Driver-Log "Pressing Enter on focused '$Action' confirmed by OCR"
                    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
                } else {
                    Click-CenterPoint $reading.Point $Action "$Image-tab-$attempt"
                }
                return
            }
        }
        $currentBody = Read-CenterPoint "$Image-before-context" $Title $Body 'body'
        if ($currentBody.Point) {
            [DesktopInput]::ClickWithSendInput($currentBody.Point.X, $currentBody.Point.Y, $true)
            Driver-Log "Right-clicked '$Title' at ($($currentBody.Point.X), $($currentBody.Point.Y))"
            Start-Sleep -Milliseconds 300
            $reading = Read-CenterPoint "$Image-context" $Title $Body $Action
            $observations.Add("context menu: $($reading.Observed)")
            Driver-Log $observations[$observations.Count - 1]
            if ($reading.Point) {
                Click-CenterPoint $reading.Point $Action "$Image-context"
                return
            }
        } else {
            $observations.Add("before context menu: $($currentBody.Observed)")
        }
        throw "No OCR bounding box for action '$Action' on '$Title'"
    } catch {
        $reason = $_.Exception.Message
        try { Write-ShellTrees "$Image-center" } catch { Driver-Log "Shell UIA discovery failed: $_" }
        try { [System.Windows.Forms.SendKeys]::SendWait('{ESC}') }
        catch { Driver-Log "Notification Center close failed: $_" }
        $seen = if ($observations.Count) { $observations -join '; ' } else { 'no OCR observation available' }
        throw [ToastSurfaceUnavailableException]::new("Notification Center: $reason. OCR saw: $seen")
    }
}

$probeId = 'vn.risotech.yard.runner.probe'
$probeTitle = 'YARD runner probe'
$probeBody = 'Activation test'

function New-ProbeToast {
    $xml = [Windows.Data.Xml.Dom.XmlDocument]::new()
    $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>$probeTitle</text><text>$probeBody</text></binding></visual></toast>")
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    $toast.Tag = 'platform-probe'
    return $toast
}

function Show-ProbeToast($Notifier, $Toast, [string]$HistoryName) {
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            $Notifier.Show($Toast)
            [void](Wait-ToastHistory $probeId $probeTitle $probeBody $HistoryName)
            Driver-Log "Notification platform confirmed by probe history on attempt $attempt."
            return
        } catch {
            Driver-Log "Probe delivery attempt $attempt failed: $($_.Exception.Message)"
            if ($attempt -eq 3) { throw }
            Start-Sleep -Seconds 1
        }
    }
}

function Test-ToastPlatform([string]$HistoryName) {
    $key = "HKCU:\Software\Classes\AppUserModelId\$probeId"
    try {
        [void](New-Item $key -Force)
        [void](New-ItemProperty $key -Name DisplayName -Value 'YARD probe' -PropertyType String -Force)
        $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($probeId)
        Show-ProbeToast $notifier (New-ProbeToast) $HistoryName
    } finally {
        try { [Windows.UI.Notifications.ToastNotificationManager]::History.Clear($probeId) }
        catch { Driver-Log "Probe history cleanup failed: $_" }
        Remove-Item $key -Force -ErrorAction SilentlyContinue
    }
}

function Toast-Probe {
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null
    [Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType=WindowsRuntime] | Out-Null
    Driver-Log (Get-Service WpnService, WpnUserService* -ErrorAction SilentlyContinue | Out-String)
    Driver-Log (Get-Process explorer, ShellExperienceHost, ShellHost -ErrorAction SilentlyContinue |
        Select-Object Name, Id, SessionId | Out-String)
    foreach ($key in @('HKCU:\Software\Microsoft\Windows\CurrentVersion\PushNotifications',
                       'HKCU:\Software\Policies\Microsoft\Windows\Explorer',
                       'HKCU:\Software\Policies\Microsoft\Windows\CurrentVersion\PushNotifications',
                       'HKLM:\Software\Policies\Microsoft\Windows\CurrentVersion\PushNotifications')) {
        if (Test-Path $key) { Driver-Log (Get-ItemProperty $key | Out-String) }
    }
    $key = "HKCU:\Software\Classes\AppUserModelId\$probeId"
    $activation = $null
    $stage = 'check the runner toast preference'
    try {
        Driver-Log "Toast probe: $stage"
        $preferences = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\PushNotifications'
        $setting = Get-ItemProperty -LiteralPath $preferences -Name ToastEnabled -ErrorAction SilentlyContinue
        if ($null -eq $setting -or $setting.ToastEnabled -ne 1) {
            if (-not (Test-Path $preferences)) { [void](New-Item -Path $preferences) }
            [void](New-ItemProperty -LiteralPath $preferences -Name ToastEnabled -Value 1 -PropertyType DWord -Force)
            Driver-Log "Set runner ToastEnabled=1 (previous value: '$($setting.ToastEnabled)')"
        }
        $stage = 'register probe AppUserModelID'
        Driver-Log "Toast probe: $stage"
        [void](New-Item $key -Force)
        [void](New-ItemProperty $key -Name DisplayName -Value 'YARD probe' -PropertyType String -Force)
        $hr = [DesktopInput]::SetCurrentProcessExplicitAppUserModelID($probeId)
        if ($hr -ne 0) { [Runtime.InteropServices.Marshal]::ThrowExceptionForHR($hr) }
        $stage = 'create probe toast and subscribe to Activated'
        Driver-Log "Toast probe: $stage"
        $toast = New-ProbeToast
        $activation = [ToastActivation]::new([Windows.UI.Notifications.ToastNotification], $toast)
        $stage = 'create toast notifier'
        Driver-Log "Toast probe: $stage"
        $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($probeId)
        if ($null -eq $notifier) { throw 'CreateToastNotifier returned null' }
        # PowerShell 5.1 returned null for Setting on the first hosted image.
        # The delivery, history and activation checks below test the capability directly.
        $stage = 'verify Do not disturb off'
        Driver-Log "Toast probe: $stage"
        Disable-DoNotDisturb 'probe-dnd'
        $stage = 'confirm notification platform with probe toast history'
        Driver-Log "Toast probe: $stage"
        Show-ProbeToast $notifier $toast probe-history
        $script:notificationPlatformReady = $true
        $stage = 'find and activate the probe toast'
        Driver-Log "Toast probe: $stage"
        Activate-Toast 'YARD runner probe' 'Activation test' 'YARD probe' '' probe-banner
        $stage = 'wait for the WinRT Activated callback'
        Driver-Log "Toast probe: $stage"
        [void](Wait-Observation 'WinRT ToastNotification.Activated callback' { $activation.Fired } 5)
        Driver-Log 'WinRT Activated callback received'
    } catch {
        throw "Toast probe failed at ${stage}: $($_.Exception.Message)"
    } finally {
        try { if ($activation) { $activation.Dispose() } } catch { Driver-Log "Probe handler cleanup: $_" }
        try { [Windows.UI.Notifications.ToastNotificationManager]::History.Clear($probeId) }
        catch { Driver-Log "Probe history cleanup: $_" }
        Remove-Item $key -Force -ErrorAction SilentlyContinue
    }
}

function Assert-ToastRegistration {
    $registration = Get-ItemProperty -LiteralPath $yardRegistrationPath
    if ($registration.DisplayName -cne 'yard') { throw "Registered display name is '$($registration.DisplayName)'" }
    Driver-Log "AppUserModelId $yardId registered as yard after posting"
}

function Post-Toast([string]$Label, [string]$Tag, [int]$Count, [string]$Title, [string]$Body, [switch]$Mouse) {
    Click-Yard $Label -Mouse:$Mouse
    if ($Mouse) {
        try { Trace button-click --field id=post --minimum $Count --timeout 2 }
        catch {
            if ($_.Exception.Message -notlike 'Expected * button-click *') { throw }
            Driver-Log "Mouse click for '$Label' did not produce the expected button-click trace; retrying once."
            Click-Yard $Label -Mouse
            Trace button-click --field id=post --minimum $Count --timeout 2
        }
    }
    $actionCount = if ($Tag -eq 'message') { 2 } else { 0 }
    Notify-Trace --field "tag=$Tag" --field kind=show --message posted --event-field "title=$Title" --event-field "actions=$actionCount" --minimum $Count
    $history = Wait-ToastHistory $yardId $Title $Body "post-$Count"
    if ($Count -eq 1) { Assert-ToastRegistration }
    return ,$history
}

function Check-Response([string]$Tag, [string]$Action) {
    Trace notification-response --field extension=notification_tour --field "tag=$Tag" --field "action=$Action" --message handled
    $response = if ($Action) { $Action } else { 'body' }
    Focus-Window ([IntPtr]$script:yardWindow.Current.NativeWindowHandle)
    Read-Card "card-$response" @("last response: $response, tag $Tag")
}

function Clear-ToastHistory {
    [Windows.UI.Notifications.ToastNotificationManager]::History.Clear($yardId)
}

function Start-AwayWindow {
    $code = 'Add-Type -AssemblyName System.Windows.Forms; $form = New-Object Windows.Forms.Form; $form.Text = "YARD focus test"; $form.TopMost = $true; $form.ShowDialog()'
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code))
    $script:other = Start-Process (Join-Path $PSHOME powershell.exe) -ArgumentList @(
        '-NoProfile', '-STA', '-EncodedCommand', $encoded
    ) -PassThru
    Wait-Observation 'independent focus-test form' {
        $window = [DesktopInput]::FindWindow($script:other.Id, '', 'YARD focus test')
        if ($window -ne [IntPtr]::Zero) { $window }
    } 4
}

function Post-ActionToast([int]$Count) {
    $xml = Post-Toast 'Post with buttons' message $Count 'New message' 'Reply, or mark it read'
    if (-not $xml.SelectSingleNode('//action[@content="Reply" and @arguments="reply"]') -or
        -not $xml.SelectSingleNode('//action[@content="Mark read" and @arguments="read"]')) {
        throw "GetHistory post-$Count.xml is missing Reply/reply or Mark read/read"
    }
}

function Notification-Case([string]$Name) {
    $tour = if ($Name -eq 'in-front') { 'away' } else { $Name -replace '-(activation|post)$', '' }
    Start-Yard notification $tour
    if (Test-Path -LiteralPath $yardRegistrationPath) {
        Clear-ToastHistory
        [void](Wait-Observation 'empty YARD toast history before the case' { @(Toast-History $yardId).Count -eq 0 })
    }
    switch ($Name) {
        { $_ -in 'simple-post', 'simple-activation' } {
            [void](Post-Toast Post hello 1 Hello 'From the notification tour' -Mouse:($Name -eq 'simple-post'))
            if ($Name -eq 'simple-activation') {
                Activate-Toast Hello 'From the notification tour' yard '' toast
                Check-Response hello ''
            }
        }
        'actions-post' { Post-ActionToast 1 }
        'actions-activation' {
            $count = 0
            foreach ($action in @('Reply', 'Mark read', '')) {
                $count++
                Post-ActionToast $count
                Activate-Toast 'New message' 'Reply, or mark it read' yard $action "toast-$count"
                $id = switch ($action) { 'Reply' { 'reply' } 'Mark read' { 'read' } default { '' } }
                Check-Response message $id
                Clear-ToastHistory
                [void](Wait-Observation 'empty history after activation' { @(Toast-History $yardId).Count -eq 0 })
            }
        }
        'replace' {
            $firstTag = $null
            foreach ($i in 1..3) {
                $xml = Post-Toast 'Post count' counter $i Counter "Count $i" -Mouse
                $tag = $xml.SelectSingleNode('/history/entry').GetAttribute('tag')
                if (-not $tag -or ($firstTag -and $tag -cne $firstTag)) {
                    throw "Expected the tag '$firstTag' to persist across posts, found '$tag' in post-$i.xml"
                }
                $firstTag = $tag
            }
            Capture count-3
        }
        'dismiss' {
            [void](Post-Toast Post dismissable 1 Dismissable 'Dismiss me from the tour')
            Capture before-dismiss
            Click-Yard Dismiss
            Notify-Trace --field tag=dismissable --field kind=dismiss --message dismissed
            try {
                [void](Wait-Observation 'empty YARD toast history after Dismiss' {
                    @(Toast-History $yardId).Count -eq 0
                } 5)
            } finally {
                [void](Toast-Xml after-dismiss @(Toast-History $yardId))
                Capture after-dismiss
            }
        }
        'away' {
            $otherHandle = Start-AwayWindow
            Focus-Window ([IntPtr]$script:yardWindow.Current.NativeWindowHandle)
            Click-Yard 'Post in five seconds'
            Focus-Window $otherHandle
            $foreground = [DesktopInput]::GetForegroundWindow()
            if ($foreground -ne $otherHandle -or $foreground -eq [IntPtr]$script:yardWindow.Current.NativeWindowHandle) {
                throw "Expected focus-test HWND $otherHandle instead of YARD, found $foreground"
            }
            Driver-Log "Focus-test HWND $foreground is foreground and YARD is inactive"
            Trace notification-tour-away --level INFO --message 'posted: no window is in front'
            Notify-Trace --field tag=away --field kind=show --message posted
            [void](Wait-ToastHistory $yardId 'While you were away' 'Posted from the tour' away)
            Assert-ToastRegistration
            Capture away-toast
            Focus-Window ([IntPtr]$script:yardWindow.Current.NativeWindowHandle)
            Read-Card card @('posted')
        }
        'in-front' {
            Click-Yard 'Post in five seconds'
            Trace notification-tour-away --level INFO --message 'not posted: a window is in front'
            if ([DesktopInput]::GetForegroundWindow() -ne [IntPtr]$script:yardWindow.Current.NativeWindowHandle) {
                throw 'YARD was not foreground when the timer completed'
            }
            Read-Card card @('not posted: a window is in front')
            $history = @(Toast-History $yardId)
            [void](Toast-Xml in-front $history)
            if ($history.Count) { throw "Unexpected toast while YARD was foreground ($($history.Count))" }
        }
    }
}

function Write-Result([string]$Directory, [string]$Status, [string]$Detail) {
    New-Item -ItemType Directory -Path $Directory -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $Directory result.txt) -Encoding UTF8 -Value @($Status, $Detail)
}

function Run-Case([string]$Name, [scriptblock]$Test, [string]$FailureStatus = 'FAIL') {
    $caseDir = Join-Path $results $Name
    New-Item -ItemType Directory -Path $caseDir -Force | Out-Null
    Write-Host "Running $Name"
    $status = 'PASS'
    $detail = 'All checks passed. See checks.txt for trace and OS evidence.'
    $uiaFallbacks = [System.Collections.Generic.List[string]]::new()
    try {
        foreach ($process in $script:leftoverProcesses.ToArray()) {
            Stop-TestProcess $process
            [void]$script:leftoverProcesses.Remove($process)
        }
        & $Test
    } catch [ToastSurfaceUnavailableException] {
        $status = 'BLOCKED'
        $detail = $_.Exception.Message
        Driver-Log $detail
    } catch {
        $status = $FailureStatus
        $detail = $_.Exception.Message
        Driver-Log ($_ | Out-String)
        try { Capture failure } catch { Driver-Log "Screenshot failed: $_" }
    } finally {
        foreach ($process in @($script:app, $script:other)) {
            if (-not $process) { continue }
            try { Stop-TestProcess $process }
            catch {
                Driver-Log "Process cleanup failed: $_"
                $script:leftoverProcesses.Add($process)
                if ($status -eq 'PASS') { $detail = "Process cleanup failed: $_" }
                else { $detail += " Process cleanup failed: $_" }
                $status = 'FAIL'
            }
        }
        $script:app = $null
        $script:other = $null
        $script:yardWindow = $null
        $script:yardHandle = [IntPtr]::Zero
        $env:YARD_HOME = $null
        $env:FILE_DIALOG_TOUR = $null
        $env:NOTIFICATION_TOUR = $null
        $env:YARD_LOG = $null
        $env:ZED_LOG = $null
    }
    if ($status -eq 'PASS' -and $Name -in @('simple-post', 'actions-post', 'replace', 'dismiss', 'away', 'in-front')) {
        $detail += ' Notification delivery check: history only.'
    }
    if ($status -eq 'PASS' -and $uiaFallbacks.Count) {
        $detail += " UIA did not expose the button: $($uiaFallbacks -join ', '). Coordinate fallback used."
    }
    Write-Result $caseDir $status $detail
    if ($status -ne 'PASS') { return $detail }
}

function Build-Feature([string]$Feature, [string]$Commit, [string[]]$Names) {
    $log = Join-Path $results "build-$Feature.log"
    Push-Location $source
    try {
        # PowerShell 5.1 wraps native stderr as errors when redirected.
        $ErrorActionPreference = 'Continue'
        & git checkout --detach $Commit *> $log
        if ($LASTEXITCODE -eq 0) { & cargo build --locked --package yard --features dev *>> $log }
        if ($LASTEXITCODE -eq 0) { return $true }
    } finally {
        Pop-Location
    }
    foreach ($name in $Names) {
        Write-Result (Join-Path $results $name) BLOCKED "Checkout or build failed. See build-$Feature.log."
    }
    return $false
}

New-Item -ItemType Directory -Path $results -Force | Out-Null
$os = Get-CimInstance Win32_OperatingSystem
Set-Content -LiteralPath (Join-Path $results system.txt) -Encoding UTF8 -Value (
    "$($os.Caption), version $($os.Version), build $($os.BuildNumber)."
)
$fileCases = @('open', 'open-many', 'folders', 'mixed', 'save', 'overwrite', 'cancel')
$notificationCases = @('simple-post', 'actions-post', 'replace', 'dismiss', 'away', 'in-front')
$activationCases = @('simple-activation', 'actions-activation')
$script:leftoverProcesses = [System.Collections.Generic.List[System.Diagnostics.Process]]::new()
if (Build-Feature file $env:FILE_COMMIT $fileCases) {
    foreach ($case in $fileCases) { [void](Run-Case $case { File-Case $case }) }
}

if (Build-Feature notification $env:NOTIFICATION_COMMIT ($notificationCases + $activationCases)) {
    $script:notificationPlatformReady = $false
    $probeIssue = Run-Case toast-probe { Toast-Probe } BLOCKED
    foreach ($case in ($notificationCases + $activationCases)) {
        if ($script:notificationPlatformReady) { [void](Run-Case $case { Notification-Case $case }) }
        else { Write-Result (Join-Path $results $case) BLOCKED "Toast preflight: $probeIssue" }
    }
    try { Clear-ToastHistory } catch { Write-Warning "Toast history cleanup failed: $_" }
}
exit 0
