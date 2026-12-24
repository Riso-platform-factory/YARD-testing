$fcChecks = Join-Path $PSScriptRoot checks.py

if (-not ('ForcedColorsNative' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading;

public static class ForcedColorsNative {
    [StructLayout(LayoutKind.Sequential)]
    struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    struct POINT { public int X, Y; }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    public struct HIGHCONTRASTW {
        public uint cbSize;
        public uint dwFlags;
        public IntPtr lpszDefaultScheme;
    }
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

    const uint INPUT_MOUSE = 0;
    const uint MOUSEEVENTF_WHEEL = 0x0800;
    const uint SPI_GETHIGHCONTRAST = 0x0042;
    const uint SPI_SETHIGHCONTRAST = 0x0043;
    const uint HCF_HIGHCONTRASTON = 0x00000001;
    const uint SPIF_UPDATEINIFILE = 0x01;
    const uint SPIF_SENDCHANGE = 0x02;

    // Documented GetSysColor indices in YARD's SystemColorRole::ALL order:
    // Window, WindowText, ButtonFace, ButtonText, Highlight, HighlightText, GrayText, Hotlight.
    static readonly int[] RoleIndices = new int[] { 5, 8, 15, 18, 13, 14, 17, 26 };

    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetClientRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool ClientToScreen(IntPtr hWnd, ref POINT point);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool MoveWindow(IntPtr hWnd, int x, int y, int width, int height, bool repaint);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool SystemParametersInfoW(uint action, uint param, ref HIGHCONTRASTW hc, uint winIni);
    [DllImport("user32.dll")]
    static extern uint GetSysColor(int nIndex);
    [DllImport("user32.dll", SetLastError = true)]
    static extern uint SendInput(uint count, Input[] inputs, int size);
    [DllImport("user32.dll")]
    static extern bool SetCursorPos(int x, int y);

    public static void ScrollWheel(int x, int y, int delta, int repeats) {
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

    public static Rectangle GetClientScreenRect(IntPtr hwnd) {
        RECT r;
        if (!GetClientRect(hwnd, out r)) throw new System.ComponentModel.Win32Exception();
        POINT pt = new POINT { X = 0, Y = 0 };
        if (!ClientToScreen(hwnd, ref pt)) throw new System.ComponentModel.Win32Exception();
        return new Rectangle(pt.X, pt.Y, r.Right - r.Left, r.Bottom - r.Top);
    }

    public static bool GetHighContrast() {
        var hc = new HIGHCONTRASTW { cbSize = (uint)Marshal.SizeOf(typeof(HIGHCONTRASTW)) };
        if (!SystemParametersInfoW(SPI_GETHIGHCONTRAST, hc.cbSize, ref hc, 0))
            throw new System.ComponentModel.Win32Exception();
        return (hc.dwFlags & HCF_HIGHCONTRASTON) != 0;
    }

    public static bool SetHighContrast(bool enabled, string schemePath) {
        var hc = new HIGHCONTRASTW { cbSize = (uint)Marshal.SizeOf(typeof(HIGHCONTRASTW)) };
        if (!SystemParametersInfoW(SPI_GETHIGHCONTRAST, hc.cbSize, ref hc, 0)) return false;
        if (enabled) hc.dwFlags |= HCF_HIGHCONTRASTON;
        else hc.dwFlags &= ~HCF_HIGHCONTRASTON;
        IntPtr schemePtr = IntPtr.Zero;
        try {
            if (!string.IsNullOrEmpty(schemePath)) {
                schemePtr = Marshal.StringToHGlobalUni(schemePath);
                hc.lpszDefaultScheme = schemePtr;
            } else {
                hc.lpszDefaultScheme = IntPtr.Zero;
            }
            return SystemParametersInfoW(SPI_SETHIGHCONTRAST, hc.cbSize, ref hc, SPIF_UPDATEINIFILE | SPIF_SENDCHANGE);
        } finally {
            if (schemePtr != IntPtr.Zero) Marshal.FreeHGlobal(schemePtr);
        }
    }

    public static uint[] ReadSysColors() {
        uint[] colors = new uint[RoleIndices.Length];
        for (int i = 0; i < RoleIndices.Length; i++) {
            colors[i] = GetSysColor(RoleIndices[i]);
        }
        return colors;
    }
}
'@ -ReferencedAssemblies System.Drawing
}

$script:fcRoles = @('Window', 'WindowText', 'ButtonFace', 'ButtonText', 'Highlight', 'HighlightText', 'GrayText', 'Hotlight')

function Invoke-ForcedColorsCheck {
    $ErrorActionPreference = 'Continue'
    $argv = @($args)
    if ($argv.Count -ge 3 -and $argv[0] -eq 'write-settings') {
        $argv[2] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes([string]$argv[2]))
    }
    $output = & python $fcChecks @argv 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
    return ($output -join "`n")
}

function Set-ForcedColorsWindowFull {
    $wa = [System.Windows.Forms.Screen]::FromHandle($script:yardHandle).WorkingArea
    if (-not [ForcedColorsNative]::MoveWindow($script:yardHandle, $wa.X, $wa.Y, $wa.Width, $wa.Height, $true)) {
        throw "MoveWindow to WorkingArea ($($wa.X),$($wa.Y) $($wa.Width)x$($wa.Height)) failed."
    }
    Start-Sleep -Milliseconds 200
    Focus-Window $script:yardHandle
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
}

function Capture-ForcedColorsClient([string]$Image) {
    $rect = [ForcedColorsNative]::GetClientScreenRect($script:yardHandle)
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $crop = [Drawing.Rectangle]::Intersect($screen, $rect)
    if ($crop.Width -le 0 -or $crop.Height -le 0) { throw "Empty client rect for $Image" }
    $bitmap = [Drawing.Bitmap]::new($crop.Width, $crop.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($crop.Location, [Drawing.Point]::Empty, $crop.Size)
        $bitmap.Save((Join-Path $caseDir "$Image.png"), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
    return $crop
}

function Find-ForcedColorsNode([string]$Name, [System.Windows.Automation.ControlType[]]$ControlTypes = @()) {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $nodes = @(Get-RawUiaDescendants $script:yardWindow | Where-Object {
        try {
            $cur = $_.Current
            $cur.Name -ceq $Name -and ($ControlTypes.Count -eq 0 -or $ControlTypes -contains $cur.ControlType)
        } catch [System.Windows.Automation.ElementNotAvailableException] { $false }
    })
    $visible = $nodes | Where-Object {
        try { -not $_.Current.IsOffscreen -and -not $_.Current.BoundingRectangle.IsEmpty }
        catch [System.Windows.Automation.ElementNotAvailableException] { $false }
    } | Select-Object -First 1
    if ($visible) { return $visible }
    return ($nodes | Select-Object -First 1)
}

function Wait-ForcedColorsStatus([string]$Expected) {
    $statusType = [System.Windows.Automation.ControlType]::StatusBar
    $textType = [System.Windows.Automation.ControlType]::Text
    [void](Wait-Observation "card status '$Expected'" {
        Find-ForcedColorsNode $Expected @($statusType, $textType)
    } 10)
    Driver-Log "UI Automation exposed status '$Expected'."
}

function Format-UiaBounds($Rect) {
    if ($null -eq $Rect -or $Rect.IsEmpty) { return 'empty' }
    return "($([int]$Rect.Left),$([int]$Rect.Top),$([int]$Rect.Right),$([int]$Rect.Bottom))"
}

function Invoke-ForcedColorsButton([string]$Label) {
    Focus-Window $script:yardHandle
    $button = Wait-Observation "transition button '$Label'" {
        Find-ForcedColorsNode $Label @($buttonType)
    } 10
    $scroll = Get-Pattern $button ([System.Windows.Automation.ScrollItemPattern]::Pattern)
    if ($scroll) {
        try { $scroll.ScrollIntoView() } catch {}
    }

    # GPUI's default Action::Click handler dispatches synthetic mouse input at
    # the node's unclipped layout center, so buttons scrolled outside CardScroll's
    # viewport ignore InvokePattern unless scrolled into the visible client rect first.
    $client = [ForcedColorsNative]::GetClientScreenRect($script:yardHandle)
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    if ($scale -le 0) { $scale = 1.0 }
    $visTop = $client.Top + [int][Math]::Ceiling(40 * $scale)
    $visBottom = $client.Bottom - [int][Math]::Ceiling(6 * $scale)
    $wheelX = $client.Left + [int]($client.Width * 0.75)
    $wheelY = $client.Top + [int]($client.Height / 2)

    $initialBounds = $null
    try { $initialBounds = $button.Current.BoundingRectangle } catch [System.Windows.Automation.ElementNotAvailableException] {}
    $scrolled = 0
    for ($attempt = 0; $attempt -lt 12; $attempt++) {
        $bounds = $null
        try {
            $bounds = $button.Current.BoundingRectangle
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            $button = Wait-Observation "transition button '$Label'" {
                Find-ForcedColorsNode $Label @($buttonType)
            } 6
            try { $bounds = $button.Current.BoundingRectangle } catch [System.Windows.Automation.ElementNotAvailableException] {}
        }
        if ($null -ne $bounds -and -not $bounds.IsEmpty -and $bounds.Top -ge $visTop -and $bounds.Bottom -le $visBottom) {
            break
        }
        $delta = if ($null -eq $bounds -or $bounds.IsEmpty -or $bounds.Bottom -gt $visBottom) { -120 } else { 120 }
        [ForcedColorsNative]::ScrollWheel($wheelX, $wheelY, $delta, 3)
        $scrolled++
        Start-Sleep -Milliseconds 150
        $refreshed = Find-ForcedColorsNode $Label @($buttonType)
        if ($refreshed) { $button = $refreshed }
    }

    $button = Wait-Observation "transition button '$Label' after scroll" {
        Find-ForcedColorsNode $Label @($buttonType)
    } 6
    $finalBounds = $null
    try { $finalBounds = $button.Current.BoundingRectangle } catch [System.Windows.Automation.ElementNotAvailableException] {}
    if ($scrolled -gt 0) {
        $clientText = "($($client.Left),$($client.Top),$($client.Right),$($client.Bottom))"
        Driver-Log "Scrolled card ${scrolled}x to reveal '$Label' (client=$clientText, before=$(Format-UiaBounds $initialBounds), after=$(Format-UiaBounds $finalBounds))."
    }
    $invoke = Get-Pattern $button ([System.Windows.Automation.InvokePattern]::Pattern)
    if (-not $invoke) {
        throw "YARD button '$Label' did not expose UIA InvokePattern (bounds=$(Format-UiaBounds $finalBounds))."
    }
    $invoke.Invoke()
    Driver-Log "UI Automation invoked YARD button '$Label' (bounds=$(Format-UiaBounds $finalBounds))"
}

function Get-SysColorsMap {
    $raw = [ForcedColorsNative]::ReadSysColors()
    $map = [ordered]@{}
    for ($i = 0; $i -lt $script:fcRoles.Count; $i++) {
        $c = [uint32]$raw[$i]
        $r = [int]($c -band 0xFF)
        $g = [int](($c -shr 8) -band 0xFF)
        $b = [int](($c -shr 16) -band 0xFF)
        $map[$script:fcRoles[$i]] = @($r, $g, $b)
    }
    return $map
}

function Format-SysColorsSummary($Map) {
    $parts = foreach ($role in $script:fcRoles) {
        $rgb = $Map[$role]
        '{0}=#{1:x2}{2:x2}{3:x2}' -f $role, $rgb[0], $rgb[1], $rgb[2]
    }
    return ($parts -join ', ')
}

function Test-SysColorsEqual($Actual, $Expected) {
    foreach ($role in $script:fcRoles) {
        if (-not $Expected.Contains($role)) { continue }
        $a = $Actual[$role]
        $e = $Expected[$role]
        if ($a[0] -ne $e[0] -or $a[1] -ne $e[1] -or $a[2] -ne $e[2]) { return $false }
    }
    return $true
}

function Test-SysColorsDifferent($A, $B) {
    foreach ($role in $script:fcRoles) {
        if ($A[$role][0] -ne $B[$role][0] -or $A[$role][1] -ne $B[$role][1] -or $A[$role][2] -ne $B[$role][2]) {
            return $true
        }
    }
    return $false
}

function Close-SpawnedSettings([int[]]$ExistingPids, [switch]$Quiet) {
    $closed = $false
    foreach ($proc in @(Get-Process -Name SystemSettings -ErrorAction SilentlyContinue)) {
        if ($ExistingPids -contains $proc.Id) { continue }
        try {
            if (-not $proc.CloseMainWindow() -or -not $proc.WaitForExit(1500)) {
                Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
                [void]$proc.WaitForExit(1000)
            }
            if ($proc.HasExited) { $closed = $true }
        } catch {}
    }
    if (-not $Quiet -and $closed) {
        Driver-Log 'Closed spawned Settings window.'
    }
}

function Wait-AndCloseSpawnedSettings([int[]]$ExistingPids, [double]$WaitSeconds = 5, [double]$SettleSeconds = 1) {
    $waitTimer = [Diagnostics.Stopwatch]::StartNew()
    $settleTimer = $null
    $closedAny = $false
    $maxTotalSeconds = $WaitSeconds + $SettleSeconds + 4
    while ($waitTimer.Elapsed.TotalSeconds -lt $maxTotalSeconds) {
        $spawnedPids = @(Get-Process -Name SystemSettings -ErrorAction SilentlyContinue | Where-Object {
            $ExistingPids -notcontains $_.Id
        } | ForEach-Object { $_.Id })
        if ($spawnedPids.Count -gt 0) {
            Close-SpawnedSettings $ExistingPids -Quiet
            $remainingPids = @(Get-Process -Name SystemSettings -ErrorAction SilentlyContinue | Where-Object {
                $ExistingPids -notcontains $_.Id
            } | ForEach-Object { $_.Id })
            if (@($spawnedPids | Where-Object { $remainingPids -notcontains $_ }).Count -gt 0) {
                $closedAny = $true
            }
            $settleTimer = [Diagnostics.Stopwatch]::StartNew()
        } elseif ($null -ne $settleTimer) {
            if ($settleTimer.Elapsed.TotalSeconds -ge $SettleSeconds) { break }
        } elseif ($waitTimer.Elapsed.TotalSeconds -ge $WaitSeconds) {
            break
        }
        Start-Sleep -Milliseconds 250
    }
    if ($closedAny) {
        Driver-Log 'Closed spawned Settings window.'
    }
}

function Parse-ThemeColors([string]$ThemePath) {
    $ErrorActionPreference = 'Continue'
    $json = & python $fcChecks parse-theme-file $ThemePath 2>&1
    if ($LASTEXITCODE -ne 0) { throw "Failed to parse theme file ${ThemePath}: $($json -join ' ')" }
    $obj = ($json -join "`n") | ConvertFrom-Json
    $map = [ordered]@{}
    foreach ($role in $script:fcRoles) {
        if ($null -ne $obj.$role) {
            $map[$role] = @([int]$obj.$role[0], [int]$obj.$role[1], [int]$obj.$role[2])
        }
    }
    return $map
}

function Switch-WindowsContrastTheme([string]$Slug, [string]$ThemePath, $ExpectedFromFile, $PreviousColors, [int[]]$ExistingSettingsPids) {
    Driver-Log "Applying contrast theme '$Slug' via shell open on $ThemePath (themecpl.dll,OpenThemeAction)"
    Start-Process -FilePath $ThemePath | Out-Null

    $checkReady = {
        if (-not [ForcedColorsNative]::GetHighContrast()) { return $false }
        $current = Get-SysColorsMap
        if ($ExpectedFromFile.Count -ge 6) {
            return (Test-SysColorsEqual $current $ExpectedFromFile)
        }
        return (Test-SysColorsDifferent $current $PreviousColors)
    }

    $timer = [Diagnostics.Stopwatch]::StartNew()
    $applied = $false
    while ($timer.Elapsed.TotalSeconds -lt 10) {
        if (& $checkReady) { $applied = $true; break }
        Start-Sleep -Milliseconds 250
    }
    if ($applied) {
        Wait-AndCloseSpawnedSettings $ExistingSettingsPids
    } else {
        Close-SpawnedSettings $ExistingSettingsPids
        $hcNow = [ForcedColorsNative]::GetHighContrast()
        $curNow = Get-SysColorsMap
        Driver-Log "Shell open did not finish applying '$Slug' within 10s (SPI_GETHIGHCONTRAST=$hcNow, GetSysColor: $(Format-SysColorsSummary $curNow)); trying SPI_SETHIGHCONTRAST."
        [void][ForcedColorsNative]::SetHighContrast($true, $ThemePath)
        $timer.Restart()
        while ($timer.Elapsed.TotalSeconds -lt 6) {
            if (& $checkReady) { $applied = $true; break }
            Start-Sleep -Milliseconds 250
        }
        Close-SpawnedSettings $ExistingSettingsPids
    }

    if (-not $applied) {
        $hcNow = [ForcedColorsNative]::GetHighContrast()
        $curNow = Get-SysColorsMap
        throw [DesktopInputUnavailableException]::new(
            "Runner did not switch Windows contrast theme to '$Slug' via .theme shell open or SPI_SETHIGHCONTRAST (SPI_GETHIGHCONTRAST=$hcNow, GetSysColor: $(Format-SysColorsSummary $curNow))."
        )
    }

    Focus-Window $script:yardHandle
    $actual = Get-SysColorsMap
    Driver-Log "System contrast theme '$Slug' active (SPI_GETHIGHCONTRAST=True); GetSysColor: $(Format-SysColorsSummary $actual)"
    return $actual
}

function Disable-WindowsContrastTheme([string]$OrigTheme, [int[]]$ExistingSettingsPids) {
    Driver-Log 'Disabling Windows contrast theme via SPI_SETHIGHCONTRAST (clear HCF_HIGHCONTRASTON).'
    [void][ForcedColorsNative]::SetHighContrast($false, $null)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt 8) {
        if (-not [ForcedColorsNative]::GetHighContrast()) { return }
        Start-Sleep -Milliseconds 200
    }
    $fallbackTheme = $OrigTheme
    if (-not $fallbackTheme -or -not (Test-Path -LiteralPath $fallbackTheme) -or $fallbackTheme -like '*Ease of Access Themes*') {
        $fallbackTheme = Join-Path $env:SystemRoot 'Resources\Themes\aero.theme'
    }
    if (Test-Path -LiteralPath $fallbackTheme) {
        Driver-Log "SPI_SETHIGHCONTRAST off did not clear HCF_HIGHCONTRASTON; applying $fallbackTheme."
        Start-Process -FilePath $fallbackTheme | Out-Null
        $cleared = $false
        $timer.Restart()
        while ($timer.Elapsed.TotalSeconds -lt 10) {
            if (-not [ForcedColorsNative]::GetHighContrast()) { $cleared = $true; break }
            Start-Sleep -Milliseconds 250
        }
        if ($cleared) {
            Wait-AndCloseSpawnedSettings $ExistingSettingsPids
        } else {
            Close-SpawnedSettings $ExistingSettingsPids
        }
        if ($script:yardHandle -and $script:yardHandle -ne [IntPtr]::Zero) {
            Focus-Window $script:yardHandle
        }
    }
    if ([ForcedColorsNative]::GetHighContrast()) {
        throw [DesktopInputUnavailableException]::new('Runner did not turn off Windows contrast theme.')
    }
}

function Move-ForcedColorsPointerAway {
    $client = [ForcedColorsNative]::GetClientScreenRect($script:yardHandle)
    $px = $client.Left + [Math]::Max(40, $client.Width - 40)
    $py = $client.Top + [Math]::Min(80, [Math]::Max(40, [int]($client.Height / 8)))
    [void][DesktopInput]::SetCursorPos($px, $py)
    Start-Sleep -Milliseconds 150
}

function Get-ForcedColorsCardBoxes([Drawing.Rectangle]$Client, [string]$OutPath) {
    $textType = [System.Windows.Automation.ControlType]::Text
    $statusType = [System.Windows.Automation.ControlType]::StatusBar
    $checkBoxType = [System.Windows.Automation.ControlType]::CheckBox
    $menuItemType = [System.Windows.Automation.ControlType]::MenuItem
    $btnType = [System.Windows.Automation.ControlType]::Button
    $footerText = 'Compare selection, disabled states, and unchanged image pixels.'
    $specs = @(
        @{ Name = 'Windows forced colors'; Types = @($textType) },
        @{ Name = 'System palette'; Types = @($textType) },
        @{ Name = 'Active system palette'; Types = @($statusType, $textType) },
        @{ Name = 'Control fixtures'; Types = @($textType) },
        @{ Name = 'Filled'; Types = @($btnType) },
        @{ Name = 'Switch'; Types = @() },
        @{ Name = 'Checkbox'; Types = @($checkBoxType) },
        @{ Name = $footerText; Types = @($statusType, $textType) },
        @{ Name = 'File'; Types = @($menuItemType) }
    )
    $boxes = Wait-Observation 'forced-colors card UIA boxes' {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $nodes = @(Get-RawUiaDescendants $script:yardWindow)
        $map = [ordered]@{}
        foreach ($spec in $specs) {
            $types = $spec.Types
            $candidates = @($nodes | Where-Object {
                try {
                    $cur = $_.Current
                    $cur.Name -ceq $spec.Name -and ($types.Count -eq 0 -or $types -contains $cur.ControlType)
                } catch [System.Windows.Automation.ElementNotAvailableException] { $false }
            })
            $chosen = $candidates | Where-Object {
                try { -not $_.Current.IsOffscreen -and -not $_.Current.BoundingRectangle.IsEmpty }
                catch [System.Windows.Automation.ElementNotAvailableException] { $false }
            } | Select-Object -First 1
            if (-not $chosen) {
                $chosen = $candidates | Where-Object {
                    try { -not $_.Current.BoundingRectangle.IsEmpty }
                    catch [System.Windows.Automation.ElementNotAvailableException] { $false }
                } | Select-Object -First 1
            }
            if (-not $chosen) { return $null }
            $b = $chosen.Current.BoundingRectangle
            if ($b.IsEmpty -or $b.Width -le 0 -or $b.Height -le 0) { return $null }
            $map[$spec.Name] = @(
                [int][Math]::Round($b.Left - $Client.Left),
                [int][Math]::Round($b.Top - $Client.Top),
                [int][Math]::Round($b.Width),
                [int][Math]::Round($b.Height)
            )
        }
        return $map
    } 10
    ($boxes | ConvertTo-Json -Depth 4) | Set-Content -LiteralPath $OutPath -Encoding UTF8
    return $boxes
}

function Verify-ForcedColorsHoverRestingRow([string]$Prefix, [string]$PaletteSpec, [string]$CardPngPath, [Drawing.Rectangle]$Client, $Boxes, [double]$Scale) {
    $filled = $Boxes['Filled']
    $switch = $Boxes['Switch']
    $rowTop = [int]$filled[1] + [int]$filled[3]
    $rowBottom = [int]$switch[1]
    $rowJson = Invoke-ForcedColorsCheck find-resting-row $CardPngPath $PaletteSpec --top "$rowTop" --bottom "$rowBottom" --scale "$Scale"
    $rr = $rowJson | ConvertFrom-Json
    $hx = $Client.Left + [int]$rr.hover_point[0]
    $hy = $Client.Top + [int]$rr.hover_point[1]
    $rectArg = (@($rr.resting_rect) -join ',')

    Focus-Window $script:yardHandle
    [void][DesktopInput]::SetCursorPos($hx - 2, $hy)
    Start-Sleep -Milliseconds 60
    [void][DesktopInput]::SetCursorPos($hx, $hy)
    Start-Sleep -Milliseconds 220
    $hoverName = if ($Prefix) { "$Prefix-hover-row" } else { 'hover-row' }
    [void](Capture-ForcedColorsClient $hoverName)
    try {
        [void](Invoke-ForcedColorsCheck check-resting-row (Join-Path $caseDir "$hoverName.png") $PaletteSpec --rect $rectArg --scale "$Scale")
    } finally {
        Move-ForcedColorsPointerAway
    }
}

function Verify-ForcedColorsFileAfterClose([string]$ImageName, [string]$PaletteSpec, [double]$Scale) {
    $menuItemType = [System.Windows.Automation.ControlType]::MenuItem
    Move-ForcedColorsPointerAway
    Start-Sleep -Milliseconds 100
    Focus-Window $script:yardHandle
    $fileItem = Wait-Observation 'File menu bar item after close' {
        Find-ForcedColorsNode 'File' @($menuItemType)
    } 8
    $client = Capture-ForcedColorsClient $ImageName
    $fb = $fileItem.Current.BoundingRectangle
    if ($fb.IsEmpty -or $fb.Width -le 0 -or $fb.Height -le 0) {
        throw "Empty UIA bounds for File menu item after close"
    }
    $fx = [Math]::Max(0, [int][Math]::Round($fb.Left - $client.Left))
    $fy = [Math]::Max(0, [int][Math]::Round($fb.Top - $client.Top))
    $fw = [Math]::Min($client.Width - $fx, [int][Math]::Round($fb.Width))
    $fh = [Math]::Min($client.Height - $fy, [int][Math]::Round($fb.Height))
    $inset = [Math]::Max(4, [int][Math]::Round(4 * $Scale))
    [void](Invoke-ForcedColorsCheck check-text (Join-Path $caseDir "$ImageName.png") $PaletteSpec --label File --rect "$fx,$fy,$fw,$fh" --inset "$inset" --fg WindowText --bg Window)
}

function Verify-ForcedColorsFixedVisuals([string]$Slug) {
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    if ($scale -le 0) { $scale = 1.0 }

    Focus-Window $script:yardHandle
    Move-ForcedColorsPointerAway
    $client = Capture-ForcedColorsClient 'card'
    $boxesPath = Join-Path $caseDir 'card-boxes.json'
    $boxes = Get-ForcedColorsCardBoxes $client $boxesPath

    # 1. Hover "Resting row" and verify its background stays Window (not Highlight),
    # then move pointer away before checking the rest of the card.
    Verify-ForcedColorsHoverRestingRow '' $Slug (Join-Path $caseDir 'card.png') $client $boxes $scale

    # 2. Re-capture clean unhovered card and verify all 8 swatches + all card text labels.
    $client = Capture-ForcedColorsClient 'card'
    $boxes = Get-ForcedColorsCardBoxes $client $boxesPath
    $titleBox = $boxes['Windows forced colors']
    $statusBox = $boxes['Active system palette']
    $bandArgs = @('--scale', "$scale")
    $bTop = [Math]::Max(0, [int]$titleBox[1] + [int]$titleBox[3])
    $bBot = [Math]::Min($client.Height, [int]$statusBox[1])
    if ($bBot -gt $bTop + 20) {
        $bandArgs += @('--band-top', "$bTop", '--band-bottom', "$bBot")
    }
    [void](Invoke-ForcedColorsCheck check-swatches (Join-Path $caseDir 'card.png') $Slug @bandArgs)
    Capture-ForcedColorsFooter fixture
    [void](Invoke-ForcedColorsCheck check-card-text (Join-Path $caseDir 'card.png') $Slug --boxes $boxesPath --scale "$scale" --footer-image (Join-Path $caseDir fixture-footer.png) --footer-boxes (Join-Path $caseDir fixture-footer-boxes.json))

    # 3. Open and close the File menu, then verify "File" glyphs stay WindowText on Window.
    $menuItemType = [System.Windows.Automation.ControlType]::MenuItem
    $menuType = [System.Windows.Automation.ControlType]::Menu
    Focus-Window $script:yardHandle
    $fileItem = Wait-Observation 'File menu bar item' {
        Find-ForcedColorsNode 'File' @($menuItemType)
    } 8
    Click-Element $fileItem
    [void](Wait-Observation 'opened File popup menu' {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $m = Find-Element $script:yardWindow @{ ControlType = $menuType; IsOffscreen = $false }
        if ($m -and -not $m.Current.BoundingRectangle.IsEmpty) { return $m }
        Get-RawUiaDescendants $script:yardWindow | Where-Object {
            try {
                $_.Current.ControlType -eq $menuType -and -not $_.Current.IsOffscreen -and -not $_.Current.BoundingRectangle.IsEmpty
            } catch [System.Windows.Automation.ElementNotAvailableException] { $false }
        } | Select-Object -First 1
    } 8)
    [Windows.Forms.SendKeys]::SendWait('{ESC}')
    [void](Wait-Observation 'File menu closed' {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $open = Get-RawUiaDescendants $script:yardWindow | Where-Object {
            try { $_.Current.ControlType -eq $menuType -and -not $_.Current.IsOffscreen }
            catch [System.Windows.Automation.ElementNotAvailableException] { $false }
        } | Select-Object -First 1
        -not $open
    } 6)
    Verify-ForcedColorsFileAfterClose 'file-after-close' $Slug $scale
}

function Verify-LiveHoverAndCardText([string]$Slug, [string]$SysColorsPath) {
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    if ($scale -le 0) { $scale = 1.0 }

    Focus-Window $script:yardHandle
    Move-ForcedColorsPointerAway
    $client = Capture-ForcedColorsClient "live-$Slug-card"
    $boxesPath = Join-Path $caseDir "live-$Slug-boxes.json"
    $boxes = Get-ForcedColorsCardBoxes $client $boxesPath

    Verify-ForcedColorsHoverRestingRow "live-$Slug" $SysColorsPath (Join-Path $caseDir "live-$Slug-card.png") $client $boxes $scale

    Focus-Window $script:yardHandle
    $client = Capture-ForcedColorsClient "live-$Slug-card"
    $boxes = Get-ForcedColorsCardBoxes $client $boxesPath
    Capture-ForcedColorsFooter live
    [void](Invoke-ForcedColorsCheck check-card-text (Join-Path $caseDir "live-$Slug-card.png") $SysColorsPath --boxes $boxesPath --scale "$scale" --footer-image (Join-Path $caseDir live-footer.png) --footer-boxes (Join-Path $caseDir live-footer-boxes.json))
}

function Capture-ForcedColorsFooter([string]$Label) {
    Focus-Window $script:yardHandle
    $client = [ForcedColorsNative]::GetClientScreenRect($script:yardHandle)
    $wheelX = $client.Left + [int]($client.Width * 0.5)
    $wheelY = $client.Top + [int]($client.Height * 0.5)
    [ForcedColorsNative]::ScrollWheel($wheelX, $wheelY, -120, 5)
    Start-Sleep -Milliseconds 200
    $area = Capture-ForcedColorsClient "$Label-footer"
    $path = Join-Path $caseDir "$Label-footer-boxes.json"
    [void](Get-ForcedColorsCardBoxes $area $path)
    [ForcedColorsNative]::ScrollWheel($wheelX, $wheelY, 120, 8)
    Start-Sleep -Milliseconds 200
    Move-ForcedColorsPointerAway
}

function Verify-LiveSwatches([string]$Slug, [string]$SysColorsPath) {
    Move-ForcedColorsPointerAway
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    $statusType = [System.Windows.Automation.ControlType]::StatusBar
    $textType = [System.Windows.Automation.ControlType]::Text
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $last = $null
    do {
        Focus-Window $script:yardHandle
        $client = Capture-ForcedColorsClient "live-$Slug-card"
        $bandArgs = @('--scale', "$scale")
        try {
            $titleNode = Find-ForcedColorsNode 'Windows forced colors' @($textType)
            $statusNode = Find-ForcedColorsNode 'Active system palette' @($statusType, $textType)
            if ($titleNode -and $statusNode) {
                $tb = $titleNode.Current.BoundingRectangle
                $sb = $statusNode.Current.BoundingRectangle
                if (-not $tb.IsEmpty -and -not $sb.IsEmpty) {
                    $top = [Math]::Max(0, [int]($tb.Bottom - $client.Top))
                    $bottom = [Math]::Min($client.Height, [int]($sb.Top - $client.Top))
                    if ($bottom -gt $top + 20) {
                        $bandArgs += @('--band-top', "$top", '--band-bottom', "$bottom")
                    }
                }
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
        try {
            [void](Invoke-ForcedColorsCheck check-swatches (Join-Path $caseDir "live-$Slug-card.png") $SysColorsPath @bandArgs)
            return
        } catch {
            $last = $_
            Start-Sleep -Milliseconds 250
        }
    } while ($timer.Elapsed.TotalSeconds -lt 10)
    throw $last
}

function Verify-LiveMenuAndRow([string]$Slug, [string]$SysColorsPath) {
    $menuItemType = [System.Windows.Automation.ControlType]::MenuItem
    $menuType = [System.Windows.Automation.ControlType]::Menu
    $listItemType = [System.Windows.Automation.ControlType]::ListItem

    # 1. Open the File menu from the app menu bar, highlight an item, capture and check colors.
    Focus-Window $script:yardHandle
    $fileItem = Wait-Observation 'File menu bar item' {
        Find-ForcedColorsNode 'File' @($menuItemType)
    } 8
    Click-Element $fileItem
    $menu = Wait-Observation 'opened File popup menu' {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $m = Find-Element $script:yardWindow @{ ControlType = $menuType; IsOffscreen = $false }
        if ($m -and -not $m.Current.BoundingRectangle.IsEmpty) { return $m }
        Get-RawUiaDescendants $script:yardWindow | Where-Object {
            try {
                $_.Current.ControlType -eq $menuType -and -not $_.Current.IsOffscreen -and -not $_.Current.BoundingRectangle.IsEmpty
            } catch [System.Windows.Automation.ElementNotAvailableException] { $false }
        } | Select-Object -First 1
    } 8
    [Windows.Forms.SendKeys]::SendWait('{DOWN}')
    Start-Sleep -Milliseconds 250
    $client = Capture-ForcedColorsClient "live-$Slug-menu"
    $mb = $menu.Current.BoundingRectangle
    $rx = [Math]::Max(0, [int]($mb.Left - $client.Left))
    $ry = [Math]::Max(0, [int]($mb.Top - $client.Top))
    $rw = [Math]::Min($client.Width - $rx, [int]$mb.Width)
    $rh = [Math]::Min($client.Height - $ry, [int]$mb.Height)
    [void](Invoke-ForcedColorsCheck check-region (Join-Path $caseDir "live-$Slug-menu.png") $SysColorsPath --rect "$rx,$ry,$rw,$rh" --expect Window --expect WindowText --expect Highlight --min-pixels 6)
    [Windows.Forms.SendKeys]::SendWait('{ESC}')
    [void](Wait-Observation 'File menu closed' {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $open = Get-RawUiaDescendants $script:yardWindow | Where-Object {
            try { $_.Current.ControlType -eq $menuType -and -not $_.Current.IsOffscreen }
            catch [System.Windows.Automation.ElementNotAvailableException] { $false }
        } | Select-Object -First 1
        -not $open
    } 6)
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    if ($scale -le 0) { $scale = 1.0 }
    Verify-ForcedColorsFileAfterClose "live-$Slug-file-after-close" $SysColorsPath $scale

    # 2. Open Settings (Ctrl+,), keyboard-focus and select a page row, capture and check colors.
    Focus-Window $script:yardHandle
    [Windows.Forms.SendKeys]::SendWait('^,')
    $themeRow = Wait-Observation 'Settings Appearance page ListItem' {
        Find-ForcedColorsNode 'Appearance' @($listItemType)
    } 8
    $selection = Get-Pattern $themeRow ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    if ($selection) { $selection.Select() } else { Click-Element $themeRow }
    try { $themeRow.SetFocus() } catch {}
    Start-Sleep -Milliseconds 150
    # Move down and back up via keyboard so last_input_was_keyboard() is true and the
    # selected row draws its two-stroke focus ring in addition to Highlight fill.
    [Windows.Forms.SendKeys]::SendWait('{DOWN}')
    Start-Sleep -Milliseconds 150
    [Windows.Forms.SendKeys]::SendWait('{UP}')
    Start-Sleep -Milliseconds 150
    [Windows.Forms.SendKeys]::SendWait('{ENTER}')
    Start-Sleep -Milliseconds 250
    $themeRow = Wait-Observation 'focused Appearance page ListItem' {
        $node = Find-ForcedColorsNode 'Appearance' @($listItemType)
        if ($node -and -not $node.Current.IsOffscreen -and -not $node.Current.BoundingRectangle.IsEmpty) { $node }
    } 6
    $client = Capture-ForcedColorsClient "live-$Slug-row"
    $rb = $themeRow.Current.BoundingRectangle
    # Expand vertically/horizontally by 4px to include the outer WindowText focus stroke.
    $rx = [Math]::Max(0, [int]($rb.Left - $client.Left) - 4)
    $ry = [Math]::Max(0, [int]($rb.Top - $client.Top) - 4)
    $rw = [Math]::Min($client.Width - $rx, [int]$rb.Width + 8)
    $rh = [Math]::Min($client.Height - $ry, [int]$rb.Height + 8)
    [void](Invoke-ForcedColorsCheck check-region (Join-Path $caseDir "live-$Slug-row.png") $SysColorsPath --rect "$rx,$ry,$rw,$rh" --expect Highlight --expect WindowText --min-pixels 6)
    [Windows.Forms.SendKeys]::SendWait('^w')
    [void](Wait-Observation 'Settings closed and tour card visible' {
        -not (Find-ForcedColorsNode 'Appearance' @($listItemType))
    } 6)
    Move-ForcedColorsPointerAway
}

function Run-ForcedColorsCase([string]$Name) {
    $tourCase = $Name -replace '^forced-colors-', ''
    $homePath = Join-Path $caseDir home
    $baseSettings = '{"theme":{"mode":"dark"},"accessibility":{"high_contrast":"system"}}'

    if ($tourCase -eq 'live') {
        $easeDir = Join-Path $env:SystemRoot 'Resources\Ease of Access Themes'
        $builtIn = @(
            @{ Slug = 'aquatic';   File = (Join-Path $easeDir 'hcblack.theme') },
            @{ Slug = 'desert';    File = (Join-Path $easeDir 'hcwhite.theme') },
            @{ Slug = 'dusk';      File = (Join-Path $easeDir 'hc1.theme') },
            @{ Slug = 'night-sky'; File = (Join-Path $easeDir 'hc2.theme') }
        )
        $missing = @($builtIn | Where-Object { -not (Test-Path -LiteralPath $_.File) } | ForEach-Object { $_.File })
        if ($missing.Count -gt 0) {
            throw [DesktopInputUnavailableException]::new("Runner is missing built-in contrast theme file(s): $($missing -join ', ').")
        }

        $origHc = [ForcedColorsNative]::GetHighContrast()
        $origTheme = (Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes' -Name CurrentTheme -ErrorAction SilentlyContinue).CurrentTheme
        $existingSettingsPids = @(Get-Process -Name SystemSettings -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
        $paletteJsonFiles = [System.Collections.Generic.List[string]]::new()

        try {
            if ($origHc) {
                Disable-WindowsContrastTheme $origTheme $existingSettingsPids
            }
            [void](Invoke-ForcedColorsCheck write-settings $homePath $baseSettings)
            Start-Yard $feature.tour 'live'
            Set-ForcedColorsWindowFull
            Trace windows-forced-colors-tour-init --field case=live
            Trace a11y-preferences --field source=windows
            Read-Card initial @('Windows forced colors') -Phrase
            Wait-ForcedColorsStatus 'No active palette'
            [void](Capture-ForcedColorsClient 'live-initial')

            $prevColors = Get-SysColorsMap
            $tracePath = Join-Path $homePath 'logs\lifecycle.jsonl'
            foreach ($theme in $builtIn) {
                $expectedFromFile = Parse-ThemeColors $theme.File
                $beforeLine = @(Get-Content -LiteralPath $tracePath -ErrorAction SilentlyContinue).Count
                $actualColors = Switch-WindowsContrastTheme $theme.Slug $theme.File $expectedFromFile $prevColors $existingSettingsPids
                $sysPath = Join-Path $caseDir "live-$($theme.Slug)-syscolors.json"
                ($actualColors | ConvertTo-Json -Depth 5) | Set-Content -LiteralPath $sysPath -Encoding UTF8
                $paletteJsonFiles.Add($sysPath)

                [void](Invoke-ForcedColorsCheck wait-live-step $homePath --after $beforeLine --available true --forced-colors true)
                Wait-ForcedColorsStatus 'Active system palette'
                Verify-LiveSwatches $theme.Slug $sysPath
                Verify-LiveHoverAndCardText $theme.Slug $sysPath
                Verify-LiveMenuAndRow $theme.Slug $sysPath
                $prevColors = $actualColors
            }

            $beforeOff = @(Get-Content -LiteralPath $tracePath -ErrorAction SilentlyContinue).Count
            Disable-WindowsContrastTheme $origTheme $existingSettingsPids
            [void](Invoke-ForcedColorsCheck wait-live-step $homePath --after $beforeOff --available false --forced-colors false)
            Focus-Window $script:yardHandle
            Wait-ForcedColorsStatus 'No active palette'
            [void](Capture-ForcedColorsClient 'live-off-card')

            Stop-TestProcess $script:app
            $script:app = $null
            $extraArgs = @()
            foreach ($p in $paletteJsonFiles) { $extraArgs += @('--extra-palette', $p) }
            [void](Invoke-ForcedColorsCheck logs live $homePath --os windows @extraArgs)
        } finally {
            try {
                if ($origHc) {
                    if ($origTheme -and (Test-Path -LiteralPath $origTheme)) {
                        Start-Process -FilePath $origTheme | Out-Null
                        Start-Sleep -Milliseconds 1500
                    } else {
                        [void][ForcedColorsNative]::SetHighContrast($true, $origTheme)
                    }
                } else {
                    if ([ForcedColorsNative]::GetHighContrast()) {
                        [void][ForcedColorsNative]::SetHighContrast($false, $null)
                        Start-Sleep -Milliseconds 500
                    }
                    if ($origTheme -and (Test-Path -LiteralPath $origTheme) -and $origTheme -notlike '*Ease of Access Themes*' -and [ForcedColorsNative]::GetHighContrast()) {
                        Start-Process -FilePath $origTheme | Out-Null
                        Start-Sleep -Milliseconds 1500
                    }
                }
                Close-SpawnedSettings $existingSettingsPids
            } catch {
                Driver-Log "Original contrast theme restore warning: $_"
            }
        }
        return
    }

    # Smoke cases: fixed palettes, unavailable, and transition.
    [void](Invoke-ForcedColorsCheck write-settings $homePath $baseSettings)
    Start-Yard $feature.tour $tourCase
    Set-ForcedColorsWindowFull
    Move-ForcedColorsPointerAway
    Trace windows-forced-colors-tour-init --field "case=$tourCase"
    $caseTab = Wait-TourElement "palette case" @{Name=$tourCase; ControlType=[System.Windows.Automation.ControlType]::TabItem}
    Click-Element $caseTab
    if ($tourCase -eq 'unavailable') {
        Trace a11y-apply --field forced_colors=False --field high_contrast=True
        Trace color-snapshot --field forced_colors=False
        Read-Card initial @('Windows forced colors') -Phrase
        Wait-ForcedColorsStatus 'No active palette'
    } else {
        Trace a11y-apply --field forced_colors=True
        Trace color-snapshot --field forced_colors=True
        Read-Card initial @('Windows forced colors') -Phrase
        Wait-ForcedColorsStatus 'Active system palette'
    }

    if (@('aquatic', 'desert', 'dusk', 'night-sky', 'custom') -contains $tourCase) {
        Verify-ForcedColorsFixedVisuals $tourCase
    }

    if ($tourCase -eq 'transition') {
        $tracePath = Join-Path $homePath 'logs\lifecycle.jsonl'

        $after = @(Get-Content -LiteralPath $tracePath -ErrorAction SilentlyContinue).Count
        Invoke-ForcedColorsButton 'Second'
        [void](Invoke-ForcedColorsCheck wait-step-end $homePath --case transition --step second --after $after)
        [void](Capture-ForcedColorsClient 'step-second')

        $after = @(Get-Content -LiteralPath $tracePath -ErrorAction SilentlyContinue).Count
        Invoke-ForcedColorsButton 'Duplicate'
        [void](Invoke-ForcedColorsCheck wait-step-end $homePath --case transition --step duplicate --after $after)
        [void](Capture-ForcedColorsClient 'step-duplicate')

        $after = @(Get-Content -LiteralPath $tracePath -ErrorAction SilentlyContinue).Count
        Invoke-ForcedColorsButton 'Off'
        [void](Invoke-ForcedColorsCheck wait-step-end $homePath --case transition --step off --after $after)
        Wait-ForcedColorsStatus 'No active palette'
        [void](Capture-ForcedColorsClient 'step-off')

        $after = @(Get-Content -LiteralPath $tracePath -ErrorAction SilentlyContinue).Count
        Invoke-ForcedColorsButton 'First'
        [void](Invoke-ForcedColorsCheck wait-step-end $homePath --case transition --step first --after $after)
        Wait-ForcedColorsStatus 'Active system palette'
        [void](Capture-ForcedColorsClient 'step-first')
    }

    Capture final
    Stop-TestProcess $script:app
    $script:app = $null
    [void](Invoke-ForcedColorsCheck logs $tourCase $homePath --os windows)
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-ForcedColorsCase $Name })
}
