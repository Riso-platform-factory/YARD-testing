$growRoot = $PSScriptRoot
$growChecks = Join-Path $growRoot checks.py

if (-not ('GrowInput' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;

public static class GrowInput {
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
        Thread.Sleep(45);
    }

    public static void TypeUnicode(string text, int delayMs) {
        for (int i = 0; i < text.Length; i++) {
            ushort ch = (ushort)text[i];
            var arr = new Input[] {
                new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = ch, dwFlags = KEYEVENTF_UNICODE } } },
                new Input { type = INPUT_KEYBOARD, u = new InputUnion { ki = new KeybdInput { wVk = 0, wScan = ch, dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP } } },
            };
            if (SendInput(2, arr, Marshal.SizeOf(typeof(Input))) != 2)
                throw new System.ComponentModel.Win32Exception();
            Thread.Sleep(delayMs);
        }
    }
}
'@
}

$growVk = @{
    Return = 0x0D; Escape = 0x1B; Space = 0x20
    End = 0x23; Home = 0x24
    W = 0x57; Shift = 0x10; Ctrl = 0x11
}

function Send-GrowKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$growVk[$_] })
    [GrowInput]::SendChord($mods, [UInt16]$growVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Type-GrowText([string]$Text, [int]$DelayMs = 15) {
    Focus-Window $script:yardHandle
    [GrowInput]::TypeUnicode($Text, $DelayMs)
    [System.Windows.Forms.Application]::DoEvents()
}

function Type-GrowLines([string[]]$Lines, [int]$DelayMs = 15) {
    Focus-Window $script:yardHandle
    for ($i = 0; $i -lt $Lines.Count; $i++) {
        if ($i -gt 0) {
            [GrowInput]::SendChord([UInt16[]]@(), [UInt16]$growVk['Return'])
        }
        if ($Lines[$i].Length -gt 0) {
            [GrowInput]::TypeUnicode($Lines[$i], $DelayMs)
        }
        [System.Windows.Forms.Application]::DoEvents()
    }
}

function Invoke-GrowPython {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $growChecks @args 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    $text = (($output | ForEach-Object { "$_" }) -join "`n").Trim()
    if ($code -eq 75) { throw [OcrTimedOutException]::new($text) }
    if ($code -ne 0) { throw "text-area-grow check failed: $text" }
    return $text
}

function Read-GrowNode($Element, $Parent, $Rows, $ClientBounds) {
    $id = $Rows.Count
    $c = $Element.Current
    $role = $c.ControlType.ProgrammaticName
    $vp = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    $tp = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $b = $c.BoundingRectangle
    $bounds = if (
        -not $b.IsEmpty -and
        -not [double]::IsNaN($b.X) -and -not [double]::IsInfinity($b.Width) -and
        $b.Width -gt 0 -and $b.Height -gt 0
    ) {
        @([int]$b.X, [int]$b.Y, [int]$b.Width, [int]$b.Height)
    } else { $null }

    $val = $null
    $doc = $null
    $txt = ''
    if ($role -ceq 'ControlType.Edit') {
        if ($vp) { $val = $vp.Current.Value }
        if ($tp) { $doc = $tp.DocumentRange.GetText(-1) }
        if ($null -eq $val -and $null -ne $doc) { $val = $doc }
        if ($null -eq $val) { $val = '' }
        $txt = $val
    } elseif ($tp) {
        $txt = $tp.DocumentRange.GetText(-1)
    }

    $entry = [ordered]@{
        id = $id
        parent = $Parent
        name = $c.Name
        description = $c.HelpText
        role = $role
        focused = [bool]$c.HasKeyboardFocus
        selected = $(if ($selected) { [bool]$selected.Current.IsSelected } else { $false })
        offscreen = [bool]$c.IsOffscreen
        has_value_pattern = [bool]($null -ne $vp)
        has_text_pattern = [bool]($null -ne $tp)
        document_text = $doc
        value = $(if ($null -ne $val) { $val } else { '' })
        text = $txt
        bounds = $bounds
    }
    if ($null -eq $Parent -and $null -ne $ClientBounds) {
        $entry['client_bounds'] = $ClientBounds
    }
    $Rows.Add([pscustomobject]$entry)

    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $child = $walker.GetFirstChild($Element)
    while ($child) {
        Read-GrowNode $child $id $Rows $null
        $child = $walker.GetNextSibling($child)
    }
}

function Write-GrowSnapshot([string]$Path) {
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $cb = [DesktopInput]::GetClientBounds($script:yardHandle)
    $clientBounds = if ($cb -and ($cb[2] - $cb[0]) -gt 0 -and ($cb[3] - $cb[1]) -gt 0) {
        @([int]$cb[0], [int]$cb[1], [int]($cb[2] - $cb[0]), [int]($cb[3] - $cb[1]))
    } else { $null }
    $rows = [System.Collections.Generic.List[object]]::new()
    Read-GrowNode $window $null $rows $clientBounds
    $arr = @($rows.ToArray())
    ConvertTo-Json -InputObject $arr -Depth 8 | Set-Content -Encoding UTF8 $Path
    return ,$arr
}

function Capture-Grow1x([string]$Name) {
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $cb = [DesktopInput]::GetClientBounds($script:yardHandle)
    if ($cb -and ($cb[2] - $cb[0]) -gt 0 -and ($cb[3] - $cb[1]) -gt 0) {
        $pixels = [Drawing.Rectangle]::FromLTRB([int]$cb[0], [int]$cb[1], [int]$cb[2], [int]$cb[3])
    } else {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $area = $window.Current.BoundingRectangle
        $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
    }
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
    return @{ path = (Join-Path $caseDir "$Name.png"); x = [int]$bounds.X; y = [int]$bounds.Y; w = [int]$bounds.Width; h = [int]$bounds.Height }
}

function Assert-Grow([string]$Phase, [string]$ShotName = '', [string[]]$ExtraArgs = @(), [int]$Seconds = 12) {
    $stem = if ($ShotName) { $ShotName } else { $Phase }
    $path = Join-Path $caseDir "$stem-uia.json"
    $state = @{ error = ''; summary = $null }
    try {
        [void](Wait-Observation "text-area-grow $Phase" {
            try {
                [void](Write-GrowSnapshot $path)
            } catch [System.Windows.Automation.ElementNotAvailableException] {
                $state.error = $_.Exception.Message
                return $false
            } catch [System.Runtime.InteropServices.COMException] {
                $state.error = $_.Exception.Message
                return $false
            }
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $growChecks tree $path $Phase @ExtraArgs 2>&1
            $code = $LASTEXITCODE
            $ErrorActionPreference = 'Stop'
            if ($code -eq 0) {
                $jsonLine = (($output | ForEach-Object { "$_" }) | Select-Object -Last 1).Trim()
                $state.summary = $jsonLine | ConvertFrom-Json
                return $true
            }
            $state.error = (($output | ForEach-Object { "$_" }) | Select-Object -Last 3) -join ' '
            $false
        } $Seconds)
    } catch {
        if ($state.error) { throw "$($_.Exception.Message): $($state.error)" }
        throw
    }
    $shot = Capture-Grow1x $stem
    Driver-Log "UIA verified phase=$Phase status='$($state.summary.status)' ($($shot.w)x$($shot.h) at $($shot.x),$($shot.y))."
    return @{ path = $path; shot = $shot; summary = $state.summary }
}

function Get-GrowNode([string]$Name, [string]$ControlType) {
    Wait-Observation "text-area-grow node '$Name' ($ControlType)" {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $matches = @(Get-RawUiaDescendants $window | Where-Object {
            try {
                $_.Current.Name -ceq $Name -and $_.Current.ControlType.ProgrammaticName -ceq $ControlType
            } catch [System.Windows.Automation.ElementNotAvailableException] {
                $false
            }
        })
        if ($matches.Count -eq 1) { $matches[0] }
    }
}

function Click-GrowButton([string]$Name) {
    $node = Get-GrowNode $Name 'ControlType.Button'
    Focus-Window $script:yardHandle
    $b = $node.Current.BoundingRectangle
    if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0) {
        throw "Empty bounds for button '$Name'"
    }
    $x = [int]($b.Left + $b.Width / 2)
    $y = [int]($b.Top + $b.Height / 2)
    [void](Assert-PointInWindowAndWorkArea $x $y $script:yardHandle $Name)
    [DesktopInput]::ClickWithSendInput($x, $y)
    [System.Windows.Forms.Application]::DoEvents()
    Driver-Log "Clicked button '$Name' at ($x, $y)."
}

