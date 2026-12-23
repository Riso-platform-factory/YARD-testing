. (Join-Path $PSScriptRoot "../../scripts/tour-case.ps1")

$originalWindowCase = ${function:Run-FeatureCase}
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class SessionResize {
 [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h,int x,int y,int w,int hgt,bool repaint);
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
        [System.Windows.Forms.SendKeys]::SendWait('^q')
        Trace app-quit
        if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) { throw 'Normal Quit failed.' }
        if (-not (Test-SessionBounds final)) { throw 'Quit changed session bounds.' }
        $script:app.Dispose(); $script:app = $null
    })
}
