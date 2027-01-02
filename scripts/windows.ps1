# Windows PowerShell 5.1 projects the WinRT APIs used here.
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [Console]::OutputEncoding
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
    [DllImport("user32.dll")] public static extern uint GetClipboardSequenceNumber();
    [DllImport("user32.dll")] public static extern IntPtr GetWindow(IntPtr window, uint command);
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
    [StructLayout(LayoutKind.Sequential)]
    struct KeyboardInput { public ushort Key, Scan; public uint Flags, Time; public UIntPtr Extra; }
    [StructLayout(LayoutKind.Explicit)]
    struct KeyboardUnion {
        [FieldOffset(0)] public MouseInput Padding;
        [FieldOffset(0)] public KeyboardInput Keyboard;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct KeyboardPacket { public uint Type; public KeyboardUnion Data; }
    [DllImport("user32.dll", EntryPoint = "SendInput", SetLastError = true)]
    static extern uint SendKeyboardInput(uint count, KeyboardPacket[] input, int size);
    [StructLayout(LayoutKind.Sequential)]
    struct WindowRect { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    struct WindowPoint { public int X, Y; }
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetWindowRect(IntPtr window, out WindowRect rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetClientRect(IntPtr window, out WindowRect rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool ClientToScreen(IntPtr window, ref WindowPoint point);
    [DllImport("user32.dll")]
    public static extern bool IsZoomed(IntPtr window);
    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr window, int command);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);
    [DllImport("user32.dll")] static extern bool ShowWindowAsync(IntPtr window, int command);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width, int height, uint flags);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(WindowPoint point);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr window, uint flags);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool MoveWindow(IntPtr window, int x, int y, int width, int height, bool repaint);
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    public static extern int SetCurrentProcessExplicitAppUserModelID(string appId);
    public static int[] GetWindowBounds(IntPtr window) {
        WindowRect rect;
        if (!GetWindowRect(window, out rect)) return null;
        return new int[] { rect.Left, rect.Top, rect.Right, rect.Bottom };
    }
    public static int[] GetClientBounds(IntPtr window) {
        WindowRect rect;
        if (!GetClientRect(window, out rect)) return null;
        var origin = new WindowPoint { X = 0, Y = 0 };
        if (!ClientToScreen(window, ref origin)) return null;
        return new int[] { origin.X, origin.Y, origin.X + (rect.Right - rect.Left), origin.Y + (rect.Bottom - rect.Top) };
    }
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
    public static string GetWindowClassName(IntPtr window) {
        var name = new StringBuilder(256);
        return GetClassName(window, name, name.Capacity) > 0 ? name.ToString() : String.Empty;
    }
    public static IntPtr[] TopLevelWindowsOfClass(uint processId, string className) {
        if (String.IsNullOrEmpty(className)) throw new ArgumentException("A window class is required", "className");
        var windows = new System.Collections.Generic.List<IntPtr>();
        EnumWindows(delegate(IntPtr window, IntPtr state) {
            uint owner;
            GetWindowThreadProcessId(window, out owner);
            if (owner == processId && IsWindowVisible(window) &&
                String.Equals(GetWindowClassName(window), className, StringComparison.Ordinal)) windows.Add(window);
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
    static readonly System.Collections.Generic.Dictionary<long, int> ConsoleMinimizeCounts =
        new System.Collections.Generic.Dictionary<long, int>();
    static readonly System.Collections.Generic.List<string> LastMinimizedConsoles =
        new System.Collections.Generic.List<string>();
    public static void ResetConsoleMinimizeCounts() {
        ConsoleMinimizeCounts.Clear();
        LastMinimizedConsoles.Clear();
    }
    public static string[] TakeMinimizedConsoleDetails() {
        var details = LastMinimizedConsoles.ToArray();
        LastMinimizedConsoles.Clear();
        return details;
    }
    public static int MinimizeHarnessConsoles(IntPtr target) {
        LastMinimizedConsoles.Clear();
        int session;
        using (var harness = System.Diagnostics.Process.GetCurrentProcess()) {
            session = harness.SessionId;
        }
        int count = 0;
        EnumWindows(delegate(IntPtr window, IntPtr state) {
            uint owner;
            GetWindowThreadProcessId(window, out owner);
            if (window == target || !IsWindowVisible(window) || IsIconic(window)) return true;
            var name = new StringBuilder(256);
            GetClassName(window, name, name.Capacity);
            string className = name.ToString();
            if (className != "ConsoleWindowClass" && className != "CASCADIA_HOSTING_WINDOW_CLASS") return true;
            // Default-terminal handoff may launch outside the harness tree.
            // This throwaway runner permits console hosts in our session,
            // but never YARD, Explorer, or windows from another session.
            string nameOfProcess;
            try {
                using (var process = System.Diagnostics.Process.GetProcessById((int)owner)) {
                    if (process.SessionId != session) return true;
                    nameOfProcess = process.ProcessName.ToLowerInvariant();
                    if (nameOfProcess != "conhost" && nameOfProcess != "openconsole" && nameOfProcess != "windowsterminal") return true;
                }
            } catch (ArgumentException) { return true; }
              catch (InvalidOperationException) { return true; }
              catch (System.ComponentModel.Win32Exception) { return true; }
            if (ShowWindowAsync(window, 6)) { // SW_MINIMIZE; never restored by the harness.
                count++;
                long key = window.ToInt64();
                int seen;
                ConsoleMinimizeCounts.TryGetValue(key, out seen);
                seen++;
                ConsoleMinimizeCounts[key] = seen;
                LastMinimizedConsoles.Add(String.Format(
                    "HWND={0} class={1} process={2} count={3}", window, className, nameOfProcess, seen));
            }
            return true;
        }, IntPtr.Zero);
        return count;
    }
    public static void TryForegroundWithAlt(IntPtr window) {
        // Only VK_MENU down/up: release the foreground lock, no other keys.
        var down = new KeyboardPacket { Type = 1, Data = new KeyboardUnion { Keyboard = new KeyboardInput { Key = 0x12 } } };
        var up = new KeyboardPacket { Type = 1, Data = new KeyboardUnion { Keyboard = new KeyboardInput { Key = 0x12, Flags = 2 } } };
        int size = Marshal.SizeOf(typeof(KeyboardPacket));
        if (SendKeyboardInput(2, new KeyboardPacket[] { down, up }, size) != 2) {
            SendKeyboardInput(1, new KeyboardPacket[] { up }, size); // Never leave Alt held on partial insertion.
            throw new InvalidOperationException("Foreground Alt release could not be inserted");
        }
        SetForegroundWindow(window);
    }
    public static void RaiseForFocus(IntPtr window) {
        // Restore only minimized windows; restoring a maximized window would
        // alter the very bounds some runner cases are checking.
        if (IsIconic(window)) ShowWindowAsync(window, 9); // SW_RESTORE
        // HWND_TOP, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE |
        // SWP_SHOWWINDOW | SWP_ASYNCWINDOWPOS. Never touch other windows.
        if (!SetWindowPos(window, IntPtr.Zero, 0, 0, 0, 0, 0x4053))
            throw new System.ComponentModel.Win32Exception();
    }
    public static bool TryClickFocusTitle(IntPtr window) {
        WindowRect rect;
        if (!GetWindowRect(window, out rect) || rect.Right - rect.Left < 160 || rect.Bottom - rect.Top < 32)
            return false;
        uint dpi = GetDpiForWindow(window);
        int inset = Math.Max(12, (int)((dpi == 0 ? 96 : dpi) / 6));
        int y = Math.Min(rect.Bottom - 2, rect.Top + inset);
        // Stay in the middle of the title bar, away from window buttons.
        foreach (int percent in new int[] { 50, 40, 60 }) {
            int x = rect.Left + (int)(((long)rect.Right - rect.Left) * percent / 100);
            IntPtr hit = WindowFromPoint(new WindowPoint { X = x, Y = y });
            if (hit == IntPtr.Zero || (hit != window && GetAncestor(hit, 2) != window)) continue; // GA_ROOT
            if (!SetCursorPos(x, y)) continue;
            // Re-check immediately before injecting the click, after moving
            // the cursor (which may itself trigger a tooltip or overlay).
            hit = WindowFromPoint(new WindowPoint { X = x, Y = y });
            if (hit != window && (hit == IntPtr.Zero || GetAncestor(hit, 2) != window)) continue;
            ClickWithSendInput(x, y);
            return true;
        }
        return false;
    }
    public static void ClickNativeButton(IntPtr window) {
        // Deliver BM_CLICK on the dialog thread. Save may enter a modal overwrite prompt.
        if (!PostMessage(window, 0x00f5, UIntPtr.Zero, IntPtr.Zero))
            throw new System.ComponentModel.Win32Exception();
    }
    public static void CancelNativeDialog(IntPtr window) {
        // WM_COMMAND with IDCANCEL only; never activate the default Print action.
        if (!PostMessage(window, 0x0111, new UIntPtr(2), IntPtr.Zero))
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
    public static void Drag(int fromX, int fromY, int toX, int toY) {
        if (!SetCursorPos(fromX, fromY)) throw new InvalidOperationException("SetCursorPos failed");
        Thread.Sleep(150);
        SendMouseButton(2);
        try {
            for (int step = 1; step <= 12; step++) {
                Thread.Sleep(70);
                if (!SetCursorPos(fromX + (toX - fromX) * step / 12, fromY + (toY - fromY) * step / 12))
                    throw new InvalidOperationException("SetCursorPos failed during drag");
            }
            Thread.Sleep(200);
        } finally { SendMouseButton(4); }
    }
    static void SendMouseButton(uint flag) {
        var input = new Input[] { new Input { Mouse = new MouseInput { Flags = flag } } };
        if (SendInput(1, input, Marshal.SizeOf(typeof(Input))) != 1)
            throw new System.ComponentModel.Win32Exception();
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
    public static void ScrollWheel(int x, int y, int delta, int repeats) {
        if (!SetCursorPos(x, y)) throw new InvalidOperationException("SetCursorPos failed");
        Thread.Sleep(40);
        for (int i = 0; i < repeats; i++) {
            var input = new Input[] {
                new Input { Mouse = new MouseInput { Data = unchecked((uint)delta), Flags = 0x0800u } }
            };
            if (SendInput(1, input, Marshal.SizeOf(typeof(Input))) != 1)
                throw new System.ComponentModel.Win32Exception();
            Thread.Sleep(35);
        }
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
        IElement ElementFromHandle(IntPtr window);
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
    public static void ProbeWindow(IntPtr window) {
        // Use a fresh native UIA client to discover the provider before the
        // older managed client walks it. A cached HWND host proxy can have no
        // descendants even though the application's window is already drawn.
        var type = Type.GetTypeFromCLSID(new Guid("ff48dba4-60ef-4201-aa87-54103eef594e"));
        var client = (IAutomation)Activator.CreateInstance(type);
        try {
            var element = client.ElementFromHandle(window);
            try { element.GetCurrentPropertyValue(30003); }
            finally { Marshal.ReleaseComObject(element); }
        } finally { Marshal.ReleaseComObject(client); }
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

public sealed class DesktopInputUnavailableException : Exception {
    public DesktopInputUnavailableException(string message) : base(message) {}
}

public sealed class OcrTimedOutException : Exception {
    public OcrTimedOutException(string message) : base(message) {}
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

function Read-YardClipboard([scriptblock]$Copy, [int]$Seconds = 12) {
    # Sequence reads never open the clipboard. Do not poll GetText while YARD
    # is handling Copy: doing so can make its OpenClipboard call fail.
    $before = [DesktopInput]::GetClipboardSequenceNumber()
    & $Copy | Out-Null
    [void](Wait-Observation 'YARD clipboard sequence change' {
        [DesktopInput]::GetClipboardSequenceNumber() -ne $before
    } $Seconds)
    for ($attempt = 0; $attempt -lt 5; $attempt++) {
        try { return [Windows.Forms.Clipboard]::GetText() }
        catch [System.Runtime.InteropServices.ExternalException] {
            if ($attempt -eq 4) { throw }
            Start-Sleep -Milliseconds 100
        }
    }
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

function Get-WorkArea([IntPtr]$Handle = [IntPtr]::Zero) {
    if ($Handle -ne [IntPtr]::Zero) {
        $area = [System.Windows.Forms.Screen]::FromHandle($Handle).WorkingArea
        if ($area.Width -gt 0 -and $area.Height -gt 0) { return $area }
    }
    [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
}

function Fit-YardWindowToWorkArea([IntPtr]$Handle) {
    $wa = Get-WorkArea $Handle
    if ($wa.Width -le 0 -or $wa.Height -le 0) { return }
    $bounds = [DesktopInput]::GetWindowBounds($Handle)
    if ([DesktopInput]::IsZoomed($Handle)) {
        if ($bounds -and $bounds[0] -ge ($wa.Left - 12) -and $bounds[1] -ge ($wa.Top - 12) -and
            $bounds[2] -le ($wa.Right + 12) -and $bounds[3] -le ($wa.Bottom + 12)) {
            return
        }
        [void][DesktopInput]::ShowWindow($Handle, 9)
        Start-Sleep -Milliseconds 100
        $bounds = [DesktopInput]::GetWindowBounds($Handle)
    }
    if ($bounds -and ($bounds[2] - $bounds[0]) -gt 0 -and ($bounds[3] - $bounds[1]) -gt 0) {
        $curW = $bounds[2] - $bounds[0]
        $curH = $bounds[3] - $bounds[1]
        $targetW = [Math]::Min($curW, $wa.Width)
        $targetH = [Math]::Min($curH, $wa.Height)
        $targetX = [Math]::Max($wa.Left, [Math]::Min($wa.Right - $targetW, $bounds[0]))
        $targetY = [Math]::Max($wa.Top, [Math]::Min($wa.Bottom - $targetH, $bounds[1]))
        if ($bounds[0] -eq $targetX -and $bounds[1] -eq $targetY -and $curW -eq $targetW -and $curH -eq $targetH) {
            return
        }
    } else {
        $targetX = $wa.X
        $targetY = $wa.Y
        $targetW = $wa.Width
        $targetH = $wa.Height
    }
    if (-not [DesktopInput]::MoveWindow($Handle, $targetX, $targetY, $targetW, $targetH, $true)) {
        throw "MoveWindow to fit work area ($targetX,$targetY ${targetW}x${targetH}) failed."
    }
    Start-Sleep -Milliseconds 200
    Driver-Log "Fitted YARD window to work area ($targetX,$targetY ${targetW}x${targetH}; WorkingArea=$($wa.X),$($wa.Y) $($wa.Width)x$($wa.Height))."
}

function Test-ElementInWindow($Element, [IntPtr]$Handle) {
    if (-not $Element -or $Handle -eq [IntPtr]::Zero) { return $false }
    $target = $Handle.ToInt64()
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $node = $Element
    while ($node) {
        try {
            if ($node.Current.NativeWindowHandle -eq $target) { return $true }
            $node = $walker.GetParent($node)
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            return $false
        }
    }
    $false
}

function Get-PointVisibility([int]$X, [int]$Y, [IntPtr]$Handle) {
    $windowBounds = [System.Windows.Automation.AutomationElement]::FromHandle($Handle).Current.BoundingRectangle
    $workArea = Get-WorkArea $Handle
    $inWindow = (-not $windowBounds.IsEmpty) -and ($X -ge $windowBounds.Left) -and ($X -lt $windowBounds.Right) -and ($Y -ge $windowBounds.Top) -and ($Y -lt $windowBounds.Bottom)
    $inWorkArea = ($workArea.Width -gt 0 -and $workArea.Height -gt 0) -and $workArea.Contains($X, $Y)
    [pscustomobject]@{
        Valid = ($inWindow -and $inWorkArea)
        InWindow = $inWindow
        InWorkArea = $inWorkArea
        X = $X
        Y = $Y
        WorkArea = $workArea
    }
}

function Assert-PointInWindowAndWorkArea([int]$X, [int]$Y, [IntPtr]$Handle, [string]$Label = '') {
    $vis = Get-PointVisibility $X $Y $Handle
    if ($vis.Valid) { return $vis }
    $target = if ($Label) { "Pointer target '$Label'" } else { 'Pointer target' }
    if (-not $vis.InWindow -and -not $vis.InWorkArea) {
        throw "$target at ($X, $Y) is outside YARD and outside screen work area (under the taskbar)"
    }
    if (-not $vis.InWorkArea) {
        throw "$target at ($X, $Y) is outside screen work area (under the taskbar)"
    }
    throw "$target at ($X, $Y) is outside YARD"
}

function Get-PointerTargetVisibility($Element, [IntPtr]$Handle) {
    $bounds = $Element.Current.BoundingRectangle
    if ($bounds.IsEmpty -or $bounds.Width -le 0 -or $bounds.Height -le 0 -or
        [double]::IsNaN($bounds.Left) -or [double]::IsNaN($bounds.Top) -or
        [double]::IsInfinity($bounds.Width) -or [double]::IsInfinity($bounds.Height)) {
        return [pscustomobject]@{
            Valid = $false; HasBounds = $false; InWindow = $false; InWorkArea = $false
            X = 0; Y = 0; WorkArea = (Get-WorkArea $Handle)
        }
    }
    $cx = [int]($bounds.Left + $bounds.Width / 2)
    $cy = [int]($bounds.Top + $bounds.Height / 2)
    $vis = Get-PointVisibility $cx $cy $Handle
    [pscustomobject]@{
        Valid = $vis.Valid
        HasBounds = $true
        InWindow = $vis.InWindow
        InWorkArea = $vis.InWorkArea
        X = $cx
        Y = $cy
        WorkArea = $vis.WorkArea
    }
}

function Assert-PointerTargetVisible($Element, [IntPtr]$Handle, [string]$Label = '') {
    $name = if ($Label) { $Label } else { $Element.Current.Name }
    $vis = Get-PointerTargetVisibility $Element $Handle
    if (-not $vis.HasBounds) {
        throw "Pointer target '$name' has no visible bounds"
    }
    if ($vis.Valid) { return $vis }
    Assert-PointInWindowAndWorkArea $vis.X $vis.Y $Handle $name
}

function Click-Element($Element) {
    $bounds = $Element.Current.BoundingRectangle
    if ($bounds.IsEmpty -or $bounds.Width -le 0 -or $bounds.Height -le 0) {
        throw "No visible bounds for '$($Element.Current.Name)'"
    }
    $target = if ($script:yardHandle) { $script:yardHandle } else { [IntPtr]::Zero }
    if ($script:yardHandle -and $script:yardHandle -ne [IntPtr]::Zero -and (Test-ElementInWindow $Element $script:yardHandle)) {
        $vis = Assert-PointerTargetVisible $Element $script:yardHandle
        if ($Element.Current.IsOffscreen) {
            throw "No visible bounds for '$($Element.Current.Name)'"
        }
        Minimize-HarnessConsole $target
        [DesktopInput]::Click($vis.X, $vis.Y)
        return
    }
    if ($Element.Current.IsOffscreen) {
        throw "No visible bounds for '$($Element.Current.Name)'"
    }
    Minimize-HarnessConsole $target
    [DesktopInput]::Click([int]($bounds.X + $bounds.Width / 2), [int]($bounds.Y + $bounds.Height / 2))
}

function Invoke-Element($Element) {
    $invoke = Get-Pattern $Element ([System.Windows.Automation.InvokePattern]::Pattern)
    if ($invoke) { $invoke.Invoke() } else { Click-Element $Element }
}

function Minimize-HarnessConsole([IntPtr]$Target = [IntPtr]::Zero) {
    $count = [DesktopInput]::MinimizeHarnessConsoles($Target)
    $script:lastMinimizedConsoleCount = $count
    if ($count -gt 0) {
        $details = [DesktopInput]::TakeMinimizedConsoleDetails() -join '; '
        $suffix = if ($details) { " ($details)" } else { '' }
        Driver-Log "Minimized $count runner console window(s).$suffix"
    }
}

function Focus-Window([IntPtr]$Handle) {
    Minimize-HarnessConsole $Handle
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $focusState = @{ AltReleased = $false }
    # ShowWindowAsync returns before the console host is iconic, and the runner
    # terminal can briefly reappear after focus; settle only on a fresh handle
    # or after a console was minimized so steady calls add no delay.
    $settle = @{
        Required = ($script:settledForegroundHandle -ne $Handle) -or ($script:lastMinimizedConsoleCount -gt 0)
        Timer = [Diagnostics.Stopwatch]::new()
    }
    for ($attempt = 0; $attempt -lt 3 -and $clock.Elapsed.TotalSeconds -lt 10; $attempt++) {
        $budget = [int][Math]::Min(4, [Math]::Ceiling(10 - $clock.Elapsed.TotalSeconds))
        $state = @{ FallbackTried = $false }
        try {
            [void](Wait-Observation "foreground window $Handle" {
                Minimize-HarnessConsole $Handle
                if ($script:lastMinimizedConsoleCount -gt 0) {
                    $settle.Required = $true
                    $settle.Timer.Reset()
                }
                [DesktopInput]::TryForeground($Handle)
                if ([DesktopInput]::GetForegroundWindow() -ne $Handle) {
                    $settle.Timer.Reset()
                    if (-not $state.FallbackTried) {
                        $state.FallbackTried = $true
                        [DesktopInput]::RaiseForFocus($Handle)
                        if (-not $focusState.AltReleased) {
                            $focusState.AltReleased = $true
                            [DesktopInput]::TryForegroundWithAlt($Handle)
                        } else {
                            [DesktopInput]::TryForeground($Handle)
                        }
                        if ([DesktopInput]::GetForegroundWindow() -ne $Handle) {
                            [void][DesktopInput]::TryClickFocusTitle($Handle)
                        }
                    }
                    if ([DesktopInput]::GetForegroundWindow() -ne $Handle) {
                        return [DesktopInput]::GetForegroundWindow() -eq $Handle
                    }
                }
                if ($script:lastMinimizedConsoleCount -gt 0) { return $false }
                if (-not $settle.Required) { return $true }
                if (-not $settle.Timer.IsRunning) { $settle.Timer.Restart() }
                return ($settle.Timer.ElapsedMilliseconds -ge 500)
            } $budget)
            $script:settledForegroundHandle = $Handle
            return
        } catch {
            if ($_.Exception.Message -notlike 'Timed out observing foreground window *') { throw }
            if ($clock.Elapsed.TotalSeconds -ge 10 -or $attempt -eq 2) { throw }
        }
    }
    throw "Timed out observing foreground window $Handle"
}

function Driver-Log([string]$Message) {
    Add-Content -LiteralPath (Join-Path $caseDir checks.txt) -Encoding UTF8 -Value $Message
}

function Trace([string]$Group) {
    $ErrorActionPreference = 'Continue'
    $traceOptions = @()
    if ($caseHome) { $traceOptions = @("--home", $caseHome) }
    $output = & python $report trace $caseDir $Group @traceOptions @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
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
            [void](Assert-PointerTargetVisible $button $handle $Label)
            $bounds = $button.Current.BoundingRectangle
            $scale = [DesktopInput]::GetDpiForWindow($handle) / 96.0
            $x = [int]($bounds.Left + [Math]::Min(16 * $scale, $bounds.Width / 2))
            $y = [int]($bounds.Y + $bounds.Height / 2)
            [void](Assert-PointInWindowAndWorkArea $x $y $handle $Label)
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
    # the only second button. Offsets are measured from the runner screenshots;
    # S47 shifts page-tour bodies right by 48px when the Activity Bar is present.
    $scale = [DesktopInput]::GetDpiForWindow($handle) / 96.0
    if ($scale -le 0) { throw "Could not read DPI for YARD HWND $handle" }
    $hasActivityBar = $false
    try {
        $hasActivityBar = $null -ne (Find-Element $script:yardWindow @{ Name = 'Activity Bar'; ControlType = [System.Windows.Automation.ControlType]::ToolBar })
    } catch {}
    $xOffset = if ($hasActivityBar) { 72 } else { 24 }
    $row = if ($Label -eq 'Dismiss') { 74 } else { 48 }
    $x = [int]($bounds.Left + $xOffset * $scale)
    $y = [int]($bounds.Top + $row * $scale)
    [void](Assert-PointInWindowAndWorkArea $x $y $handle $Label)
    Driver-Log "Coordinate fallback: no usable UIA bounds for '$Label'; click its card row at ($x, $y)."
    [DesktopInput]::ClickWithSendInput($x, $y)
}

function Capture([string]$Name, $Window, [Drawing.Rectangle]$Region = [Drawing.Rectangle]::Empty) {
    # Leave failure screenshots untouched so unexpected overlays remain visible.
    if ($Name -ne 'failure') {
        $target = if ($script:yardHandle) { $script:yardHandle } else { [IntPtr]::Zero }
        if ($Window) {
            try {
                $winHandle = $Window.Current.NativeWindowHandle
                if ($winHandle) { $target = [IntPtr]$winHandle }
            } catch [System.Windows.Automation.ElementNotAvailableException] {}
        }
        Minimize-HarnessConsole $target
    }
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $bounds = $screen
    if ($Window) {
        $area = $Window.Current.BoundingRectangle
        $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
        $bounds = [Drawing.Rectangle]::Intersect($screen, $pixels)
    }
    if (-not $Region.IsEmpty) {
        $Region.Offset($bounds.Location)
        $bounds = [Drawing.Rectangle]::Intersect($bounds, $Region)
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

function Click-YardVisibleLabel([string]$Label, [string]$Image) {
    Focus-Window $script:yardHandle
    $point = Wait-Observation "one visible OCR match for '$Label'" {
        Capture $Image $script:yardWindow
        $ErrorActionPreference = 'Continue'
        $output = & python $report ocr-point $tesseract (Join-Path $caseDir "$Image.png") $Label 2>&1
        if ($LASTEXITCODE -eq 75) { throw [OcrTimedOutException]::new(($output -join ' ')) }
        if ($LASTEXITCODE -eq 0) { $output | ConvertFrom-Json }
    } 6
    $area = $script:yardWindow.Current.BoundingRectangle
    $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
    $origin = ([Drawing.Rectangle]::Intersect([System.Windows.Forms.SystemInformation]::VirtualScreen, $pixels)).Location
    $clickX = [int]($origin.X + $point.x)
    $clickY = [int]($origin.Y + $point.y)
    [void](Assert-PointInWindowAndWorkArea $clickX $clickY $script:yardHandle $Label)
    Minimize-HarnessConsole $script:yardHandle
    [DesktopInput]::ClickWithSendInput($clickX, $clickY)
    Driver-Log "Clicked uniquely visible '$Label' using $Image.png and its OCR coordinates."
}

function Get-VisibleClientRect([IntPtr]$Handle) {
    $wa = Get-WorkArea $Handle
    $client = [DesktopInput]::GetClientBounds($Handle)
    if ($client) {
        $rect = [Drawing.Rectangle]::FromLTRB($client[0], $client[1], $client[2], $client[3])
    } else {
        $area = [System.Windows.Automation.AutomationElement]::FromHandle($Handle).Current.BoundingRectangle
        if ($area.IsEmpty) { return [Drawing.Rectangle]::Empty }
        $rect = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
    }
    if ($wa.Width -gt 0 -and $wa.Height -gt 0) {
        $rect = [Drawing.Rectangle]::Intersect($rect, $wa)
    }
    return $rect
}

function Get-WindowRelativeRegion($Element, [int]$Padding = 0, [int]$ExtraBottom = 0) {
    if (-not $Element -or -not $script:yardHandle -or $script:yardHandle -eq [IntPtr]::Zero) {
        return [Drawing.Rectangle]::Empty
    }
    try { $b = $Element.Current.BoundingRectangle }
    catch [System.Windows.Automation.ElementNotAvailableException] { return [Drawing.Rectangle]::Empty }
    if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0 -or
        [double]::IsNaN($b.Left) -or [double]::IsNaN($b.Top) -or
        [double]::IsInfinity($b.Width) -or [double]::IsInfinity($b.Height)) {
        return [Drawing.Rectangle]::Empty
    }
    $winBounds = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle).Current.BoundingRectangle
    if ($winBounds.IsEmpty) { return [Drawing.Rectangle]::Empty }
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $winRect = [Drawing.Rectangle]::Intersect($screen, [Drawing.Rectangle]::FromLTRB(
        [int]$winBounds.Left, [int]$winBounds.Top, [int]$winBounds.Right, [int]$winBounds.Bottom))
    if ($winRect.Width -le 0 -or $winRect.Height -le 0) { return [Drawing.Rectangle]::Empty }
    $target = [Drawing.Rectangle]::FromLTRB(
        ([int][Math]::Floor($b.Left) - $Padding),
        ([int][Math]::Floor($b.Top) - $Padding),
        ([int][Math]::Ceiling($b.Right) + $Padding),
        ([int][Math]::Ceiling($b.Bottom) + $Padding + $ExtraBottom))
    $clipped = [Drawing.Rectangle]::Intersect($winRect, $target)
    if ($clipped.Width -le 0 -or $clipped.Height -le 0) { return [Drawing.Rectangle]::Empty }
    [Drawing.Rectangle]::new(($clipped.X - $winRect.X), ($clipped.Y - $winRect.Y), $clipped.Width, $clipped.Height)
}

function Save-CaptionPixels([string]$ImagePath) {
    # Re-read the same captured pixels at a larger scale when sparse OCR merges
    # adjacent words. Do not alter characters, expected captions, or evidence.
    $original = [Drawing.Bitmap]::new($ImagePath)
    try {
        $area = [Drawing.Rectangle]::new(0, 0, $original.Width, $original.Height)
        $card = $original.Clone($area, [Drawing.Imaging.PixelFormat]::Format24bppRgb)
        try {
            $scaled = [Drawing.Bitmap]::new(($card.Width * 2), ($card.Height * 2))
            $graphics = [Drawing.Graphics]::FromImage($scaled)
            try {
                $graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
                $graphics.DrawImage($card, 0, 0, $scaled.Width, $scaled.Height)
                $path = [IO.Path]::Combine([IO.Path]::GetDirectoryName($ImagePath), ([IO.Path]::GetFileNameWithoutExtension($ImagePath) + '-caption.png'))
                $scaled.Save($path, [Drawing.Imaging.ImageFormat]::Png)
                return $path
            } finally { $graphics.Dispose(); $scaled.Dispose() }
        } finally { $card.Dispose() }
    } finally { $original.Dispose() }
}

function Read-Card([string]$Image, [string[]]$Expected, [switch]$Phrase,
    [Drawing.Rectangle]$Region = [Drawing.Rectangle]::Empty, [switch]$FocusedPlaceholder) {
    $imagePath = Join-Path $caseDir "$Image.png"
    $ocrArguments = @($report, 'ocr', $tesseract, $imagePath) + $Expected
    if ($Phrase) { $ocrArguments += '--phrase' }
    if ($FocusedPlaceholder) {
        if ($Region.IsEmpty) { throw 'Focused-placeholder OCR requires a native field crop.' }
        $ocrArguments += '--focused-placeholder'
    }
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Capture $Image $script:yardWindow $Region
        $ErrorActionPreference = 'Continue'
        $output = & python @ocrArguments 2>&1
        $ErrorActionPreference = 'Stop'
        if ($LASTEXITCODE -eq 75) { throw [OcrTimedOutException]::new(($output -join ' ')) }
        if ($LASTEXITCODE -eq 0) {
            Driver-Log ($output -join ' ')
            return
        }
        if ($Phrase -and -not $FocusedPlaceholder) {
            $captionPath = Save-CaptionPixels $imagePath
            $ErrorActionPreference = 'Continue'
            $output = & python $report ocr $tesseract $captionPath @Expected --phrase 2>&1
            $captionExit = $LASTEXITCODE
            $ErrorActionPreference = 'Stop'
            if ($captionExit -eq 75) { throw [OcrTimedOutException]::new(($output -join ' ')) }
            if ($captionExit -eq 0) {
                Driver-Log ($output -join ' ')
                return
            }
        }
        Start-Sleep -Milliseconds 200
    } while ($timer.Elapsed.TotalSeconds -lt 6)
    throw ($output -join ' ')
}

function Wait-ForwardedYardExit($Process) {
    # The caller acquires Handle immediately after Start-Process, before a
    # forwarded launch can disappear from PowerShell's process projection.
    if (-not $Process.WaitForExit(15000)) { throw "Forwarding process PID $($Process.Id) did not exit." }
    $Process.WaitForExit()
    $exitCode = $Process.ExitCode
    Driver-Log "Forwarding process PID $($Process.Id) exit code: $exitCode"
    if ($null -eq $exitCode -or $exitCode -ne 0) { throw "Unexpected forwarding process exit code: '$exitCode'." }
}

function Wait-YardToast([string]$Label, [string]$Image, [string]$Action = '') {
    $statusType = [System.Windows.Automation.ControlType]::StatusBar
    $null = Wait-Observation "visible toast '$Label'" {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        if ($Action -and -not (Find-YardButton $script:yardWindow $Action -AnyControlType)) { return }
        $dpi = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
        if ($dpi -le 0) { $dpi = 1.0 }
        $toast = Find-Element $script:yardWindow @{ Name = $Label; ControlType = $statusType; IsOffscreen = $false }
        if (-not $toast) { $toast = Find-YardButton $script:yardWindow $Label -AnyControlType }
        $region = [Drawing.Rectangle]::Empty
        if ($toast) {
            $region = Get-WindowRelativeRegion $toast ([int][Math]::Ceiling(12 * $dpi))
        }
        if ($region.IsEmpty) {
            $area = $script:yardWindow.Current.BoundingRectangle
            $windowBounds = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
            $visible = [Drawing.Rectangle]::Intersect([System.Windows.Forms.SystemInformation]::VirtualScreen, $windowBounds)
            $height = [Math]::Max(1, [int](190 * $dpi))
            $region = [Drawing.Rectangle]::new(0, [Math]::Max(0, $visible.Height - $height), $visible.Width, $height)
        }
        Capture $Image $script:yardWindow $region
        if ($toast) {
            Driver-Log "UI Automation exposed '$Label'."
            return $true
        }
        $ErrorActionPreference = 'Continue'
        $ocrArgs = @($report, 'ocr', $tesseract, (Join-Path $caseDir "$Image.png"), $Label, '--wrapped-phrase')
        $output = & python @ocrArgs 2>&1
        if ($LASTEXITCODE -eq 75) { throw [OcrTimedOutException]::new(($output -join ' ')) }
        if ($LASTEXITCODE -eq 0) {
            Driver-Log ($output -join ' ')
            return $true
        }
    } 8
}

function Wait-ExplorerSelection([string]$Path) {
    try { $shell = New-Object -ComObject Shell.Application }
    catch { throw [DesktopInputUnavailableException]::new('Explorer automation is unavailable in this desktop session.') }
    $parent = Split-Path -Parent $Path
    $seen = [System.Collections.Generic.HashSet[string]]::new()
    try {
        $null = Wait-Observation "Explorer selection of the requested folder (known: YARD#26)" {
            foreach ($window in $shell.Windows()) {
                if (-not $window.LocationURL -or -not $window.LocationURL.StartsWith('file:', [StringComparison]::OrdinalIgnoreCase)) { continue }
                $folder = ([uri]$window.LocationURL).LocalPath.TrimEnd('\')
                if ($folder -ne $parent.TrimEnd('\')) { continue }
                $selected = @($window.Document.SelectedItems() | ForEach-Object { $_.Path })
                [void]$seen.Add("Expected parent opened. Selected item names: $($selected | ForEach-Object { Split-Path -Leaf $_ })")
                if ($selected -contains $Path) { return $true }

                # Explorer's modern file list can expose selection through UIA
                # even when its legacy automation document returns no items.
                $element = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$window.HWND)
                $leaf = Split-Path -Leaf $Path
                foreach ($item in Find-Elements $element $descendants @{ Name = $leaf; IsOffscreen = $false }) {
                    if ($item.Current.ControlType -notin [System.Windows.Automation.ControlType]::ListItem,
                        [System.Windows.Automation.ControlType]::DataItem) { continue }
                    $selection = Get-Pattern $item ([System.Windows.Automation.SelectionItemPattern]::Pattern)
                    if ($selection) {
                        [void]$seen.Add("UIA row '$leaf' IsSelected=$($selection.Current.IsSelected)")
                        if ($selection.Current.IsSelected) { return $true }
                    }
                }
            }
        }
    } catch {
        foreach ($observation in $seen) { Driver-Log $observation }
        if (-not $seen.Count) { Driver-Log 'Explorer automation did not expose the expected parent.' }
        throw
    }
    Driver-Log 'Explorer opened the parent and selected the expected folder.'
    Capture explorer
}

function Start-Yard([string]$TourVariable, [string]$Tour, [string[]]$LaunchArguments = @(), [switch]$PlatformHome, [switch]$PreserveBounds) {
    if ($PlatformHome) { Remove-Item Env:YARD_HOME -ErrorAction SilentlyContinue }
    else {
        $env:YARD_HOME = if ($caseHome) { $caseHome } else { Join-Path $caseDir home }
        New-Item -Path $env:YARD_HOME -ItemType Directory -Force | Out-Null
    }
    if ($Tour) { Set-Item -LiteralPath "Env:$TourVariable" -Value $Tour }
    else { Remove-Item -LiteralPath "Env:$TourVariable" -ErrorAction SilentlyContinue }
    $arguments = @('dev')
    $binary = $exe
    if ($feature.executable) {
        $binary = Join-Path $env:CARGO_TARGET_DIR "debug/$($feature.executable).exe"
        $arguments = @()
        if ($feature.executable -eq 'pocket_tasks') {
            $env:POCKET_TASKS_HOME = $env:YARD_HOME
            $env:POCKET_TASKS_LIFECYCLE = 'info,yard_shell=debug,yard_ui=debug,pocket_tasks_extension=debug'
        }
    }
    $options = @{
        WorkingDirectory = $source; PassThru = $true
        RedirectStandardOutput = (Join-Path $caseDir stdout.log)
        RedirectStandardError = (Join-Path $caseDir stderr.log)
    }
    $arguments += @($LaunchArguments | ForEach-Object { '"' + $_ + '"' })
    if ($arguments.Count) { $options.ArgumentList = $arguments }
    Minimize-HarnessConsole
    $script:app = Start-Process $binary @options
    # Keep the native process handle before PowerShell projects process properties.
    $null = $script:app.Handle
    Trace window-open --timeout 45
    $processId = $script:app.Id
    Driver-Log "YARD PID $processId in session $($script:app.SessionId), harness session $((Get-Process -Id $PID).SessionId)"
    $handle = Wait-Observation "visible Zed::Window for YARD PID $processId" {
        $script:app.Refresh()
        if ($script:app.HasExited) { throw "YARD exited with $($script:app.ExitCode)" }
        $window = [DesktopInput]::FindWindow($processId, 'Zed::Window', '')
        if ($window -ne [IntPtr]::Zero -and [DesktopInput]::GetWindowClassName($window) -ceq 'Zed::Window') { $window }
    } 20
    if ([DesktopInput]::GetWindowClassName($handle) -cne 'Zed::Window') {
        throw "Refusing non-GPUI startup window: class=$([DesktopInput]::GetWindowClassName($handle))"
    }
    Driver-Log "Found YARD HWND $handle"
    if (-not $PreserveBounds) { Fit-YardWindowToWorkArea $handle }
    $script:settledForegroundHandle = [IntPtr]::Zero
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

function Find-TourPrintDialog {
    # PrintDlgEx may use an intermediate or hidden owner on its print thread.
    # Native-Dialog already limits the visible #32770 window to the YARD PID.
    $dialog = Native-Dialog 'Print'
    if ($dialog) { return $dialog }
    # Some providers expose the dialog as a UIA Window rather than #32770.
    Find-Element ([System.Windows.Automation.AutomationElement]::RootElement) @{
        ProcessId = $script:app.Id
        Name = 'Print'
        ControlType = [System.Windows.Automation.ControlType]::Window
        IsOffscreen = $false
    }
}

function Cancel-TourPrintDialog([string]$Title) {
    if ($Title -cne 'Print') { throw 'Only the system Print dialog may be cancelled here' }
    $dialog = Wait-Observation 'system Print dialog in the YARD process' {
        Find-TourPrintDialog
    } 20
    Write-UiaTree $dialog print-dialog-uia.csv
    # IDCANCEL is 2. Never invoke a default action or any printer control.
    $cancel = Wait-Observation 'Print dialog Cancel button (IDCANCEL)' {
        Find-Element $dialog @{ AutomationId = '2'; Name = 'Cancel'; ClassName = 'Button'; IsEnabled = $true; IsOffscreen = $false }
    }
    $invoke = Get-Pattern $cancel ([System.Windows.Automation.InvokePattern]::Pattern)
    if ($cancel.Current.NativeWindowHandle) {
        [DesktopInput]::ClickNativeButton([IntPtr]$cancel.Current.NativeWindowHandle)
    } elseif ($invoke) {
        $invoke.Invoke()
    } elseif ($dialog.Current.NativeWindowHandle) {
        [DesktopInput]::CancelNativeDialog([IntPtr]$dialog.Current.NativeWindowHandle)
    } else {
        throw 'Print dialog Cancel exposes neither a native HWND nor InvokePattern'
    }
    [void](Wait-Observation 'Print dialog closed after Cancel' { -not (Find-TourPrintDialog) })
    Focus-Window $script:yardHandle
}

function Wait-TourElement([string]$Description, [hashtable]$Properties) {
    try {
        $element = Wait-Observation $Description {
            [LegacyUia]::ProbeWindow($script:yardHandle)
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            $found = Find-Element $script:yardWindow $Properties
            if ($found) { return $found }
            # RawView can reach a provider omitted by the managed FindAll view;
            # apply every original property, including name, role and focusability.
            Get-RawUiaDescendants $script:yardWindow | Where-Object {
                $current = $_.Current
                $matches = $true
                foreach ($key in $Properties.Keys) {
                    if ($current.$key -cne $Properties[$key]) { $matches = $false; break }
                }
                $matches
            } | Select-Object -First 1
        } 20
        Write-UiaTree $script:yardWindow tour-control-uia.csv -Raw
        return $element
    } catch {
        $failure = $_
        try { Write-UiaTree $script:yardWindow tour-control-failure-uia.csv -Raw }
        catch { Driver-Log "Could not capture tour control UIA tree: $_" }
        throw $failure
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
                IsKeyboardFocusable = $current.IsKeyboardFocusable
                IsEnabled = $current.IsEnabled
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


function Enter-SaveName($Dialog, [string]$FixtureName) {
    $edit = Wait-Observation 'native Save As filename Edit (ID 1001)' {
        Find-Element $dialog @{ AutomationId = '1001'; ClassName = 'Edit'; IsOffscreen = $false }
    }
    $editHandle = [IntPtr]$edit.Current.NativeWindowHandle
    if ($editHandle -eq [IntPtr]::Zero) { throw 'Save As filename Edit has no native HWND' }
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
}

function Confirm-SaveOverwrite($Dialog, $Ok, [string]$FixtureName) {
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

function Disable-DoNotDisturb([string]$Image) {
    $panelMarker = 'do\s*not\s*disturb|notification\s*settings|clear\s*all|no\s*new\s*notifications'
    $toggled = $false
    try {
        [DesktopInput]::OpenNotificationCenter()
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
            $toggled = $true
            Driver-Log 'Do not disturb toggle applied in preflight.'
        }
        $after = Wait-Observation 'Notification Center open with Do not disturb off' {
            $observed = Read-CenterScreen "$Image-off"
            if ($observed -match '\bNotifications\b' -and $observed -match $panelMarker -and $observed -notmatch $dndEnabled) { $observed }
        } 4
        Driver-Log "Do not disturb verified off by Notification Center OCR ($Image-off.png): $after"
        $outcome = if ($toggled) { 'toggled and verified' } else { 'already off and verified' }
        Driver-Log "Do not disturb preflight: $outcome."
    } catch {
        $reason = $_.Exception.Message
        $outcome = if ($toggled) { 'toggled but unverified' } else { 'toggle not found or applied' }
        Driver-Log "Do not disturb preflight: ${outcome} ($Image): $reason"
        try { Write-ShellTrees "$Image-diagnostic" } catch { Driver-Log "Shell UIA discovery failed: $_" }
        throw "Do not disturb ${outcome}: $reason"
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
        do {
            $reading = Read-CenterPoint "$Image-center" $Title $Body 'body'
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
    $dndIssue = $null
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
        try { Disable-DoNotDisturb 'probe-dnd' }
        catch { $dndIssue = $_.Exception.Message }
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
        $stage = 'confirm notification platform with probe toast history'
        Driver-Log "Toast probe: $stage"
        Show-ProbeToast $notifier $toast probe-history
        $stage = 'find and activate the probe toast'
        Driver-Log "Toast probe: $stage"
        Activate-Toast 'YARD runner probe' 'Activation test' 'YARD probe' '' probe-banner
        $stage = 'wait for the WinRT Activated callback'
        Driver-Log "Toast probe: $stage"
        [void](Wait-Observation 'WinRT ToastNotification.Activated callback' { $activation.Fired } 5)
        Driver-Log 'WinRT Activated callback received'
    } catch {
        $detail = "Toast probe failed at ${stage}: $($_.Exception.Message)"
        if ($dndIssue) { $detail = "$dndIssue. $detail" }
        throw $detail
    } finally {
        try { if ($activation) { $activation.Dispose() } } catch { Driver-Log "Probe handler cleanup: $_" }
        try { [Windows.UI.Notifications.ToastNotificationManager]::History.Clear($probeId) }
        catch { Driver-Log "Probe history cleanup: $_" }
        Remove-Item $key -Force -ErrorAction SilentlyContinue
    }
    if ($dndIssue) { throw "$dndIssue. Probe delivery and activation passed." }
}

function Clear-ToastHistory {
    [Windows.UI.Notifications.ToastNotificationManager]::History.Clear($yardId)
}

function Write-Result([string]$Directory, [string]$Status, [string]$Detail) {
    New-Item -ItemType Directory -Path $Directory -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $Directory result.txt) -Encoding UTF8 -Value @($Status, $Detail)
}

function Run-Case([string]$Name, [scriptblock]$Test, [string]$FailureStatus = 'FAIL', [string]$PassNote = '') {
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
    } catch [ToastSurfaceUnavailableException], [DesktopInputUnavailableException], [OcrTimedOutException] {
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
        $script:settledForegroundHandle = [IntPtr]::Zero
        $script:lastMinimizedConsoleCount = 0
        [DesktopInput]::ResetConsoleMinimizeCounts()
        $env:YARD_HOME = $null
        Remove-Item -LiteralPath "Env:$($feature.tour)" -ErrorAction SilentlyContinue
        $env:YARD_LOG = $null
        $env:ZED_LOG = $null
    }
    if ($status -eq 'PASS') {
        $detail += $PassNote
    }
    if ($status -eq 'PASS' -and $uiaFallbacks.Count) {
        $detail += " UIA did not expose the button: $($uiaFallbacks -join ', '). Coordinate fallback used."
    }
    Write-Result $caseDir $status $detail
    if ($status -ne 'PASS') { return $detail }
}

function Build-Feature([string]$Feature, [string]$Commit, [string[]]$Names, [bool]$BuildApp, [string]$BuildScript) {
    $log = Join-Path $results "build-$Feature.log"
    Push-Location $source
    try {
        # PowerShell 5.1 wraps native stderr as errors when redirected.
        $ErrorActionPreference = 'Continue'
        & git checkout --detach $Commit *> $log
        if (($LASTEXITCODE -eq 0) -and $BuildApp) {
            if ($BuildScript) { & python $BuildScript *>> $log }
            else { & cargo build --locked --package yard --features dev *>> $log }
        }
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

$plan = & python (Join-Path $PSScriptRoot features.py) windows
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$plan = $plan | ConvertFrom-Json
$lifecycle = & python (Join-Path $PSScriptRoot features.py) lifecycle
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$env:YARD_LIFECYCLE = "info,yard_shell=debug,yard_ui=debug$lifecycle"
$script:leftoverProcesses = [System.Collections.Generic.List[System.Diagnostics.Process]]::new()

function Invoke-Feature($Feature) {
    $lifecycle = & python (Join-Path $PSScriptRoot features.py) lifecycle --feature $feature.slug
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $env:YARD_LIFECYCLE = "info,yard_shell=debug,yard_ui=debug$lifecycle"
    $names = $feature.cases.windows
    $buildApp = [bool]$feature.tour
    $buildScript = Join-Path $PSScriptRoot "../features/$($feature.slug)/build.py"
    if (-not $buildApp -or -not (Test-Path -LiteralPath $buildScript -PathType Leaf)) { $buildScript = '' }
    if ($script:builtCommit -ne $feature.commit -or $buildScript) {
        $script:builtCommit = ''
        if (-not (Build-Feature $feature.build_log $feature.commit $names $buildApp $buildScript)) { return }
        if ($buildApp -and -not $buildScript) { $script:builtCommit = $feature.commit }
    }
    if (-not $buildApp) {
        & python (Join-Path $PSScriptRoot "../features/$($feature.slug)/checks.py") $source $results
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        return
    }
    function Complete-Feature {}
    . (Join-Path $PSScriptRoot "../features/$($feature.slug)/windows.ps1")
    if ($feature.preflight.windows) {
        [void](Run-Case $feature.preflight.windows { Toast-Probe } BLOCKED)
    }
    foreach ($name in $names) { Run-FeatureCase $name }
    Complete-Feature
}

Push-Location $source
try {
    & python (Join-Path $PSScriptRoot startup-tests.py) desktop
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally { Pop-Location }

$script:builtCommit = ''
foreach ($feature in $plan) { Invoke-Feature $feature }
exit 0
