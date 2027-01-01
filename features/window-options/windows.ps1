. (Join-Path $PSScriptRoot "../../scripts/tour-case.ps1")

$originalWindowCase = ${function:Run-FeatureCase}
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class SessionResize {
 [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h,int x,int y,int w,int hgt,bool repaint);
 [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int height, uint flags);
 [StructLayout(LayoutKind.Sequential)]
 struct WindowPlacement {
    public int length, flags, showCmd, minX, minY, maxX, maxY, left, top, right, bottom;
 }
 [DllImport("user32.dll", SetLastError=true)]
 static extern bool GetWindowPlacement(IntPtr h, ref WindowPlacement placement);
 public static int[] RestoreBounds(IntPtr h) {
    var p = new WindowPlacement { length = Marshal.SizeOf(typeof(WindowPlacement)) };
    if (!GetWindowPlacement(h, ref p)) throw new System.ComponentModel.Win32Exception();
    return new int[] { p.left, p.top, p.right, p.bottom };
 }
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr window, StringBuilder name, int size);
 [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
 public static string DescribeForeground(IntPtr window) {
    var name = new StringBuilder(256);
    GetClassName(window, name, name.Capacity);
    uint owner;
    GetWindowThreadProcessId(window, out owner);
    string process = "<none>";
    if (owner != 0) {
        try {
            using (var live = System.Diagnostics.Process.GetProcessById((int)owner)) { process = live.ProcessName; }
        } catch (ArgumentException) { process = "<exited>"; }
          catch (InvalidOperationException) { process = "<exited>"; }
          catch (System.ComponentModel.Win32Exception) { process = "<unavailable>"; }
    }
    return String.Format("HWND={0} class={1} process={2}", window, name.Length == 0 ? "<none>" : name.ToString(), process);
 }
}
'@
function Test-SessionBounds([string]$Phase) {
    $ErrorActionPreference = 'Continue'
    $output = & python (Join-Path $PSScriptRoot checks.py) $Phase (Join-Path $caseDir home) (Join-Path $caseDir session-expected.json) 2>&1
    if ($LASTEXITCODE -ne 0) { return $false }
    Driver-Log ($output -join ' ')
    return $true
}
function Get-PlacementRect([int[]]$Rect) {
    if ($Rect.Count -ne 4) { throw 'Could not read window rectangle.' }
    return @($Rect[0], $Rect[1], ($Rect[2] - $Rect[0]), ($Rect[3] - $Rect[1]))
}

function Save-PlacementObservation([string]$Phase) {
    $handle = $script:yardHandle
    $state = if ([DesktopInput]::IsZoomed($handle)) { 'maximized' } else { 'windowed' }
    $native = @{
        state = $state
        scale = [DesktopInput]::GetDpiForWindow($handle) / 96.0
        outer = Get-PlacementRect ([DesktopInput]::GetWindowBounds($handle))
        client = Get-PlacementRect ([DesktopInput]::GetClientBounds($handle))
        restore = Get-PlacementRect ([SessionResize]::RestoreBounds($handle))
    }
    $json = $native | ConvertTo-Json -Compress
    # PowerShell 5.1 turns redirected stderr into error records. Collect the
    # complete traceback before deciding whether to fail this observation.
    $ErrorActionPreference = 'Continue'
    $output = $json | & python (Join-Path $PSScriptRoot checks.py) observe $caseDir $Phase windows 2>&1
    $exitCode = $LASTEXITCODE
    if ($output) { Driver-Log ($output -join [Environment]::NewLine) }
    if ($exitCode -ne 0) { throw "Failed to record native bounds for $Phase (exit $exitCode). Input $json" }
}

function Quit-WindowSession {
    [System.Windows.Forms.SendKeys]::SendWait('^q')
    Trace app-quit
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) { throw 'Normal Quit failed.' }
    $script:app.Dispose()
    $script:app = $null
}

