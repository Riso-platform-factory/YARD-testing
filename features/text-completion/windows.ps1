$completeRoot = $PSScriptRoot
$completeChecks = Join-Path $completeRoot checks.py
$nativeUiaSource = Join-Path $completeRoot '../accessibility/NativeUiaProperties.cs'

if (-not ('CompleteInput' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;

public static class CompleteInput {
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
            if (delayMs > 0) Thread.Sleep(delayMs);
        }
    }
}
'@
}

$completeVk = @{
    BackSpace = 0x08; Tab = 0x09; Return = 0x0D; Escape = 0x1B; Space = 0x20
    Up = 0x26; Down = 0x28
    A = 0x41; W = 0x57; Z = 0x5A
    Shift = 0x10; Ctrl = 0x11
}

function Send-CompleteKey([string]$Key, [string[]]$Modifiers = @()) {
    Focus-Window $script:yardHandle
    $mods = [UInt16[]]@($Modifiers | ForEach-Object { [UInt16]$completeVk[$_] })
    [CompleteInput]::SendChord($mods, [UInt16]$completeVk[$Key])
    [System.Windows.Forms.Application]::DoEvents()
}

function Type-CompleteText([string]$Text, [int]$DelayMs = 20, [switch]$NoFocus) {
    if (-not $NoFocus) { Focus-Window $script:yardHandle }
    [CompleteInput]::TypeUnicode($Text, $DelayMs)
    [System.Windows.Forms.Application]::DoEvents()
}

function Invoke-CompletePython {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $completeChecks @args 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    $text = (($output | ForEach-Object { "$_" }) -join "`n").Trim()
    if ($code -eq 75) { throw [OcrTimedOutException]::new($text) }
    if ($code -ne 0) { throw "text-completion check failed: $text" }
    return $text
}