function Focus-GrowField([string]$Name) {
    $node = Get-GrowNode $Name 'ControlType.Edit'
    Focus-Window $script:yardHandle
    $b = $node.Current.BoundingRectangle
    if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0) {
        throw "Empty bounds for text area '$Name'"
    }
    $x = [int]($b.Left + $b.Width / 2)
    $y = [int]($b.Top + $b.Height / 2)
    [void](Assert-PointInWindowAndWorkArea $x $y $script:yardHandle $Name)
    [DesktopInput]::ClickWithSendInput($x, $y)
    [System.Windows.Forms.Application]::DoEvents()
    [void](Wait-Observation "UIA focus on '$Name'" {
        $cur = Get-GrowNode $Name 'ControlType.Edit'
        [bool]$cur.Current.HasKeyboardFocus
    } 6)
    Driver-Log "Focused text area '$Name' at ($x, $y)."
}

function Format-GrowBox($Box) {
    "$($Box[0]),$($Box[1]),$($Box[2]),$($Box[3])"
}

function Set-GrowLocale([string]$Locale) {
    & python -X utf8 (Join-Path $growRoot '../i18n/checks.py') seed (Join-Path $caseDir home) $Locale
    if ($LASTEXITCODE -ne 0) { throw "Locale fixture failed for '$Locale'" }
}