function Test-WindowRestarts([string]$Name) {
    New-Item -ItemType Directory -Path (Join-Path $caseDir home) | Out-Null
    foreach ($phase in 'A','B','C') {
        Start-Yard $feature.tour sizes -PreserveBounds
        Trace window-options-tour-init
        $handle = $script:yardHandle
        if ($phase -eq 'A') {
            $after = @(Get-Content (Join-Path $caseDir home/logs/lifecycle.jsonl)).Count
            if (-not [SessionResize]::SetWindowPos($handle,[IntPtr]::Zero,80,64,860,560,4)) {
                throw 'Initial SetWindowPos failed.'
            }
            Trace window-bounds-save --field state=windowed --message saved --after-line $after
            if ($Name -eq 'window-restart-maximized') {
                Save-PlacementObservation before_maximize
                [void][DesktopInput]::ShowWindow($handle, 3) # SW_MAXIMIZE
            }
        }
        Start-Sleep -Seconds 1
        Save-PlacementObservation $phase
        if ([DesktopInput]::GetForegroundWindow() -ne $handle) { throw 'Lost foreground before Quit.' }
        Quit-WindowSession
        $prevErrorAction = $ErrorActionPreference
        try {
            $ErrorActionPreference = 'Continue'
            $output = & python (Join-Path $PSScriptRoot checks.py) quit $caseDir $phase windows 2>&1
            $exitCode = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prevErrorAction
        }
        if ($exitCode -ne 0) { throw ($output -join ' ') }
        if ($output) { Driver-Log ($output -join ' ') }
    }
}

function Get-NativeSnapshotJson([IntPtr]$Handle) {
    $state = if ([DesktopInput]::IsZoomed($Handle)) { 'maximized' } else { 'windowed' }
    return (@{
        state = $state
        scale = [DesktopInput]::GetDpiForWindow($Handle) / 96.0
        outer = Get-PlacementRect ([DesktopInput]::GetWindowBounds($Handle))
        client = Get-PlacementRect ([DesktopInput]::GetClientBounds($Handle))
        restore = Get-PlacementRect ([SessionResize]::RestoreBounds($Handle))
    } | ConvertTo-Json -Compress)
}

function Test-WindowNewInheritsActive {
    $homePath = Join-Path $caseDir home
    foreach ($mode in 'resized','maximized') {
        if ($mode -eq 'maximized' -and (Test-Path -LiteralPath $homePath)) {
            Move-Item -LiteralPath $homePath -Destination (Join-Path $caseDir resized-home)
        }
        New-Item -ItemType Directory -Path $homePath -Force | Out-Null
        Start-Yard $feature.tour sizes -PreserveBounds
        Trace window-options-tour-init
        $first = $script:yardHandle
        $firstClass = [DesktopInput]::GetWindowClassName($first)
        Focus-Window $first
        if ($mode -eq 'resized') {
            if (-not [SessionResize]::MoveWindow($first, 60, 50, 920, 620, $true)) { throw 'First resize failed.' }
            Trace session-save --field windows=1
            Start-Sleep -Milliseconds 500
        } else {
            $after = @(Get-Content (Join-Path $homePath logs/lifecycle.jsonl)).Count
            if (-not [SessionResize]::SetWindowPos($first, [IntPtr]::Zero, 80, 64, 860, 560, 4)) {
                throw 'Initial SetWindowPos failed.'
            }
            Trace window-bounds-save --field state=windowed --message saved --after-line $after
            Start-Sleep -Milliseconds 500
            [void][DesktopInput]::ShowWindow($first, 3) # SW_MAXIMIZE
            Start-Sleep -Seconds 1
        }
        $firstJson = Get-NativeSnapshotJson $first
        $after = @(Get-Content (Join-Path $homePath logs/lifecycle.jsonl)).Count
        [System.Windows.Forms.SendKeys]::SendWait('^+n')
        $second = Wait-Observation 'second YARD top-level window' {
            @([DesktopInput]::TopLevelWindowsOfClass($script:app.Id, $firstClass) | Where-Object { $_ -ne $first }) | Select-Object -First 1
        }
        Focus-Window $second
        if ($mode -eq 'maximized') {
            [void](Wait-Observation 'new window maximized' { [DesktopInput]::IsZoomed($second) } 6)
        } else {
            Start-Sleep -Milliseconds 500
        }
        $secondJson = Get-NativeSnapshotJson $second
        $expectedState = if ($mode -eq 'resized') { 'windowed' } else { 'maximized' }
        # Pass JSON through files so Windows PowerShell 5.1 preserves embedded quotes.
        $firstPath = Join-Path $caseDir "inherits-active-$mode-first.json"
        $secondPath = Join-Path $caseDir "inherits-active-$mode-second.json"
        $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
        [System.IO.File]::WriteAllText($firstPath, $firstJson, $utf8NoBom)
        [System.IO.File]::WriteAllText($secondPath, $secondJson, $utf8NoBom)
        $prevErrorAction = $ErrorActionPreference
        try {
            $ErrorActionPreference = 'Continue'
            $output = & python (Join-Path $PSScriptRoot checks.py) inherits-active $homePath $expectedState $firstPath $secondPath $after windows 2>&1
            $exitCode = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prevErrorAction
        }
        if ($exitCode -ne 0) { throw ($output -join ' ') }
        if ($output) { Driver-Log ($output -join ' ') }
        Quit-WindowSession
    }
}