function Read-CompleteNode($Element, $Parent, $Rows, $ClientBounds) {
    $id = $Rows.Count
    $c = $Element.Current
    $role = $c.ControlType.ProgrammaticName
    $vp = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    $tp = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $expand = Get-Pattern $Element ([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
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
    $controllerFor = $null
    if ($role -ceq 'ControlType.Edit') {
        if ($vp) { $val = $vp.Current.Value }
        if ($tp) { $doc = $tp.DocumentRange.GetText(-1) }
        if ($null -eq $val -and $null -ne $doc) { $val = $doc }
        if ($null -eq $val) { $val = '' }
        $txt = $val
        try {
            $rawCtrl = $Element.GetCurrentPropertyValue([System.Windows.Automation.AutomationElement]::ControllerForProperty)
            if ($null -ne $rawCtrl -and $rawCtrl -ne [System.Windows.Automation.AutomationElement]::NotSupported) {
                $ctrlList = [System.Collections.Generic.List[string]]::new()
                foreach ($ce in @($rawCtrl)) {
                    if ($ce -is [System.Windows.Automation.AutomationElement]) {
                        try {
                            $ctrlList.Add($ce.Current.ControlType.ProgrammaticName)
                        } catch [System.Windows.Automation.ElementNotAvailableException] {}
                    }
                }
                $controllerFor = @($ctrlList.ToArray())
            }
        } catch {
            $controllerFor = $null
        }
    } elseif ($tp) {
        $txt = $tp.DocumentRange.GetText(-1)
    }

    $pos = $null
    $size = $null
    $desc = $c.HelpText
    $ariaRole = ''
    if ($role -ceq 'ControlType.ListItem') {
        try {
            $runtimeId = [int[]]$Element.GetRuntimeId()
            $ctId = [int]$c.ControlType.Id
            $vals = [NativeUiaProperties]::ReadForElement(
                $script:yardHandle, $c.Name, $runtimeId, $ctId,
                [NativeUiaProperties]::PositionInSet,
                [NativeUiaProperties]::SizeOfSet,
                30159
            )
            $pos = $vals[0]
            $size = $vals[1]
            if ($vals[2] -is [string] -and $vals[2].Length -gt 0) {
                $desc = $vals[2]
            }
        } catch {}
    } elseif ($role -ceq 'ControlType.Window' -and $null -ne $Parent -and $c.Name -ceq 'Mention a person') {
        try {
            $runtimeId = [int[]]$Element.GetRuntimeId()
            $ctId = [int]$c.ControlType.Id
            $vals = [NativeUiaProperties]::ReadForElement(
                $script:yardHandle, $c.Name, $runtimeId, $ctId,
                [NativeUiaProperties]::AriaRole
            )
            if ($vals[0] -is [string]) { $ariaRole = $vals[0] }
        } catch {}
    }

    $expandedVal = if ($expand) {
        $expand.Current.ExpandCollapseState -eq [System.Windows.Automation.ExpandCollapseState]::Expanded
    } else { $null }

    $entry = [ordered]@{
        id = $id
        parent = $Parent
        name = $c.Name
        description = $(if ($null -ne $desc) { $desc } else { '' })
        role = $role
        aria_role = $ariaRole
        focused = [bool]$c.HasKeyboardFocus
        selected = $(if ($selected) { [bool]$selected.Current.IsSelected } else { $false })
        expanded = $expandedVal
        position = $pos
        size = $size
        controller_for = $controllerFor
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
        Read-CompleteNode $child $id $Rows $null
        $child = $walker.GetNextSibling($child)
    }
}

function Write-CompleteSnapshot([string]$Path) {
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $cb = [DesktopInput]::GetClientBounds($script:yardHandle)
    $clientBounds = if ($cb -and ($cb[2] - $cb[0]) -gt 0 -and ($cb[3] - $cb[1]) -gt 0) {
        @([int]$cb[0], [int]$cb[1], [int]($cb[2] - $cb[0]), [int]($cb[3] - $cb[1]))
    } else { $null }
    $rows = [System.Collections.Generic.List[object]]::new()
    Read-CompleteNode $window $null $rows $clientBounds
    $arr = @($rows.ToArray())
    ConvertTo-Json -InputObject $arr -Depth 8 | Set-Content -Encoding UTF8 $Path
    return ,$arr
}

function Capture-Complete1x([string]$Name) {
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

function Assert-Complete([string]$Phase, [string]$ShotName = '', [string[]]$ExtraArgs = @(), [int]$Seconds = 12) {
    $stem = if ($ShotName) { $ShotName } else { $Phase }
    $path = Join-Path $caseDir "$stem-uia.json"
    $state = @{ error = ''; summary = $null }
    try {
        [void](Wait-Observation "text-completion $Phase" {
            try {
                [void](Write-CompleteSnapshot $path)
            } catch [System.Windows.Automation.ElementNotAvailableException] {
                $state.error = $_.Exception.Message
                return $false
            } catch [System.Runtime.InteropServices.COMException] {
                $state.error = $_.Exception.Message
                return $false
            }
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $completeChecks tree $path $Phase @ExtraArgs 2>&1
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
    $shot = Capture-Complete1x $stem
    Driver-Log "UIA verified phase=$Phase status='$($state.summary.status)' ($($shot.w)x$($shot.h) at $($shot.x),$($shot.y))."
    return @{ path = $path; shot = $shot; summary = $state.summary }
}

function Observe-PendingImmediate {
    # Fast-poll pure UIA without spawning Python inside the 300ms lookup window.
    $path = Join-Path $caseDir 'pending-immediate-uia.json'
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $captured = $false
    while ($sw.ElapsedMilliseconds -lt 350) {
        try {
            $rows = Write-CompleteSnapshot $path
            $msg = $rows | Where-Object { $_.role -ceq 'ControlType.Edit' -and $_.name -ceq 'Message' } | Select-Object -First 1
            if ($msg -and $msg.value -ceq '#') {
                $captured = $true
                break
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
        } catch [System.Runtime.InteropServices.COMException] {}
        Start-Sleep -Milliseconds 15
    }
    $elapsedMs = $sw.ElapsedMilliseconds
    if (-not $captured) {
        throw "Did not observe '#' in Message before pending timeout (${elapsedMs}ms)"
    }
    $shot = Capture-Complete1x 'pending-immediate'
    $summary = (Invoke-CompletePython tree $path 'pending-immediate') | ConvertFrom-Json
    Driver-Log "UIA verified phase=pending-immediate elapsed_ms=$elapsedMs status='$($summary.status)'."
    return @{ path = $path; shot = $shot; summary = $summary }
}

function Get-CompleteNode([string]$Name, [string]$ControlType) {
    Wait-Observation "text-completion node '$Name' ($ControlType)" {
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

function Click-CompleteButton([string]$Name) {
    $node = Get-CompleteNode $Name 'ControlType.Button'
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

function Focus-CompleteField([string]$Name) {
    $node = Get-CompleteNode $Name 'ControlType.Edit'
    if (-not [bool]$node.Current.HasKeyboardFocus) {
        Focus-Window $script:yardHandle
        $b = $node.Current.BoundingRectangle
        if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0) {
            throw "Empty bounds for text field '$Name'"
        }
        $x = [int]($b.Left + $b.Width / 2)
        $y = [int]($b.Top + $b.Height / 2)
        [void](Assert-PointInWindowAndWorkArea $x $y $script:yardHandle $Name)
        [DesktopInput]::ClickWithSendInput($x, $y)
        [System.Windows.Forms.Application]::DoEvents()
    }
    [void](Wait-Observation "UIA focus on '$Name'" {
        $cur = Get-CompleteNode $Name 'ControlType.Edit'
        [bool]$cur.Current.HasKeyboardFocus
    } 6)
    Driver-Log "Focused text field '$Name'."
}

function Format-CompleteBox($Box) {
    "$($Box[0]),$($Box[1]),$($Box[2]),$($Box[3])"
}

function Set-CompleteLocale([string]$Locale) {
    & python -X utf8 (Join-Path $completeRoot '../i18n/checks.py') seed (Join-Path $caseDir home) $Locale
    if ($LASTEXITCODE -ne 0) { throw "Locale fixture failed for '$Locale'" }
}

function Close-CompleteClean {
    if (-not $script:app) { return }
    Send-CompleteKey W @('Ctrl', 'Shift')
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
        if (-not ('NativeUiaProperties' -as [type])) {
            Add-Type -Path $nativeUiaSource
        }
        $slug = $Name.Substring('complete-'.Length)
        Set-CompleteLocale en
        Start-Yard $feature.tour 'complete'
        switch ($Name) {
            complete-open {
                [void](Assert-Complete 'initial')
                Focus-CompleteField 'Message'
                $focused = Assert-Complete 'message-focused' 'focused'

                Type-CompleteText 'Hi @' 25
                $openAt = Assert-Complete 'open-at'
                $origin = "$($openAt.shot.x),$($openAt.shot.y)"
                $vis = (Invoke-CompletePython check-popup-visual $focused.shot.path $openAt.shot.path `
                    (Format-CompleteBox $openAt.summary.message_bounds) `
                    (Format-CompleteBox $openAt.summary.popup_box) `
                    $origin $openAt.summary.popup_side 1000 110) | ConvertFrom-Json
                $popupBox = Format-CompleteBox $vis.bbox
                $openCrop = Join-Path $caseDir 'open-at-popup-crop.png'
                Driver-Log (Invoke-CompletePython crop-ocr $tesseract $openAt.shot.path $openCrop $popupBox $origin `
                    '--present' 'Ada' '--present' 'Alan' '--present' 'Grace' '--present' 'Linus')

                # Type 'a' without refocusing to prove Message kept keyboard focus.
                Type-CompleteText 'a' 20 -NoFocus
                $filtered = Assert-Complete 'open-at-a'
                $fOrigin = "$($filtered.shot.x),$($filtered.shot.y)"
                Driver-Log (Invoke-CompletePython diff-images $openAt.shot.path $filtered.shot.path 300 $popupBox $fOrigin)
                $filteredCrop = Join-Path $caseDir 'open-at-a-popup-crop.png'
                Driver-Log (Invoke-CompletePython crop-ocr $tesseract $filtered.shot.path $filteredCrop $popupBox $fOrigin `
                    '--present' 'Ada' '--present' 'Alan' '--present' 'Grace' '--present' 'Barbara' `
                    '--absent' 'Linus' '--absent' '\bKen\b')
            }
            complete-keys {
                [void](Assert-Complete 'initial')
                Focus-CompleteField 'Message'
                $focused = Assert-Complete 'message-focused' 'focused'

                Type-CompleteText 'Hi @a' 25
                $keysOpen = Assert-Complete 'keys-open'
                $origin = "$($keysOpen.shot.x),$($keysOpen.shot.y)"
                $vis = (Invoke-CompletePython check-popup-visual $focused.shot.path $keysOpen.shot.path `
                    (Format-CompleteBox $keysOpen.summary.message_bounds) `
                    (Format-CompleteBox $keysOpen.summary.popup_box) `
                    $origin $keysOpen.summary.popup_side 800 85) | ConvertFrom-Json
                $popupBox = Format-CompleteBox $vis.bbox

                Send-CompleteKey Down
                $keysDown = Assert-Complete 'keys-down'
                Driver-Log (Invoke-CompletePython diff-images $keysOpen.shot.path $keysDown.shot.path 100 $popupBox $origin)

                Send-CompleteKey Return
                $keysAccepted = Assert-Complete 'keys-accepted'
                Driver-Log (Invoke-CompletePython diff-images $keysDown.shot.path $keysAccepted.shot.path 800 $popupBox $origin)

                Send-CompleteKey Z @('Ctrl')
                [void](Assert-Complete 'keys-undone')

                Type-CompleteText ' @a' 25
                $reopened = Assert-Complete 'keys-reopened'

                Send-CompleteKey Escape
                $escaped = Assert-Complete 'keys-escaped'
                $rOrigin = "$($reopened.shot.x),$($reopened.shot.y)"
                Driver-Log (Invoke-CompletePython diff-images $reopened.shot.path $escaped.shot.path 800 `
                    (Format-CompleteBox $reopened.summary.popup_box) $rOrigin)

                Type-CompleteText 'd' 20 -NoFocus
                Start-Sleep -Milliseconds 250
                [void](Assert-Complete 'keys-after-escape-d')
            }
            complete-pending {
                [void](Assert-Complete 'initial')
                Focus-CompleteField 'Message'
                $focused = Assert-Complete 'message-focused' 'focused'

                Type-CompleteText '#' 0 -NoFocus
                [void](Observe-PendingImmediate)

                $ready = Assert-Complete 'pending-ready' '' @() 6
                $origin = "$($ready.shot.x),$($ready.shot.y)"
                $vis = (Invoke-CompletePython check-popup-visual $focused.shot.path $ready.shot.path `
                    (Format-CompleteBox $ready.summary.message_bounds) `
                    (Format-CompleteBox $ready.summary.popup_box) `
                    $origin $ready.summary.popup_side 600 70) | ConvertFrom-Json
                $popupBox = Format-CompleteBox $vis.bbox
                $readyCrop = Join-Path $caseDir 'pending-ready-popup-crop.png'
                Driver-Log (Invoke-CompletePython crop-ocr $tesseract $ready.shot.path $readyCrop $popupBox $origin `
                    '--present' 'release.?notes' '--present' 'login.?bug' '--present' 'design.?review' '--present' 'onboarding')

                Send-CompleteKey Tab
                $accepted = Assert-Complete 'pending-accepted'
                Driver-Log (Invoke-CompletePython diff-images $ready.shot.path $accepted.shot.path 600 $popupBox $origin)
            }
            complete-closed-keys {
                $initial = Assert-Complete 'initial'
                Focus-CompleteField 'Message'
                Type-CompleteText 'Quill line one' 20
                Send-CompleteKey Return
                Type-CompleteText 'Vesper line two' 20 -NoFocus
                $msgAfter = Assert-Complete 'closed-message-newline' '' @('--ref', "initial=$($initial.path)")
                Driver-Log (Invoke-CompletePython diff-images $initial.shot.path $msgAfter.shot.path 200)
                $msgCrop = Join-Path $caseDir 'closed-message-crop.png'
                $msgBox = Format-CompleteBox $msgAfter.summary.message_bounds
                $msgOrigin = "$($msgAfter.shot.x),$($msgAfter.shot.y)"
                Driver-Log (Invoke-CompletePython crop-ocr $tesseract $msgAfter.shot.path $msgCrop $msgBox $msgOrigin `
                    '--present' 'Quill' '--present' 'Vesper')

                Focus-CompleteField 'Search'
                Type-CompleteText 'Bramble query' 20
                [void](Assert-Complete 'closed-search-focused')

                Send-CompleteKey Tab
                [void](Assert-Complete 'closed-search-tabbed')
            }
            complete-dialog {
                [void](Assert-Complete 'initial')
                Click-CompleteButton 'In a dialog'
                Focus-CompleteField 'Person'
                $dialogOpen = Assert-Complete 'dialog-open'

                Type-CompleteText '@' 20 -NoFocus
                $listOpen = Assert-Complete 'dialog-list-open'
                $origin = "$($listOpen.shot.x),$($listOpen.shot.y)"
                $vis = (Invoke-CompletePython check-popup-visual $dialogOpen.shot.path $listOpen.shot.path `
                    (Format-CompleteBox $listOpen.summary.person_bounds) `
                    (Format-CompleteBox $listOpen.summary.popup_box) `
                    $origin $listOpen.summary.popup_side 800 110) | ConvertFrom-Json
                $popupBox = Format-CompleteBox $vis.bbox
                $dialogCrop = Join-Path $caseDir 'dialog-list-open-popup-crop.png'
                Driver-Log (Invoke-CompletePython crop-ocr $tesseract $listOpen.shot.path $dialogCrop $popupBox $origin `
                    '--present' 'Ada' '--present' 'Alan' '--present' 'Grace' '--present' 'Linus')

                Send-CompleteKey Escape
                $listClosed = Assert-Complete 'dialog-list-closed'
                Driver-Log (Invoke-CompletePython diff-images $listOpen.shot.path $listClosed.shot.path 800 $popupBox $origin)
                $esc1Crop = Join-Path $caseDir 'dialog-list-closed-popup-crop.png'
                Driver-Log (Invoke-CompletePython crop-ocr $tesseract $listClosed.shot.path $esc1Crop $popupBox $origin `
                    '--absent' 'Alan' '--absent' 'Grace' '--absent' 'Linus')

                Send-CompleteKey Escape
                $dialogClosed = Assert-Complete 'dialog-closed'
                Driver-Log (Invoke-CompletePython diff-images $listClosed.shot.path $dialogClosed.shot.path 1000)
            }
            default {
                throw "Unknown text-completion case '$Name'"
            }
        }
        Close-CompleteClean
        $traceOut = Invoke-CompletePython trace $caseDir $slug windows
        Driver-Log $traceOut
    })
}
