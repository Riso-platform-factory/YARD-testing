$autostartChecks = Join-Path $PSScriptRoot checks.py
$product = Get-Content -LiteralPath (Join-Path $results autostart-product.json) -Raw | ConvertFrom-Json
$identifier = $product.identifier
$runKey = 'Software\Microsoft\Windows\CurrentVersion\Run'
$approvedParent = 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved'
$approvedKey = "$approvedParent\Run"
$registry = [Microsoft.Win32.Registry]::CurrentUser

function Read-AutostartCard([string]$Image, [string]$Mode, [string]$Expected = '') {
    Focus-Window $script:yardHandle
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $screenArgs = @()
    if ($Expected) { $screenArgs += $Expected }
    do {
        if ($script:app.HasExited) { throw "YARD exited early with code $($script:app.ExitCode)." }
        Capture $Image $script:yardWindow
        try {
            $ErrorActionPreference = 'Continue'
            $output = & python $autostartChecks screen $tesseract (Join-Path $caseDir "$Image.png") $Mode @screenArgs 2>&1
        } finally {
            $ErrorActionPreference = 'Stop'
        }
        if ($LASTEXITCODE -eq 0) { return $output }
        Start-Sleep -Milliseconds 200
    } while ($timer.Elapsed.TotalSeconds -lt 10)
    throw ($output -join ' ')
}

function Confirm-AutostartCard([string]$Step, [string]$Status) {
    Read-AutostartCard $Step status $Status
    Driver-Log "Card $($Step): $Status"
}

function Click-AutostartCard([string]$Step, [string]$Label) {
    $point = Read-AutostartCard "$Step-button" button $Label
    if ($point -notmatch '^(\d+) (\d+)$') { throw "No unique screen location for $Label." }
    $x = [int]$Matches[1]
    $y = [int]$Matches[2]
    $area = $script:yardWindow.Current.BoundingRectangle
    $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
    $origin = ([Drawing.Rectangle]::Intersect([System.Windows.Forms.SystemInformation]::VirtualScreen, $pixels)).Location
    [DesktopInput]::ClickWithSendInput(($origin.X + $x), ($origin.Y + $y))
    Driver-Log "Clicked '$Label'."
}

function Confirm-AutostartUpdated([bool]$Enabled, [string]$Status, [int]$Minimum = 1) {
    Trace autostart-set --field extension=autostart_tour --field "enabled=$Enabled" --message updated --event-field "status=$Status" --minimum $Minimum
}

function Invoke-AutostartChange([string]$Step, [string]$Label, [string]$Status, [int]$Minimum = 1) {
    Click-AutostartCard $Step $Label
    Confirm-AutostartUpdated ($Label -eq 'Enable') $Status $Minimum
    Confirm-AutostartCard $Step $Status
}

function Test-AutostartValue([string]$Path) {
    $key = $registry.OpenSubKey($Path)
    if (-not $key) { return $false }
    try { return $key.GetValueNames() -contains $identifier }
    finally { $key.Dispose() }
}

function Confirm-RunValue([string]$Expected = '') {
    if (-not $Expected) {
        if (Test-AutostartValue $runKey) { throw 'The product Run value still exists.' }
        Driver-Log 'The product Run value is absent.'
        return
    }
    try {
        $ErrorActionPreference = 'Continue'
        $output = & reg.exe query "HKCU\$runKey" /v $identifier 2>&1
    } finally {
        $ErrorActionPreference = 'Stop'
    }
    if ($LASTEXITCODE -ne 0) { throw "reg query failed for the product Run value: $($output -join ' ')" }
    $pattern = '^\s*' + [regex]::Escape($identifier) + '\s+REG_SZ\s+(.*)$'
    foreach ($line in $output) {
        if ($line -match $pattern -and $Matches[1] -ceq $Expected) {
            Driver-Log 'reg query confirmed the expected quoted executable.'
            return
        }
    }
    throw 'The Run value does not match the expected quoted executable.'
}

function Confirm-ApprovalBytes($Key, [byte[]]$Expected) {
    if ($Key.GetValueKind($identifier) -ne [Microsoft.Win32.RegistryValueKind]::Binary -or
        [BitConverter]::ToString($Key.GetValue($identifier)) -cne [BitConverter]::ToString($Expected)) {
        throw 'The product StartupApproved value differs from the fixture bytes.'
    }
    Driver-Log "StartupApproved bytes: $([BitConverter]::ToString($Expected))."
}

function Open-ApprovalFixture($CreatedKeys) {
    foreach ($path in @($approvedParent, $approvedKey)) {
        $key = $registry.OpenSubKey($path, $true)
        if (-not $key) {
            $key = $registry.CreateSubKey($path)
            $CreatedKeys.Add($path)
        }
        if ($path -eq $approvedKey) { return $key }
        $key.Dispose()
    }
}

function Remove-EmptyApprovalFixtureKeys($CreatedKeys) {
    for ($index = $CreatedKeys.Count - 1; $index -ge 0; $index--) {
        $path = $CreatedKeys[$index]
        $key = $registry.OpenSubKey($path)
        if (-not $key) { continue }
        try { $empty = ($key.ValueCount -eq 0 -and $key.SubKeyCount -eq 0) }
        finally { $key.Dispose() }
        if ($empty) { $registry.DeleteSubKey($path, $false) }
    }
}

function Stop-AutostartNormally {
    Focus-Window $script:yardHandle
    [System.Windows.Forms.SendKeys]::SendWait('^q')
    Trace app-quit --message quitting
    if (-not $script:app.WaitForExit(15000)) { throw 'YARD did not exit after Ctrl+Q.' }
    if ($script:app.ExitCode -ne 0) { throw "YARD exited with code $($script:app.ExitCode) after Ctrl+Q." }
    Driver-Log 'YARD exited successfully after Ctrl+Q.'
}

