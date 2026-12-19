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
    public static extern bool UnloadKeyboardLayout(IntPtr hkl);
    [DllImport("user32.dll")]
    static extern int GetKeyboardLayoutList(int nBuff, [Out] IntPtr[] lpList);
    [DllImport("user32.dll")]
    static extern uint MapVirtualKeyExW(uint code, uint mapType, IntPtr hkl);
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

    public static ushort ScanForVKey(uint vk, IntPtr hkl) {
        return (ushort)MapVirtualKeyExW(vk, 0, hkl);
    }

    public static bool RequestLayout(IntPtr hwnd, IntPtr hkl) {
        return PostMessageW(hwnd, WM_INPUTLANGCHANGEREQUEST, UIntPtr.Zero, hkl);
    }
}
'@
}

# Hardware AT Set 1 scan codes: Left Ctrl=0x1D, Left Shift=0x2A, US '['=0x1A, US '`'=0x29, US 'Z'=0x2C, US 'Y'/DE 'Z'=0x15.
function Send-LayoutScan([UInt16[]]$Mods, [UInt16]$Scan) {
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
    $region = [Drawing.Rectangle]::new(0, 0, [int](580 * $scale), [int](340 * $scale))
    Read-Card $Image $Expected -Phrase -Region $region
}

function Close-KbLayoutClean {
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

            Send-LayoutScan @([UInt16]0x1D) ([UInt16]0x1A)
            Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Bracket' --message fired
            Send-LayoutScan @([UInt16]0x1D, [UInt16]0x2A) ([UInt16]0x2C)
            Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::ShiftZ' --message fired
            Send-LayoutScan @([UInt16]0x1D) ([UInt16]0x29)
            Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Backtick' --message fired
            Read-KbLayoutCard after-us @('Backtick')
        }
        kblayout-switch {
            $initialLayouts = @([KbLayoutInput]::ListLayouts())
            $deHkl = [KbLayoutInput]::LoadKeyboardLayoutW('00000407', 1)
            $usHkl = [KbLayoutInput]::LoadKeyboardLayoutW('00000409', 1)
            if ($usHkl -eq [IntPtr]::Zero -or $deHkl -eq [IntPtr]::Zero) {
                throw [DesktopInputUnavailableException]::new("LoadKeyboardLayoutW could not load US ($usHkl) and German ($deHkl) layouts on this runner.")
            }
            $deWasLoaded = $initialLayouts -contains $deHkl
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

                $activeHkl = [KbLayoutInput]::GetWindowLayout($script:yardHandle)
                # GPUI's WindowsKeyboardMapper maps US '[' -> VK_OEM_4 (0xDB) and '`' -> VK_OEM_3 (0xC0)
                # in the active layout, while letters like 'Z' (0x5A) follow the layout's own VK_Z.
                $deBracketScan = [KbLayoutInput]::ScanForVKey(0xDB, $deHkl)
                $deBacktickScan = [KbLayoutInput]::ScanForVKey(0xC0, $deHkl)
                $deZScan = [KbLayoutInput]::ScanForVKey(0x5A, $deHkl)
                Driver-Log ("German active HKL=0x{0:X}; scan codes: Bracket(VK_OEM_4)=0x{1:X2}, Backtick(VK_OEM_3)=0x{2:X2}, Z(VK_Z)=0x{3:X2}" -f $activeHkl.ToInt64(), $deBracketScan, $deBacktickScan, $deZScan)
                if ($deBracketScan -eq 0 -or $deBacktickScan -eq 0 -or $deZScan -eq 0) {
                    throw "MapVirtualKeyExW returned 0 for German layout HKL 0x$($deHkl.ToInt64().ToString('X'))."
                }
                if ($deBracketScan -eq 0x1A -or $deBacktickScan -eq 0x29 -or $deZScan -eq 0x2C) {
                    throw "German scan codes did not remap away from US positions: bracket=0x$($deBracketScan.ToString('X2')) backtick=0x$($deBacktickScan.ToString('X2')) z=0x$($deZScan.ToString('X2'))."
                }

                Send-LayoutScan @([UInt16]0x1D) ([UInt16]$deBracketScan)
                Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Bracket' --message fired
                Send-LayoutScan @([UInt16]0x1D) ([UInt16]$deBacktickScan)
                Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Backtick' --message fired
                Send-LayoutScan @([UInt16]0x1D, [UInt16]0x2A) ([UInt16]$deZScan)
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
                Send-LayoutScan @([UInt16]0x1D) ([UInt16]0x1A)
                Trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Bracket' --message fired --minimum 2
                Capture restored-us $script:yardWindow
            } finally {
                try {
                    if ($script:yardHandle -and $script:yardHandle -ne [IntPtr]::Zero -and $usHkl -ne [IntPtr]::Zero) {
                        [void][KbLayoutInput]::RequestLayout($script:yardHandle, $usHkl)
                    }
                    [void][KbLayoutInput]::LoadKeyboardLayoutW('00000409', 1)
                    if (-not $deWasLoaded -and $deHkl -ne [IntPtr]::Zero) {
                        [void][KbLayoutInput]::UnloadKeyboardLayout($deHkl)
                    }
                } catch {}
            }
        }
    }
    Close-KbLayoutClean
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-KbLayoutCase $Name })
}
