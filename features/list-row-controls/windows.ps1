$rowCtlRoot = $PSScriptRoot
$rowCtlChecks = Join-Path $rowCtlRoot checks.py

if (-not ('RowCtlInput' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;

public static class RowCtlInput {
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

if (-not ('RowCtlNativeUia' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

// Windows PowerShell 5.1 managed UIA predates AriaRole, PositionInSet, SizeOfSet,
// and FullDescription. Read them from the same HWND through native COM UIA.
public sealed class RowCtlNativeUia {
    const int RuntimeIdProp = 30000;
    const int ControlTypeProp = 30003;
    const int NameProp = 30005;
    const int Descendants = 4;
    public const int AriaRole = 30101;
    public const int PositionInSet = 30152;
    public const int SizeOfSet = 30153;
    public const int FullDescription = 30159;

    readonly IAutomation client;
    readonly IElement window;
    readonly Dictionary<string, List<IElement>> byName = new Dictionary<string, List<IElement>>(StringComparer.Ordinal);

    public RowCtlNativeUia(IntPtr hwnd) {
        var clsid = new Guid("ff48dba4-60ef-4201-aa87-54103eef594e");
        client = (IAutomation)Activator.CreateInstance(Type.GetTypeFromCLSID(clsid));
        window = client.ElementFromHandle(hwnd);
    }

    static bool RuntimeIdMatches(object value, int[] expected) {
        if (expected == null || expected.Length == 0) return false;
        var array = value as Array;
        if (array == null || array.Length != expected.Length) return false;
        for (int i = 0; i < expected.Length; i++) {
            if (Convert.ToInt32(array.GetValue(i)) != expected[i]) return false;
        }
        return true;
    }

    List<IElement> FindByName(string name) {
        List<IElement> cached;
        if (byName.TryGetValue(name, out cached)) return cached;
        var list = new List<IElement>();
        if (window != null) {
            var arr = window.FindAll(Descendants, client.CreatePropertyCondition(NameProp, name));
            if (arr != null) {
                for (int i = 0; i < arr.Length; i++) list.Add(arr.GetElement(i));
            }
        }
        byName[name] = list;
        return list;
    }

    public object[] ReadForElement(string name, int[] runtimeId, int controlTypeId, params int[] properties) {
        var values = new object[properties.Length];
        if (string.IsNullOrEmpty(name)) return values;
        var candidates = FindByName(name);
        IElement matched = null;
        IElement fallback = null;
        foreach (var candidate in candidates) {
            if (runtimeId != null && runtimeId.Length > 0 &&
                RuntimeIdMatches(candidate.GetCurrentPropertyValue(RuntimeIdProp), runtimeId)) {
                matched = candidate;
                break;
            }
            if (fallback == null) {
                if (controlTypeId == 0) {
                    fallback = candidate;
                } else {
                    var ct = candidate.GetCurrentPropertyValue(ControlTypeProp);
                    if (ct is int && (int)ct == controlTypeId) fallback = candidate;
                }
            }
        }
        var element = matched ?? fallback;
        if (element != null) {
            for (int index = 0; index < properties.Length; index++) {
                var value = element.GetCurrentPropertyValue(properties[index]);
                if (value is int || value is string) values[index] = value;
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
        IElementArray FindAll(int scope, ICondition condition);
        void FindFirstBuildCache();
        void FindAllBuildCache();
        void BuildUpdatedCache();
        [return: MarshalAs(UnmanagedType.Struct)]
        object GetCurrentPropertyValue(int id);
    }

    [ComImport, Guid("352ffba8-0973-437c-a61f-f64cafd81df9"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ICondition {}

    [ComImport, Guid("14314595-b4bc-4055-95f2-58f2e42c9855"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IElementArray {
        int Length { get; }
        IElement GetElement(int index);
    }
}
'@
}

$rowCtlVk = @{
    Tab = 0x09; Return = 0x0D; Escape = 0x1B; Space = 0x20
    Up = 0x26; Down = 0x28
    W = 0x57; Shift = 0x10; Ctrl = 0x11
}

function Send-RowCtlKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$rowCtlVk[$_] })
    [RowCtlInput]::SendChord($mods, [UInt16]$rowCtlVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-RowCtlPython {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $rowCtlChecks @args 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    $text = (($output | ForEach-Object { "$_" }) -join "`n").Trim()
    if ($code -ne 0) { throw "list-row-controls check failed: $text" }
    return $text
}

function Read-RowCtlNode($Element, $Parent, $Rows, $NativeSession, [bool]$InList) {
    $id = $Rows.Count
    $c = $Element.Current
    $role = $c.ControlType.ProgrammaticName
    $name = $c.Name
    $nowInList = $InList -or ($role -ceq 'ControlType.List' -and $name -ceq 'Messages with controls')

    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $toggle = Get-Pattern $Element ([System.Windows.Automation.TogglePattern]::Pattern)
    $invoke = Get-Pattern $Element ([System.Windows.Automation.InvokePattern]::Pattern)
    $textPattern = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)

    $description = $c.HelpText
    $ariaRole = ''
    $pos = $null
    $size = $null

    if ($nowInList -and $role -cin @('ControlType.ListItem', 'ControlType.Group', 'ControlType.RadioButton', 'ControlType.Button')) {
        $runtimeId = [int[]]$Element.GetRuntimeId()
        $ctId = [int]$c.ControlType.Id
        $vals = $NativeSession.ReadForElement(
            $name,
            $runtimeId,
            $ctId,
            [RowCtlNativeUia]::AriaRole,
            [RowCtlNativeUia]::PositionInSet,
            [RowCtlNativeUia]::SizeOfSet,
            [RowCtlNativeUia]::FullDescription
        )
        if ($vals[0] -is [string]) { $ariaRole = $vals[0] }
        if ($vals[1] -is [int] -and $vals[1] -gt 0) { $pos = $vals[1] }
        if ($vals[2] -is [int] -and $vals[2] -gt 0) { $size = $vals[2] }
        if ($role -ceq 'ControlType.ListItem' -and $vals[3] -is [string] -and $vals[3].Length -gt 0) {
            $description = $vals[3]
        }
    }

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
        name = $name
        description = $(if ($null -eq $description) { '' } else { $description })
        role = $role
        aria_role = $ariaRole
        focused = [bool]$c.HasKeyboardFocus
        selected = $(if ($selected) { [bool]$selected.Current.IsSelected } else { $false })
        checked = $false
        pressed = $false
        toggle_state = $(if ($toggle) { $toggle.Current.ToggleState.ToString() } else { $null })
        enabled = [bool]$c.IsEnabled
        sensitive = [bool]$c.IsEnabled
        n_actions = $null
        invocable = [bool]($null -ne $invoke)
        position = $pos
        size = $size
        text = $(if ($textPattern) { $textPattern.DocumentRange.GetText(-1).Trim() } else { '' })
        bounds = $bounds
    })

    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $child = $walker.GetFirstChild($Element)
    while ($child) {
        Read-RowCtlNode $child $id $Rows $NativeSession $nowInList
        $child = $walker.GetNextSibling($child)
    }
}

function Write-RowCtlSnapshot([string]$Path) {
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $session = [RowCtlNativeUia]::new($script:yardHandle)
    $rows = [System.Collections.Generic.List[object]]::new()
    Read-RowCtlNode $window $null $rows $session $false
    $arr = @($rows.ToArray())
    ConvertTo-Json -InputObject $arr -Depth 8 | Set-Content -Encoding UTF8 $Path
    return ,$arr
}

function Capture-RowCtl1x([string]$Name) {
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

function Assert-RowCtl([string]$Phase, [string]$ShotName = '') {
    $stem = if ($ShotName) { $ShotName } else { $Phase }
    $path = Join-Path $caseDir "$stem-uia.json"
    $state = @{ error = ''; focused = '' }
    try {
        [void](Wait-Observation "list-row-controls $Phase" {
            try {
                $rows = Write-RowCtlSnapshot $path
            } catch [System.Windows.Automation.ElementNotAvailableException] {
                $state.error = $_.Exception.Message
                return $false
            } catch [System.Runtime.InteropServices.COMException] {
                $state.error = $_.Exception.Message
                return $false
            }
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $rowCtlChecks tree $path $Phase 2>&1
            $code = $LASTEXITCODE
            $ErrorActionPreference = 'Stop'
            if ($code -eq 0) {
                $f = @($rows | Where-Object { $_.focused } | ForEach-Object { "$($_.role) '$($_.name)'" })
                $state.focused = ($f -join ', ')
                return $true
            }
            $state.error = (($output | ForEach-Object { "$_" }) | Select-Object -Last 3) -join ' '
            $false
        })
    } catch {
        if ($state.error) { throw "$($_.Exception.Message): $($state.error)" }
        throw
    }
    $shot = Capture-RowCtl1x $(if ($ShotName) { $ShotName } else { $Phase })
    Driver-Log "UIA verified phase=$Phase focused=[$($state.focused)] ($($shot.w)x$($shot.h))."
    return @{ path = $path; shot = $shot }
}

function Get-RowCtlFocusSignature {
    try {
        $el = [System.Windows.Automation.AutomationElement]::FocusedElement
        if (-not $el) { return '' }
        $c = $el.Current
        $rid = ([int[]]$el.GetRuntimeId()) -join ','
        return "$($c.ControlType.ProgrammaticName)|$($c.Name)|$rid"
    } catch {
        return ''
    }
}

function Test-RowCtlRow0Focused {
    try {
        $el = [System.Windows.Automation.AutomationElement]::FocusedElement
        if (-not $el) { return $false }
        $c = $el.Current
        if ($c.ControlType.ProgrammaticName -cne 'ControlType.ListItem' -or $c.Name -cne 'Row 0') {
            return $false
        }
        $parent = [System.Windows.Automation.TreeWalker]::RawViewWalker.GetParent($el)
        return ($null -ne $parent -and
            $parent.Current.ControlType.ProgrammaticName -ceq 'ControlType.List' -and
            $parent.Current.Name -ceq 'Messages with controls')
    } catch {
        return $false
    }
}

function Focus-RowCtlListRow0 {
    Focus-Window $script:yardHandle
    if (Test-RowCtlRow0Focused) {
        Driver-Log 'List active row (Row 0) already focused.'
        return
    }
    for ($attempt = 0; $attempt -lt 24; $attempt++) {
        $before = Get-RowCtlFocusSignature
        Send-RowCtlKey Tab
        $clock = [Diagnostics.Stopwatch]::StartNew()
        while ($clock.ElapsedMilliseconds -lt 1500) {
            if (Test-RowCtlRow0Focused) {
                Driver-Log "Focused list on Row 0 via keyboard Tab ($($attempt + 1) presses)."
                return
            }
            $now = Get-RowCtlFocusSignature
            if ($now -cne $before) { break }
            Start-Sleep -Milliseconds 60
        }
        if (Test-RowCtlRow0Focused) {
            Driver-Log "Focused list on Row 0 via keyboard Tab ($($attempt + 1) presses)."
            return
        }
        $cur = Get-RowCtlFocusSignature
        if ($cur -like 'ControlType.RadioButton|Option 1|*') {
            throw 'Tab overshot VirtualList Row 0 into Option 1'
        }
    }
    throw "Could not reach VirtualList Row 0 via Tab; last focus='$(Get-RowCtlFocusSignature)'"
}

function Click-RowCtlOption2([string]$TreeJsonPath) {
    $plan = (Invoke-RowCtlPython option2-target $TreeJsonPath) | ConvertFrom-Json
    Driver-Log $plan.detail
    Focus-Window $script:yardHandle
    $x = [int]$plan.x
    $y = [int]$plan.y
    [void](Assert-PointInWindowAndWorkArea $x $y $script:yardHandle 'Row 0 Option 2')
    [DesktopInput]::ClickWithSendInput($x, $y)
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-RowCtlRemoveAndRefocus([string]$ApproveJsonPath) {
    $plan = (Invoke-RowCtlPython remove-plan $ApproveJsonPath) | ConvertFrom-Json
    Driver-Log $plan.detail
    $rx = [int]$plan.remove_x
    $ry = [int]$plan.remove_y
    $ax = [int]$plan.approve_x
    $ay = [int]$plan.approve_y
    [void](Assert-PointInWindowAndWorkArea $rx $ry $script:yardHandle 'Remove active row in 2 s')
    [void](Assert-PointInWindowAndWorkArea $ax $ay $script:yardHandle 'Row 0 Approve')
    Focus-Window $script:yardHandle
    [DesktopInput]::ClickWithSendInput($rx, $ry)
    Start-Sleep -Milliseconds 120
    [DesktopInput]::ClickWithSendInput($ax, $ay)
    [System.Windows.Forms.Application]::DoEvents()
}

function Set-RowCtlLocale([string]$Locale) {
    & python -X utf8 (Join-Path $rowCtlRoot '../i18n/checks.py') seed (Join-Path $caseDir home) $Locale
    if ($LASTEXITCODE -ne 0) { throw "Locale fixture failed for '$Locale'" }
}

function Close-RowCtlClean {
    if (-not $script:app) { return }
    Send-RowCtlKey W @('Ctrl', 'Shift')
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
        $slug = $Name.Substring('rowctl-'.Length)
        Set-RowCtlLocale en
        Start-Yard $feature.tour 'controls'
        switch ($Name) {
            rowctl-tree {
                [void](Assert-RowCtl tree)
            }
            rowctl-tab {
                [void](Assert-RowCtl tree before-tab)
                Focus-RowCtlListRow0
                [void](Assert-RowCtl list-row0)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-option-1)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-approve)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-hold)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-evidence)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-pin)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-left-list)
            }
            rowctl-back {
                [void](Assert-RowCtl tree before-back)
                Focus-RowCtlListRow0
                [void](Assert-RowCtl list-row0 back-list-start)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-option-1 back-option-1-a)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-approve back-approve-a)
                Send-RowCtlKey Escape
                [void](Assert-RowCtl list-row0 back-after-escape)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-option-1 back-option-1-b)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-approve back-approve-b)
                Send-RowCtlKey Down
                [void](Assert-RowCtl back-row1)
                Send-RowCtlKey Up
                [void](Assert-RowCtl list-row0 back-row0-return)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-option-1 back-first-control)
                Send-RowCtlKey Tab @('Shift')
                [void](Assert-RowCtl list-row0 back-after-shift-tab)
            }
            rowctl-act {
                $initial = Assert-RowCtl tree before-act
                Click-RowCtlOption2 $initial.path
                [void](Assert-RowCtl act-option-2)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl act-send-focused)
                Send-RowCtlKey Return
                [void](Assert-RowCtl act-after-send)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl act-approve-focused)
                Send-RowCtlKey Space
                [void](Assert-RowCtl act-after-approve)
            }
            rowctl-remove {
                [void](Assert-RowCtl tree before-remove)
                Focus-RowCtlListRow0
                [void](Assert-RowCtl list-row0 remove-list-row0)
                Send-RowCtlKey Tab
                [void](Assert-RowCtl tab-option-1 remove-option-1)
                Send-RowCtlKey Tab
                $approve = Assert-RowCtl tab-approve remove-approve-focused
                Invoke-RowCtlRemoveAndRefocus $approve.path
                [void](Assert-RowCtl remove-after)
            }
            default {
                throw "Unknown list-row-controls case '$Name'"
            }
        }
        Close-RowCtlClean
        $traceOut = Invoke-RowCtlPython trace $caseDir $slug
        Driver-Log $traceOut
    })
}