function Remove-AutostartValue([string]$Path) {
    $key = $registry.OpenSubKey($Path, $true)
    if ($key) {
        try { $key.DeleteValue($identifier, $false) }
        finally { $key.Dispose() }
    }
}

function Invoke-AutostartCase([string]$Name) {
    $approval = $null
    $approvalWritten = $false
    $createdApprovalKeys = [System.Collections.Generic.List[string]]::new()
    try {
        Confirm-RunValue
        Start-Yard $feature.tour '1'
        $executable = $script:app.MainModule.FileName
        $privatePaths = @($executable, $env:USERPROFILE, $HOME, $env:YARD_HOME)
        if ($Name -eq 'path-mismatch') {
            $oldExecutable = 'C:\old\yard.exe'
            $privatePaths += $oldExecutable
        }
        [IO.File]::WriteAllLines((Join-Path $caseDir privacy-paths.txt), [string[]]$privatePaths)
        $command = '"' + $executable + '"'
        Trace autostart-status --field extension=autostart_tour --message checked --event-field status=Disabled
        Read-AutostartCard buttons card
        Confirm-AutostartCard initial Disabled
        Confirm-RunValue

        switch ($Name) {
            'enable-disable' {
                Invoke-AutostartChange enable Enable Enabled
                Confirm-RunValue $command
                Invoke-AutostartChange enable-again Enable Enabled 2
                Confirm-RunValue $command
                Invoke-AutostartChange disable Disable Disabled
                Confirm-RunValue
                Invoke-AutostartChange disable-again Disable Disabled 2
                Confirm-RunValue
                Stop-AutostartNormally
            }
            'startup-approved' {
                $approval = Open-ApprovalFixture $createdApprovalKeys
                if ($approval.GetValueNames() -contains $identifier) {
                    throw [DesktopInputUnavailableException]::new('The product already has a StartupApproved value.')
                }
                $bytes = [byte[]]::new(12)
                $bytes[0] = 3
                $approval.SetValue($identifier, $bytes, [Microsoft.Win32.RegistryValueKind]::Binary)
                $approvalWritten = $true
                Click-AutostartCard refuse Enable
                $reason = 'reason=launch at login needs the user''s approval in the system settings'
                Trace autostart-set --field extension=autostart_tour --field enabled=True --message refused --level INFO --event-field $reason
                Confirm-AutostartCard refuse NeedsApproval
                Confirm-RunValue $command
                Confirm-ApprovalBytes $approval $bytes

                Click-AutostartCard refresh-disabled Refresh
                Trace autostart-status --field extension=autostart_tour --message checked --event-field status=NeedsApproval
                Confirm-AutostartCard refresh-disabled NeedsApproval
                $bytes[0] = 2
                $approval.SetValue($identifier, $bytes, [Microsoft.Win32.RegistryValueKind]::Binary)
                Click-AutostartCard refresh-enabled Refresh
                Trace autostart-status --field extension=autostart_tour --message checked --event-field status=Enabled
                Confirm-AutostartCard refresh-enabled Enabled
                Invoke-AutostartChange disable Disable Disabled
                Confirm-RunValue
                Confirm-ApprovalBytes $approval $bytes
                $approval.DeleteValue($identifier, $true)
                $approvalWritten = $false
                Stop-AutostartNormally
            }
            'path-mismatch' {
                Invoke-AutostartChange enable Enable Enabled
                Confirm-RunValue $command
                # reg.exe needs literal quotes in the REG_SZ data on Windows PowerShell 5.1.
                $data = '\"' + $oldExecutable + '\"'
                $write = Start-Process reg.exe -ArgumentList @('add', "HKCU\$runKey", '/v', $identifier,
                    '/t', 'REG_SZ', '/d', $data, '/f') -NoNewWindow -Wait -PassThru
                if ($write.ExitCode -ne 0) { throw "reg add failed with code $($write.ExitCode)." }
                $oldCommand = '"' + $oldExecutable + '"'
                Confirm-RunValue $oldCommand
                Click-AutostartCard refresh Refresh
                Trace autostart-status --field extension=autostart_tour --message checked --event-field status=PathMismatch
                Confirm-AutostartCard refresh PathMismatch
                Confirm-RunValue $oldCommand
                Invoke-AutostartChange repair Enable Enabled 2
                Confirm-RunValue $command
                Stop-AutostartNormally
                Confirm-RunValue $command
            }
            'quit-cleanup' {
                Invoke-AutostartChange enable Enable Enabled
                Confirm-RunValue $command
                Stop-AutostartNormally
                Confirm-RunValue
                Confirm-AutostartUpdated $false Disabled
            }
        }
    } finally {
        try {
            if ($script:app) {
                try { Stop-TestProcess $script:app; $script:app = $null }
                finally { Remove-AutostartValue $runKey }
            }
        } finally {
            try {
                if ($approval) {
                    try { if ($approvalWritten) { $approval.DeleteValue($identifier, $false) } }
                    finally { $approval.Dispose() }
                }
            } finally {
                Remove-EmptyApprovalFixtureKeys $createdApprovalKeys
            }
        }
    }
}

function Run-FeatureCase([string]$Name) {
    if ($Name -eq 'privacy-and-errors') { return }
    if ((Test-AutostartValue $runKey) -or (Test-AutostartValue $approvedKey)) {
        Write-Result (Join-Path $results $Name) BLOCKED 'The product already has a Run or StartupApproved value.'
        return
    }
    [void](Run-Case $Name { Invoke-AutostartCase $Name })
}
