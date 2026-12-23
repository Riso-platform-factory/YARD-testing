. (Join-Path $PSScriptRoot "../../scripts/tour-case.ps1")

$originalWindowCase = ${function:Run-FeatureCase}
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class SessionResize {
 [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h,int x,int y,int w,int hgt,bool repaint);
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
'@
function Test-SessionBounds([string]$Phase) {
    $ErrorActionPreference = 'Continue'
    $output = & python (Join-Path $PSScriptRoot checks.py) $Phase (Join-Path $caseDir home) (Join-Path $caseDir session-expected.json) 2>&1
    if ($LASTEXITCODE -ne 0) { return $false }
    Driver-Log ($output -join ' ')
    return $true
}
function Run-FeatureCase([string]$Name) {
    if ($Name -ne 'window-session-active-bounds') { & $originalWindowCase $Name; return }
    [void](Run-Case $Name {
        Start-Yard $feature.tour sizes
        $first = $script:yardHandle
        Focus-Window $first
        if (-not [SessionResize]::MoveWindow($first,30,40,1000,700,$true)) { throw 'First resize failed.' }
        Trace session-save --field windows=1
        Start-Sleep -Milliseconds 500
        [System.Windows.Forms.SendKeys]::SendWait('^+n')
        $second = Wait-Observation 'second YARD top-level window' {
            @([DesktopInput]::TopLevelWindows($script:app.Id) | Where-Object { $_ -ne $first }) | Select-Object -First 1
        }
        Focus-Window $second
        $null = Wait-Observation 'baseline session' { Test-SessionBounds baseline }
        if (-not [SessionResize]::MoveWindow($first,30,40,780,560,$true)) { throw 'Inactive resize failed.' }
        if ([SessionResize]::GetForegroundWindow() -ne $second) { throw 'Resize activated the inactive window.' }
        Start-Sleep -Seconds 1
        if (-not (Test-SessionBounds inactive)) { throw 'Inactive resize was saved.' }
        Capture session-inactive-crop ([System.Windows.Automation.AutomationElement]::FromHandle($first))
        if (-not [SessionResize]::MoveWindow($second,100,80,1040,740,$true)) { throw 'Active resize failed.' }
        $null = Wait-Observation 'active resize saved' { Test-SessionBounds active }
        [System.Windows.Forms.SendKeys]::SendWait('^q')
        Trace app-quit
        if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) { throw 'Normal Quit failed.' }
        if (-not (Test-SessionBounds final)) { throw 'Quit changed session bounds.' }
        $script:app.Dispose(); $script:app = $null
    })
}
