$taChecks = Join-Path $PSScriptRoot checks.py

if (-not ('TaInput' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Threading;

public static class TaInput {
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
    [DllImport("user32.dll")]
    public static extern bool IsIconic(IntPtr window);
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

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
        for (int i = 0; i < text.Length; i++) {
            if (char.IsHighSurrogate(text[i]) && i + 1 < text.Length && char.IsLowSurrogate(text[i + 1])) {
                ushort hi = (ushort)text[i];
                ushort lo = (ushort)text[i + 1];
                var pair = new Input[] {
                    new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = hi, dwFlags = KEYEVENTF_UNICODE } } },
                    new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = hi, dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP } } },
                    new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = lo, dwFlags = KEYEVENTF_UNICODE } } },
                    new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = lo, dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP } } },
                };
                if (SendInput(4, pair, Marshal.SizeOf(typeof(Input))) != 4)
                    throw new System.ComponentModel.Win32Exception();
                i++;
            } else {
                ushort ch = (ushort)text[i];
                var arr = new Input[] {
                    new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = ch, dwFlags = KEYEVENTF_UNICODE } } },
                    new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = ch, dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP } } },
                };
                if (SendInput(2, arr, Marshal.SizeOf(typeof(Input))) != 2)
                    throw new System.ComponentModel.Win32Exception();
            }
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

$taVk = @{
    Tab = 0x09; Return = 0x0D; Escape = 0x1B; Space = 0x20
    PageUp = 0x21; PageDown = 0x22; End = 0x23; Home = 0x24
    Left = 0x25; Up = 0x26; Right = 0x27; Down = 0x28
    A = 0x41; C = 0x43; V = 0x56; X = 0x58; Y = 0x59; Z = 0x5A
    Shift = 0x10; Ctrl = 0x11
}