function Close-GrowClean {
    if (-not $script:app) { return }
    Send-GrowKey W @('Ctrl', 'Shift')
    if (-not $script:app.WaitForExit(15000)) { throw 'YARD window did not close cleanly' }
    $script:app.WaitForExit()
    if ($script:app.ExitCode -ne 0) { throw "YARD exited with code $($script:app.ExitCode)" }
    $script:app.Dispose()
    $script:app = $null
    $script:yardWindow = $null
    $script:yardHandle = [IntPtr]::Zero
}

. (Join-Path $PSScriptRoot '../../scripts/tour-case.ps1')

function Invoke-TourCheckpoint([string]$Stage) {
    $refs = @()
    if ($Stage -eq 'after-drag') {
        $refs = @('--ref', "before-drag=$(Join-Path $caseDir 'before-drag-uia.json')")
    }
    [void](Assert-Grow $Stage $Stage $refs)
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $slug = $Name -replace '^grow-', ''
        Set-GrowLocale en
        Start-Yard $feature.tour 'grow'
        switch ($Name) {
            text-area-grow-drag-keeps-parent {
                Trace text-area-tour-init
                Invoke-TourSteps $Name
            }
            grow-type {
                $initial = Assert-Grow 'initial'
                Focus-GrowField 'Message'
                Type-GrowText 'Quokka line one'
                $line1 = Assert-Grow 'type-line-1' 'line-1' @('--ref', "initial=$($initial.path)")
                Send-GrowKey Return
                Type-GrowText 'Bramble line two'
                $line2 = Assert-Grow 'type-line-2' 'line-2' @('--ref', "initial=$($initial.path)")
                Send-GrowKey Return
                Type-GrowText 'Thistle line three'
                $line3 = Assert-Grow 'type-line-3' 'line-3' @('--ref', "initial=$($initial.path)", '--ref', "line-2=$($line2.path)")
                Driver-Log (Invoke-GrowPython diff-images $line1.shot.path $line2.shot.path 200)
                Driver-Log (Invoke-GrowPython diff-images $line2.shot.path $line3.shot.path 200)
                $crop = Join-Path $caseDir 'line-3-crop.png'
                $box = Format-GrowBox $line3.summary.message_bounds
                $origin = "$($line3.shot.x),$($line3.shot.y)"
                Driver-Log (Invoke-GrowPython crop-ocr $tesseract $line3.shot.path $crop $box $origin '--present' 'Quokka' '--present' 'Bramble' '--present' 'Thistle')
            }
            grow-limit {
                $initial = Assert-Grow 'initial'
                # Click Fill 10 lines while Message is unfocused and do not move the pointer afterward.
                Click-GrowButton 'Fill 10 lines'
                $filled = Assert-Grow 'limit-filled' 'filled-10' @('--ref', "initial=$($initial.path)")
                $filledCrop = Join-Path $caseDir 'filled-10-crop.png'
                $filledBox = Format-GrowBox $filled.summary.message_bounds
                $filledOrigin = "$($filled.shot.x),$($filled.shot.y)"
                Driver-Log (Invoke-GrowPython crop-ocr $tesseract $filled.shot.path $filledCrop $filledBox $filledOrigin '--present' 'Line\s*1\b' '--absent' 'Line\s*10\b')

                Focus-GrowField 'Message'
                Send-GrowKey End @('Ctrl')
                Type-GrowText ' tailmark'
                Send-GrowKey Return
                Type-GrowText 'Endcap 11'
                $typedEnd = Assert-Grow 'limit-typed-end' 'typed-at-end' @('--ref', "filled=$($filled.path)")
                $endCrop = Join-Path $caseDir 'typed-at-end-crop.png'
                $endBox = Format-GrowBox $typedEnd.summary.message_bounds
                $endOrigin = "$($typedEnd.shot.x),$($typedEnd.shot.y)"
                Driver-Log (Invoke-GrowPython crop-ocr $tesseract $typedEnd.shot.path $endCrop $endBox $endOrigin '--present' 'Line\s*10' '--present' 'Endcap' '--absent' 'Line\s*1\b')
                Driver-Log (Invoke-GrowPython diff-images $filledCrop $endCrop 500)

                Click-GrowButton 'Send'
                [void](Assert-Grow 'limit-cleared' 'cleared' @('--ref', "initial=$($initial.path)"))
                Focus-GrowField 'Message'
                Type-GrowLines @('Sixcap 1', 'Sixcap 2', 'Sixcap 3', 'Sixcap 4', 'Sixcap 5', 'Sixcap 6')
                [void](Assert-Grow 'limit-six' 'six-lines' @('--ref', "initial=$($initial.path)", '--ref', "filled=$($filled.path)"))
            }
            grow-send {
                $initial = Assert-Grow 'initial'
                Focus-GrowField 'Message'
                Type-GrowLines @('Saffron one', 'Saffron two', 'Saffron three')
                [void](Assert-Grow 'send-before-button' 'before-send' @('--ref', "initial=$($initial.path)"))
                Click-GrowButton 'Send'
                [void](Assert-Grow 'send-after-button' 'after-send' @('--ref', "initial=$($initial.path)"))
                Focus-GrowField 'Message'
                Type-GrowLines @('Cobalt alpha', 'Cobalt beta', 'Cobalt gamma')
                [void](Assert-Grow 'send-before-confirm' 'before-confirm' @('--ref', "initial=$($initial.path)"))
                Send-GrowKey Return @('Ctrl')
                [void](Assert-Grow 'send-after-confirm' 'after-confirm' @('--ref', "initial=$($initial.path)"))
            }
            grow-width {
                $initial = Assert-Grow 'initial'
                Focus-GrowField 'Message'
                Type-GrowText 'Quarzite wrap line alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec romeo sierra tango zebra' 10
                $wideBefore = Assert-Grow 'width-wide-before' 'wide-before' @('--ref', "initial=$($initial.path)")
                Click-GrowButton 'Narrow'
                [void](Assert-Grow 'width-narrow' 'narrow' @('--ref', "wide-before=$($wideBefore.path)"))
                Click-GrowButton 'Wide'
                [void](Assert-Grow 'width-wide-after' 'wide-after' @('--ref', "wide-before=$($wideBefore.path)"))
            }
            grow-notes {
                $initial = Assert-Grow 'initial'
                $planPath = Join-Path $caseDir 'notes-plan.json'
                $plan = (Invoke-GrowPython notes-plan $initial.path $planPath) | ConvertFrom-Json
                Driver-Log "Planned $($plan.total_lines) Notes lines (line_h=$($plan.line_h))."
                Focus-GrowField 'Notes (no limit)'
                Type-GrowLines @($plan.lines) 12
                $grown = Assert-Grow 'notes-grown' 'notes-grown' @('--ref', "initial=$($initial.path)", '--plan', $planPath) 15
                $caretCrop = Join-Path $caseDir 'notes-caret-crop.png'
                $caretBox = Format-GrowBox $grown.summary.caret_crop
                $grownOrigin = "$($grown.shot.x),$($grown.shot.y)"
                Driver-Log (Invoke-GrowPython crop-ocr $tesseract $grown.shot.path $caretCrop $caretBox $grownOrigin '--present' 'CairnEnd')

                $wx = [int]$grown.summary.wheel_x
                $wy = [int]$grown.summary.wheel_y
                [void](Assert-PointInWindowAndWorkArea $wx $wy $script:yardHandle 'Notes wheel target')
                Focus-Window $script:yardHandle
                [DesktopInput]::ScrollWheel($wx, $wy, 120, 12)
                [System.Windows.Forms.Application]::DoEvents()
                $scrolled = Assert-Grow 'notes-scrolled' 'notes-scrolled' @('--ref', "notes-grown=$($grown.path)")
                Driver-Log (Invoke-GrowPython diff-images $grown.shot.path $scrolled.shot.path 500)
            }
            default {
                throw "Unknown text-area-grow case '$Name'"
            }
        }
        Close-GrowClean
        $traceOut = Invoke-GrowPython trace $caseDir $slug windows
        Driver-Log $traceOut
    })
}
