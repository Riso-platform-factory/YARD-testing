$kblayoutChecks = Join-Path $PSScriptRoot checks.py

if (-not ('KbLayoutInput' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Threading;

public static class KbLayoutInput {
    const uint INPUT_KEYBOARD = 1;
    const uint KEYEVENTF_KEYUP = 0x0002;
    const uint KEYEVENTF_SCANCODE = 0x0008;
    const uint WM_INPUTLANGCHANGEREQUEST = 0x0050;
    const uint KLF_ACTIVATE = 0x00000001;

    [DllImport("user32.dll", SetLastError = true)]
    static extern uint SendInput(uint count, Input[] inputs, int size);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern IntPtr LoadKeyboardLayoutW(string klid, uint flags);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool PostMessageW(IntPtr hWnd, uint msg, UIntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")]
    static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")]
    static extern IntPtr GetKeyboardLayout(uint threadId);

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

    static Input ScanEvent(ushort scan, bool up) {
        return new Input {
            type = INPUT_KEYBOARD,
            u = new InputUnion {
                ki = new KeybdInput {
                    wVk = 0,
                    wScan = scan,
                    dwFlags = KEYEVENTF_SCANCODE | (up ? KEYEVENTF_KEYUP : 0u),
                }
            }
        };
    }

    public static void SendScanChord(ushort[] modScans, ushort keyScan) {
        var list = new System.Collections.Generic.List<Input>();
        foreach (ushort m in modScans) list.Add(ScanEvent(m, false));
        list.Add(ScanEvent(keyScan, false));
        list.Add(ScanEvent(keyScan, true));
        for (int i = modScans.Length - 1; i >= 0; i--) list.Add(ScanEvent(modScans[i], true));
        var arr = list.ToArray();
        if (SendInput((uint)arr.Length, arr, Marshal.SizeOf(typeof(Input))) != arr.Length)
            throw new System.ComponentModel.Win32Exception();
        Thread.Sleep(80);
    }

    public static IntPtr GetWindowLayout(IntPtr hwnd) {
        uint pid;
        uint tid = GetWindowThreadProcessId(hwnd, out pid);
        return GetKeyboardLayout(tid);
    }

    public static bool RequestLayout(IntPtr hwnd, IntPtr hkl) {
        return PostMessageW(hwnd, WM_INPUTLANGCHANGEREQUEST, UIntPtr.Zero, hkl);
    }
}
'@
}

# Hardware AT Set 1 scan codes: Left Ctrl=0x1D, Left Shift=0x2A, US '['=0x1A, US '`'=0x29, US 'Z'=0x2C, US 'Y'/DE 'Z'=0x15.
function Send-LayoutScan([ushort[]]$Mods, [ushort]$Scan) {
    Focus-Window $script:yardHandle
    [KbLayoutInput]::SendScanChord($Mods, $Scan)
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-KbLayoutCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $kblayoutChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Read-KbLayoutCard([string]$Image, [string[]]$Expected) {
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    $region = [Drawing.Rectangle]::new(0, 0, [int](520 * $scale), [int](260 * $scale))
    Read-Card $Image $Expected -Phrase -Region $region
}

function Run-KbLayoutCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    switch ($Name) {
        kblayout-inactive {
            Start-Yard $feature.tour ''
            Start-Sleep -Milliseconds 400
            Invoke-KbLayoutCheck inactive $homePath
        }
        kblayout-us {
            Start-Yard $feature.tour '1'
            Trace keyboard-layout-tour-init
            Trace keyboard-layout --message 'current layout'
            Read-KbLayoutCard startup @('Keyboard layout', 'Layout id', 'Bindings')

            Send-LayoutScan @([ushort]0x1D) ([ushort]0x1A)
            Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Bracket' --message fired
            Send-LayoutScan @([ushort]0x1D, [ushort]0x2A) ([ushort]0x2C)
            Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::ShiftZ' --message fired
            Send-LayoutScan @([ushort]0x1D) ([ushort]0x29)
            Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Backtick' --message fired
            Read-KbLayoutCard after-us @('Backtick')
        }
        kblayout-switch {
            $usHkl = [KbLayoutInput]::LoadKeyboardLayoutW('00000409', 1)
            $deHkl = [KbLayoutInput]::LoadKeyboardLayoutW('00000407', 1)
            if ($usHkl -eq [IntPtr]::Zero -or $deHkl -eq [IntPtr]::Zero) {
                throw [DesktopInputUnavailableException]::new("LoadKeyboardLayoutW could not load US ($usHkl) and German ($deHkl) layouts on this runner.")
            }
            try {
                Start-Yard $feature.tour '1'
                Trace keyboard-layout --message 'current layout'
                [void][KbLayoutInput]::RequestLayout($script:yardHandle, $usHkl)
                Start-Sleep -Milliseconds 300

                # Switch to German layout.
                if (-not [KbLayoutInput]::RequestLayout($script:yardHandle, $deHkl)) {
                    throw [DesktopInputUnavailableException]::new('WM_INPUTLANGCHANGEREQUEST to German failed on this runner.')
                }
                Trace keyboard-layout-change --message 'layout changed'
                Trace keyboard-layout-change --message 'bindings rebuilt'
                Trace keyboard-layout-tour-layout --message shown
                Capture switched-de $script:yardWindow

                # Punctuation maps to US physical positions; Ctrl+Shift+Z follows German Z (scan 0x15).
                Send-LayoutScan @([ushort]0x1D) ([ushort]0x1A)
                Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Bracket' --message fired
                Send-LayoutScan @([ushort]0x1D) ([ushort]0x29)
                Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Backtick' --message fired
                Send-LayoutScan @([ushort]0x1D, [ushort]0x2A) ([ushort]0x15)
                Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::ShiftZ' --message fired

                # Selecting the same layout again must not trigger another rebuild.
                [void][KbLayoutInput]::RequestLayout($script:yardHandle, $deHkl)
                Start-Sleep -Milliseconds 600
                Invoke-KbLayoutCheck change-count $homePath 1

                # Switch back to US layout.
                [void][KbLayoutInput]::RequestLayout($script:yardHandle, $usHkl)
                Trace keyboard-layout-change --message 'layout changed' --minimum 2
                Trace keyboard-layout-change --message 'bindings rebuilt' --minimum 2
                Trace keyboard-layout-tour-layout --message shown --minimum 2
                Invoke-KbLayoutCheck change-count $homePath 2
                Send-LayoutScan @([ushort]0x1D) ([ushort]0x1A)
                Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Bracket' --message fired --minimum 2
                Capture restored-us $script:yardWindow
            } finally {
                try {
                    if ($script:yardHandle -and $script:yardHandle -ne [IntPtr]::Zero -and $usHkl -ne [IntPtr]::Zero) {
                        [void][KbLayoutInput]::RequestLayout($script:yardHandle, $usHkl)
                    }
                    [void][KbLayoutInput]::LoadKeyboardLayoutW('00000409', 1)
                } catch {}
            }
        }
    }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-KbLayoutCase $Name })
}
