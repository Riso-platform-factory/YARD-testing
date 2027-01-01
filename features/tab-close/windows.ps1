$tcChecks = Join-Path $PSScriptRoot checks.py

if (-not ('TcNative' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;

public static class TcNative {
    const uint INPUT_KEYBOARD = 1;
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

    static Input KeyEvent(ushort vk, bool up) {
        return new Input {
            type = INPUT_KEYBOARD,
            u = new InputUnion {
                ki = new KeybdInput {
                    wVk = vk,
                    wScan = (ushort)MapVirtualKeyW(vk, 0),
                    dwFlags = up ? KEYEVENTF_KEYUP : 0u,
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

$tcVk = @{ W = 0x57; T = 0x54; Ctrl = 0x11; Shift = 0x10 }

function Send-TcKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$tcVk[$_] })
    [TcNative]::SendChord($mods, [UInt16]$tcVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Get-TcTabs {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $tabType = [System.Windows.Automation.ControlType]::TabItem
    $items = @()
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen -or $c.ControlType -ne $tabType) { continue }
            $b = $c.BoundingRectangle
            if ($b.IsEmpty -or $b.Width -le 0) { continue }
            $items += @{ name = $c.Name; x = [int]$b.X; y = [int]$b.Y; element = $el }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    return @($items | Sort-Object { $_.x }, { $_.y })
}

function Wait-TcTabs([string]$SnapshotName, [string[]]$Expected) {
    $expectedKey = $Expected -join "`n"
    $observed = Wait-Observation "tabs [$($Expected -join ', ')]" {
        $tabs = Get-TcTabs
        $names = @($tabs | ForEach-Object { $_.name })
        if (($names -join "`n") -ceq $expectedKey) {
            return @{ names = $names }
        }
    } 8
    $json = ConvertTo-Json -InputObject @($observed.names) -Compress
    [System.IO.File]::WriteAllText((Join-Path $caseDir "$SnapshotName.json"), $json, (New-Object System.Text.UTF8Encoding($false)))
    Driver-Log "$SnapshotName observed tabs: $($observed.names -join ', ')"
}

function Click-TcTab([string]$Name) {
    $target = Wait-Observation "tab '$Name'" {
        $hit = Get-TcTabs | Where-Object { $_.name -ceq $Name } | Select-Object -First 1
        if ($hit) { return $hit.element }
    } 8
    Focus-Window $script:yardHandle
    $b = $target.Current.BoundingRectangle
    [DesktopInput]::ClickWithSendInput([int]($b.X + $b.Width / 2), [int]($b.Y + $b.Height / 2))
    [System.Windows.Forms.Application]::DoEvents()
}

function Answer-TcPrompt([string]$Image, [string]$Answer) {
    # PromptLevel::Info may use an Info/Information caption; match any visible #32770 containing the question.
    $dialog = Wait-Observation 'YARD Close this tab? TaskDialog' {
        $candidate = Native-Dialog ''
        if ($candidate -and (Find-Element $candidate @{ Name = 'Close this tab?'; IsOffscreen = $false })) {
            $candidate
        }
    }
    $dialogHandle = [IntPtr]$dialog.Current.NativeWindowHandle
    Capture $Image $dialog
    $selected = $null
    foreach ($label in @('Close', 'Cancel')) {
        $button = Wait-Observation "visible TaskDialog button '$label'" {
            Find-Element $dialog @{ Name = $label; ClassName = 'CCPushButton'; IsOffscreen = $false }
        }
        if ($label -ceq $Answer) { $selected = $button }
    }
    Focus-Window $dialogHandle
    Invoke-Element $selected
    Driver-Log "Answered '$Answer' in the Close this tab? TaskDialog."
    $processId = $script:app.Id
    [void](Wait-Observation "TaskDialog HWND $dialogHandle to close" {
        $dialogHandle -notin [DesktopInput]::TopLevelWindows($processId)
    })
}

function Close-TcClean {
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

function Run-TcCase([string]$Name) {
    $allTabs = @('Alpha', 'Beta', 'gamma', 'Ask first', 'Keep open', 'A tab title that is too long to fit in the tab bar')
    $noAsk = @('Alpha', 'Beta', 'gamma', 'Keep open', 'A tab title that is too long to fit in the tab bar')
    $noAskAlpha = @('Beta', 'gamma', 'Keep open', 'A tab title that is too long to fit in the tab bar')
    $noAskAlphaBeta = @('gamma', 'Keep open', 'A tab title that is too long to fit in the tab bar')

    $homePath = Join-Path $caseDir home
    & python (Join-Path $PSScriptRoot '../i18n/checks.py') seed $homePath en
    if ($LASTEXITCODE -ne 0) { throw 'Failed to seed English locale.' }

    Start-Yard $feature.tour titles
    Wait-TcTabs tabs-initial $allTabs
    Capture initial $script:yardWindow

    # 1. gamma is required: Ctrl+W is refused.
    Click-TcTab 'gamma'
    Send-TcKey W @('Ctrl')
    Trace tab-close --field node=gamma --field by=key
    Wait-TcTabs tabs-after-gamma $allTabs

    # 2. Ask first prompts "Close this tab?": Cancel keeps it open.
    Click-TcTab 'Ask first'
    Send-TcKey W @('Ctrl')
    Trace tab-close --field node=ask --field by=key --event-field extension=layout_tour --message prompted --level DEBUG
    Answer-TcPrompt ask-prompt-cancel Cancel
    Trace tab-close --field node=ask --field by=key --message 'tab close refused' --level INFO --event-field node=ask
    Wait-TcTabs tabs-after-ask-cancel $allTabs

    # 3. Ask first again: Close removes the tab.
    Send-TcKey W @('Ctrl')
    Trace tab-close --field node=ask --field by=key --event-field extension=layout_tour --message prompted --level DEBUG --minimum 2
    Answer-TcPrompt ask-prompt-close Close
    Trace tab-close --field node=ask --field by=key --message 'tab close' --level DEBUG --event-field node=ask
    Wait-TcTabs tabs-after-ask-close $noAsk

    # 4. Keep open always refuses Ctrl+W.
    Click-TcTab 'Keep open'
    Send-TcKey W @('Ctrl')
    Trace tab-close --field node=refuse --field by=key --message 'tab close refused' --level INFO --event-field node=refuse
    Wait-TcTabs tabs-after-refuse $noAsk

    # 5. Close Alpha and Beta so Ctrl+Shift+T restores multiple tabs at their places.
    Click-TcTab 'Alpha'
    Send-TcKey W @('Ctrl')
    Trace tab-close --field node=alpha --field by=key --message 'tab close' --level DEBUG --event-field node=alpha
    Wait-TcTabs tabs-after-alpha-close $noAskAlpha

    Click-TcTab 'Beta'
    Send-TcKey W @('Ctrl')
    Trace tab-close --field node=beta --field by=key --message 'tab close' --level DEBUG --event-field node=beta
    Wait-TcTabs tabs-after-beta-close $noAskAlphaBeta

    # 6. Ctrl+Shift+T restores Beta, Alpha, then Ask first at their places, then logs no closed tabs.
    Send-TcKey T @('Ctrl', 'Shift')
    Trace tab-reopen --message 'tab reopened' --level DEBUG --event-field node=beta
    Wait-TcTabs tabs-after-reopen-1 $noAskAlpha

    Send-TcKey T @('Ctrl', 'Shift')
    Trace tab-reopen --message 'tab reopened' --level DEBUG --event-field node=alpha
    Wait-TcTabs tabs-after-reopen-2 $noAsk

    Send-TcKey T @('Ctrl', 'Shift')
    Trace tab-reopen --message 'tab reopened' --level DEBUG --event-field node=ask
    Wait-TcTabs tabs-after-reopen-3 $allTabs

    Send-TcKey T @('Ctrl', 'Shift')
    Trace tab-reopen --message 'no closed tabs' --level INFO
    Wait-TcTabs tabs-after-reopen-4 $allTabs
    Capture reopened $script:yardWindow

    Close-TcClean
    $ErrorActionPreference = 'Continue'
    $output = & python $tcChecks trace $caseDir 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-TcCase $Name })
}