function Send-TaKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$taVk[$_] })
    [TaInput]::SendChord($mods, [UInt16]$taVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Type-TaUnicode([string]$Text) {
    Focus-Window $script:yardHandle
    [TaInput]::TypeUnicode($Text)
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-TaCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $taChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Find-TaNode([string]$Name, [string]$ControlType = '') {
    if (-not $ControlType -and $Name -in @('Notes', 'Read-only sample')) { $ControlType = 'ControlType.Edit' }
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    foreach ($el in Get-RawUiaDescendants $script:yardWindow) {
        try {
            $c = $el.Current
            if ($c.IsOffscreen) { continue }
            if ($c.Name -cne $Name) { continue }
            if ($ControlType -and $c.ControlType.ProgrammaticName -cne $ControlType) { continue }
            return $el
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    return $null
}

function Wait-TaNode([string]$Name, [string]$ControlType = '') {
    Wait-Observation "UIA node '$Name' ($ControlType)" { Find-TaNode $Name $ControlType } 8
}

function Click-TaNode($Element) {
    Focus-Window $script:yardHandle
    $b = $Element.Current.BoundingRectangle
    if ($b.IsEmpty) { throw "Empty bounds for '$($Element.Current.Name)'" }
    [DesktopInput]::ClickWithSendInput([int]($b.X + $b.Width / 2), [int]($b.Y + $b.Height / 2))
    [System.Windows.Forms.Application]::DoEvents()
}

function Read-TaValueAndText($Element) {
    $vp = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    $tp = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
    if (-not $vp) { throw "Element '$($Element.Current.Name)' does not expose UIA ValuePattern." }
    $doc = $null
    $sel = $null
    if ($tp) {
        $doc = $tp.DocumentRange.GetText(-1)
        $ranges = $tp.GetSelection()
        if ($ranges -and $ranges.Length -gt 0) { $sel = $ranges[0].GetText(-1) }
    }
    [pscustomobject]@{
        Value = $vp.Current.Value
        IsReadOnly = $vp.Current.IsReadOnly
        HasTextPattern = [bool]$tp
        DocumentText = $doc
        SelectionText = $sel
    }
}

function Capture-TaCrop([string]$Image, $Element, [int]$Scale = 2, [int]$ExtraBottom = 0) {
    $b = $Element.Current.BoundingRectangle
    if ($b.IsEmpty) { throw "Empty bounds for crop $Image" }
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $rect = [Drawing.Rectangle]::FromLTRB(
        [int]$b.Left - 4, [int]$b.Top - 4,
        [int]$b.Right + 4, [int]$b.Bottom + 4 + $ExtraBottom
    )
    $crop = [Drawing.Rectangle]::Intersect($screen, $rect)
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

function Wait-TaCropOcr([string]$Image, $Element, [string[]]$OcrArgs, [int]$ExtraBottom = 0) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Capture-TaCrop $Image $Element 2 $ExtraBottom
        try {
            Invoke-TaCheck ocr $tesseract (Join-Path $caseDir "$Image.png") @OcrArgs
            return
        } catch {
            $last = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 8)
    throw $last
}

. (Join-Path $PSScriptRoot '../../scripts/tour-case.ps1')

function Invoke-TourCheckpoint([string]$Stage) {
    Wait-TaCropOcr "notes-$Stage" (Wait-TaNode 'Notes' 'ControlType.Edit') @('--checkpoint', $Stage)
}

function Invoke-TaTraceCount([string]$HomePath) {
    $ErrorActionPreference = 'Continue'
    $output = & python $taChecks trace-count $HomePath 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    return [int]($output -join '').Trim()
}

function Wait-TaNotesFocus([bool]$Focused) {
    [void](Wait-Observation "Notes HasKeyboardFocus=$Focused" {
        $el = Find-TaNode 'Notes' 'ControlType.Edit'
        if ($el -and [bool]$el.Current.HasKeyboardFocus -eq $Focused) { $true }
    } 8)
}

function Wait-TaCaretBlink([string]$HomePath, [int]$After, [string]$Phase, [int]$Seconds = 3) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $ErrorActionPreference = 'Continue'
        $output = & python $taChecks trace caret-blink $HomePath $After $Phase 2>&1
        if ($LASTEXITCODE -eq 0) {
            Driver-Log ($output -join ' ')
            return
        }
        $last = ($output -join ' ')
        Start-Sleep -Milliseconds 150
    } while ($timer.Elapsed.TotalSeconds -lt $Seconds)
    throw $last
}

function Run-TaCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    switch ($Name) {
        ta-caret-blink {
            # Windows Server runners detect OS reduce_motion=true, which keeps the caret solid.
            $configPath = Join-Path $homePath config
            New-Item -ItemType Directory -Path $configPath -Force | Out-Null
            [IO.File]::WriteAllText((Join-Path $configPath settings.json), '{"accessibility":{"reduce_motion":"off"}}', [Text.UTF8Encoding]::new($false))
            Start-Yard $feature.tour 1
            Trace text-area-tour-init
            Trace a11y-apply --field reduce_motion=False
            [void](Wait-TaNode 'Notes' 'ControlType.Edit')
            Wait-TaNotesFocus $false

            # Start unfocused: no caret blink line in 2 s.
            $after = Invoke-TaTraceCount $homePath
            Start-Sleep -Seconds 2
            Invoke-TaCheck trace caret-blink $homePath $after none

            # Focus Notes: at least 3 alternating lines in 3 s.
            $after = Invoke-TaTraceCount $homePath
            Click-TaNode (Wait-TaNode 'Notes' 'ControlType.Edit')
            Wait-TaNotesFocus $true
            Wait-TaCaretBlink $homePath $after alternating 3

            # Move focus to another control: no new line in 2 s.
            Send-TaKey Tab
            Wait-TaNotesFocus $false
            $after = Invoke-TaTraceCount $homePath
            Start-Sleep -Seconds 2
            Invoke-TaCheck trace caret-blink $homePath $after none

            # Focus Notes again, then take focus away from the window.
            Click-TaNode (Wait-TaNode 'Notes' 'ControlType.Edit')
            Wait-TaNotesFocus $true
            $after = Invoke-TaTraceCount $homePath
            Wait-TaCaretBlink $homePath $after alternating 3

            [void][DesktopInput]::ShowWindow($script:yardHandle, 6) # SW_MINIMIZE
            [void](Wait-Observation 'YARD window minimized or inactive' {
                [TaInput]::IsIconic($script:yardHandle) -or ([TaInput]::GetForegroundWindow() -ne $script:yardHandle)
            } 5)
            $after = Invoke-TaTraceCount $homePath
            Start-Sleep -Seconds 2
            Invoke-TaCheck trace caret-blink $homePath $after none

            # Bring focus back to the window: blinking starts again.
            $after = Invoke-TaTraceCount $homePath
            [void][DesktopInput]::ShowWindow($script:yardHandle, 9) # SW_RESTORE
            Focus-Window $script:yardHandle
            Wait-TaCaretBlink $homePath $after alternating 3
        }
        text-area-select-all-keeps-view {
            Start-Yard $feature.tour (Get-TourSpec $Name value)
            Trace text-area-tour-init
            Invoke-TourSteps $Name
            Invoke-TaCheck trace no-leaks $homePath 'the quick brown fox'
        }
        ta-inactive {
            Start-Yard $feature.tour ''
            Start-Sleep -Milliseconds 400
            if (Find-TaNode 'Notes') { throw 'Inactive text_area_tour exposed Notes.' }
            if (Find-TaNode 'Read-only sample') { throw 'Inactive text_area_tour exposed Read-only sample.' }
            Invoke-TaCheck trace inactive $homePath
        }

        ta-type-confirm-unicode {
            Start-Yard $feature.tour 1
            Trace text-area-tour-init

            $notes = Wait-TaNode 'Notes'
            Click-TaNode $notes
            Start-Sleep -Milliseconds 150
            $emptyState = Read-TaValueAndText (Wait-TaNode 'Notes')
            if ($emptyState.Value -ne '') { throw "Expected empty initial value, got '$($emptyState.Value)'" }
            Wait-TaCropOcr notes-placeholder $notes @('--present', '\b\S?rite something\b')

            # Type real keys including newline, IME-free Unicode (café), and emoji (🚀).
            $cafe = "second line caf$([char]0x00E9) $([char]::ConvertFromUtf32(0x1F680))"
            Type-TaUnicode 'hello amber'
            Send-TaKey Return
            Type-TaUnicode $cafe
            Start-Sleep -Milliseconds 250

            Trace text-area-edit --level TRACE --field kind=type --message edited
            Trace text-area-edit --level TRACE --field kind=newline --message edited
            Invoke-TaCheck trace multibyte-type $homePath 2

            # Confirm with Ctrl+Enter.
            Send-TaKey Return @('Ctrl')
            Trace text-area-confirm --message confirmed
            Trace text-area-tour-confirmed --message confirmed --event-field count=1

            $state = Read-TaValueAndText (Wait-TaNode 'Notes')
            Driver-Log "UIA Notes: HasTextPattern=$($state.HasTextPattern) ValueLen=$($state.Value.Length) DocLen=$(if ($null -ne $state.DocumentText) { $state.DocumentText.Length } else { -1 })"
            $expected = "hello amber`n$cafe"
            if ($state.Value -cne $expected) {
                throw "UIA ValuePattern mismatch: expected '$expected' (len $($expected.Length)), got '$($state.Value)' (len $($state.Value.Length))"
            }
            if (-not $state.HasTextPattern) {
                throw 'Expected Notes to expose UIA TextPattern.'
            }
            if ($state.DocumentText -cne $expected) {
                throw "UIA TextPattern DocumentRange mismatch: expected '$expected', got '$($state.DocumentText)'"
            }

            Wait-TaCropOcr notes-typed (Wait-TaNode 'Notes') @('--present', 'hello amber', '--present', 'Confirmed:\s*1') 76
            Invoke-TaCheck trace no-leaks $homePath 'hello amber' 'second line' "caf$([char]0x00E9)"
        }

        ta-select-clipboard-undo {
            Start-Yard $feature.tour 1
            Trace text-area-tour-init

            $notes = Wait-TaNode 'Notes'
            Click-TaNode $notes
            Start-Sleep -Milliseconds 150
            Type-TaUnicode 'alpha beta'
            Send-TaKey Return
            Type-TaUnicode 'gamma delta'
            Start-Sleep -Milliseconds 200

            # Select all and verify UIA TextPattern selection reports the selected text.
            Send-TaKey A @('Ctrl')
            Start-Sleep -Milliseconds 150
            $selState = Read-TaValueAndText (Wait-TaNode 'Notes')
            if ($selState.SelectionText -cne "alpha beta`ngamma delta") {
                throw "Expected UIA TextPattern selection 'alpha beta\ngamma delta', got '$($selState.SelectionText)'"
            }
            Driver-Log "UIA TextPattern selection verified (len=$($selState.SelectionText.Length))."

            Send-TaKey C @('Ctrl')
            Start-Sleep -Milliseconds 100
            Send-TaKey End @('Ctrl')
            Send-TaKey Return
            Send-TaKey V @('Ctrl')
            Trace text-area-edit --level TRACE --field kind=paste --message edited

            # Select last word and cut.
            Send-TaKey Left @('Ctrl', 'Shift')
            Start-Sleep -Milliseconds 100
            Send-TaKey X @('Ctrl')
            Trace text-area-edit --level TRACE --field kind=cut --message edited

            # Undo cut, undo paste, redo paste.
            Send-TaKey Z @('Ctrl')
            Trace text-area-edit --level TRACE --field kind=undo --message history
            Send-TaKey Z @('Ctrl')
            Trace text-area-edit --level TRACE --field kind=undo --message history --minimum 2
            Send-TaKey Y @('Ctrl')
            Trace text-area-edit --level TRACE --field kind=redo --message history

            $after = Read-TaValueAndText (Wait-TaNode 'Notes')
            $want = "alpha beta`ngamma delta`nalpha beta`ngamma delta"
            if ($after.Value -cne $want) {
                throw "Expected value after clipboard/undo/redo to be '$want', got '$($after.Value)'"
            }
            Capture notes-clipboard $script:yardWindow
            Invoke-TaCheck trace no-leaks $homePath 'alpha beta' 'gamma delta'
        }

        ta-readonly-load-scroll-clear {
            Start-Yard $feature.tour 1
            Trace text-area-tour-init

            $ro = Wait-TaNode 'Read-only sample'
            $roState = Read-TaValueAndText $ro
            if (-not $roState.IsReadOnly) {
                throw 'Expected UIA ValuePattern.IsReadOnly=true on Read-only sample.'
            }
            Driver-Log "Read-only sample UIA verified: IsReadOnly=$($roState.IsReadOnly) ValueLen=$($roState.Value.Length)"

            # Select and copy from Read-only sample; edits must be refused.
            Click-TaNode $ro
            Start-Sleep -Milliseconds 150
            Send-TaKey A @('Ctrl')
            Start-Sleep -Milliseconds 100
            Send-TaKey C @('Ctrl')
            Start-Sleep -Milliseconds 100
            Type-TaUnicode 'MUTATE'
            Send-TaKey X @('Ctrl')
            Send-TaKey V @('Ctrl')
            Start-Sleep -Milliseconds 200
            Invoke-TaCheck trace no-edit-count $homePath 0

            # Paste into Notes to prove copy from Read-only sample worked.
            $notes = Wait-TaNode 'Notes'
            Click-TaNode $notes
            Start-Sleep -Milliseconds 150
            Send-TaKey V @('Ctrl')
            Trace text-area-edit --level TRACE --field kind=paste --message edited
            $pasted = Read-TaValueAndText (Wait-TaNode 'Notes')
            if ($pasted.Value -notlike '*This area is read-only.*') {
                throw "Expected Read-only sample text pasted into Notes, got '$($pasted.Value)'"
            }

            # Load 100 KB (lines), verify top shows Line 1, then wheel-scroll down.
            Click-TaNode (Wait-TaNode 'Load 100 KB (lines)' 'ControlType.Button')
            Trace text-area-tour-load --field sample=lines --message loading
            Trace text-area-set --message set
            $notes = Wait-TaNode 'Notes'
            Wait-TaCropOcr notes-lines-top $notes @('--present', 'Line 1')

            $nb = $notes.Current.BoundingRectangle
            $cx = [int]($nb.X + $nb.Width / 2)
            $cy = [int]($nb.Y + $nb.Height / 2)
            Click-TaNode $notes
            Start-Sleep -Milliseconds 100
            [TaInput]::Wheel($cx, $cy, -120, 12)
            Start-Sleep -Milliseconds 250
            Capture-TaCrop notes-lines-scrolled (Wait-TaNode 'Notes') 2 0
            Invoke-TaCheck diff-images (Join-Path $caseDir 'notes-lines-top.png') (Join-Path $caseDir 'notes-lines-scrolled.png') 500
            Invoke-TaCheck ocr $tesseract (Join-Path $caseDir 'notes-lines-scrolled.png') '--absent' 'Line 1:'

            # Type after scrolling reveals caret and edits.
            Type-TaUnicode 'Z'
            Trace text-area-edit --level TRACE --field kind=type --message edited

            # Load 100 KB (paragraph), Ctrl+End, type.
            Click-TaNode (Wait-TaNode 'Load 100 KB (paragraph)' 'ControlType.Button')
            Trace text-area-tour-load --field sample=paragraph --message loading
            Trace text-area-set --message set --minimum 2
            Click-TaNode (Wait-TaNode 'Notes')
            Send-TaKey End @('Ctrl')
            Type-TaUnicode '!'
            Trace text-area-edit --level TRACE --field kind=type --message edited --minimum 2

            # Clear restores empty value and placeholder.
            Click-TaNode (Wait-TaNode 'Clear' 'ControlType.Button')
            Trace text-area-tour-clear --message cleared
            Trace text-area-set --message set --minimum 3
            $cleared = Read-TaValueAndText (Wait-TaNode 'Notes')
            if ($cleared.Value -ne '') {
                throw "Expected Notes empty after Clear, got len=$($cleared.Value.Length)"
            }
            Wait-TaCropOcr notes-cleared (Wait-TaNode 'Notes') @('--present', '\b\S?rite something\b')
            Invoke-TaCheck trace no-leaks $homePath 'MUTATE' 'This area is read-only'
        }

        default { throw "Unknown text-area case '$Name'" }
    }
}

function Run-FeatureCase([string]$Name) {
    if ($Name -eq 'ta-ime') {
        $directory = Join-Path $results $Name
        New-Item -ItemType Directory -Force $directory | Out-Null
        Write-Result $directory BLOCKED 'Headless Windows runner has no interactive composing IME (e.g., Vietnamese Telex or Japanese) to verify candidate window placement and composition commit.'
        return
    }
    [void](Run-Case $Name { Run-TaCase $Name })
}