function Confirm-SessionForeground([IntPtr]$Second, [string]$Stage) {
    if ([SessionResize]::GetForegroundWindow() -ne $Second) {
        try { Focus-Window $Second }
        catch {
            $actual = [SessionResize]::GetForegroundWindow()
            throw "Cannot focus second window before ${Stage}: $([SessionResize]::DescribeForeground($actual)); $($_.Exception.Message)"
        }
    }
    $actual = [SessionResize]::GetForegroundWindow()
    if ($actual -ne $Second) {
        throw "Second window is not foreground before ${Stage}: $([SessionResize]::DescribeForeground($actual))"
    }
    Driver-Log "Foreground before ${Stage}: $([SessionResize]::DescribeForeground($actual))"
}
function Run-FeatureCase([string]$Name) {
    if ($Name -like 'window-restart-*') {
        [void](Run-Case $Name { Test-WindowRestarts $Name })
        return
    }
    if ($Name -eq 'window-new-inherits-active') {
        [void](Run-Case $Name { Test-WindowNewInheritsActive })
        return
    }
    if ($Name -ne 'window-session-active-bounds') { & $originalWindowCase $Name; return }
    [void](Run-Case $Name {
        Start-Yard $feature.tour sizes
        $first = $script:yardHandle
        $firstClass = [DesktopInput]::GetWindowClassName($first)
        if ($firstClass -cne 'Zed::Window') {
            throw "Expected first YARD window class Zed::Window, got '$firstClass': $([SessionResize]::DescribeForeground($first))"
        }
        Focus-Window $first
        if (-not [SessionResize]::MoveWindow($first,30,40,1000,700,$true)) { throw 'First resize failed.' }
        Trace session-save --field windows=1
        Start-Sleep -Milliseconds 500
        [System.Windows.Forms.SendKeys]::SendWait('^+n')
        $second = Wait-Observation 'second YARD top-level window' {
            @([DesktopInput]::TopLevelWindowsOfClass($script:app.Id, $firstClass) | Where-Object { $_ -ne $first }) | Select-Object -First 1
        }
        Focus-Window $second
        $null = Wait-Observation 'baseline session' { Test-SessionBounds baseline }
        Confirm-SessionForeground $second 'inactive resize'
        if (-not [SessionResize]::MoveWindow($first,30,40,780,560,$true)) { throw 'Inactive resize failed.' }
        $foreground = [SessionResize]::GetForegroundWindow()
        if ($foreground -eq $first) {
            throw "Inactive resize activated the first window: $([SessionResize]::DescribeForeground($foreground))"
        }
        if ($foreground -ne $second) {
            Driver-Log "Foreground moved away during inactive resize: $([SessionResize]::DescribeForeground($foreground))"
            $foreground = [SessionResize]::GetForegroundWindow()
            if ($foreground -eq $first) {
                throw "Inactive resize activated the first window on re-check: $([SessionResize]::DescribeForeground($foreground))"
            }
            Driver-Log "First window remains inactive: foreground $([SessionResize]::DescribeForeground($foreground))"
        }
        Start-Sleep -Seconds 1
        if (-not (Test-SessionBounds inactive)) { throw 'Inactive resize was saved.' }
        Capture session-inactive-crop ([System.Windows.Automation.AutomationElement]::FromHandle($first))
        Confirm-SessionForeground $second 'active resize'
        if (-not [SessionResize]::MoveWindow($second,100,80,1040,740,$true)) { throw 'Active resize failed.' }
        $null = Wait-Observation 'active resize saved' { Test-SessionBounds active }
        Confirm-SessionForeground $second 'normal Quit'
        Quit-WindowSession
        if (-not (Test-SessionBounds final)) { throw 'Quit changed session bounds.' }
    })
}
