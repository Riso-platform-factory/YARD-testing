$externalChecks = Join-Path $PSScriptRoot checks.py
$externalCases = Get-Content -Raw (Join-Path $PSScriptRoot cases.json) | ConvertFrom-Json

function Initialize-ExternalOpen {
    if ('ExternalOpenDesktop' -as [type]) { return }
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class ExternalOpenDesktop {
    [DllImport("shlwapi.dll", CharSet = CharSet.Unicode)]
    static extern int AssocQueryString(uint flags, uint field, string association,
        string extra, StringBuilder value, ref uint length);
    [DllImport("user32.dll")]
    static extern void mouse_event(uint flags, uint x, uint y, int data, UIntPtr extra);
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    static extern IntPtr CommandLineToArgvW(string command, out int count);
    [DllImport("kernel32.dll")]
    static extern IntPtr LocalFree(IntPtr memory);

    public static string Association(string name, uint field, bool protocol) {
        uint length = 0;
        uint flags = protocol ? 0x1000u : 0u; // ASSOCF_IS_PROTOCOL
        AssocQueryString(flags, field, name, null, null, ref length);
        if (length == 0) return null;
        var value = new StringBuilder((int)length);
        return AssocQueryString(flags, field, name, null, value, ref length) == 0
            ? value.ToString() : null;
    }

    public static void ScrollDown() {
        mouse_event(0x0800, 0, 0, -120, UIntPtr.Zero);
    }

    public static string[] Arguments(string command) {
        int count;
        IntPtr argv = CommandLineToArgvW(command, out count);
        if (argv == IntPtr.Zero) throw new System.ComponentModel.Win32Exception();
        try {
            var arguments = new string[count];
            for (int i = 0; i < count; i++)
                arguments[i] = Marshal.PtrToStringUni(Marshal.ReadIntPtr(argv, i * IntPtr.Size));
            return arguments;
        } finally { LocalFree(argv); }
    }
}
'@
}

function Invoke-ExternalCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $externalChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    return $output
}

function Read-ExternalCard([string]$Image, [string]$Label, [string]$Expected) {
    Capture $Image $script:yardWindow
    $arguments = @('screen', $tesseract, (Join-Path $caseDir "$Image.png"), $Label)
    if ($Expected) { $arguments += $Expected }
    Invoke-ExternalCheck @arguments
}

function Find-ExternalButton([string]$Image, [string]$Label) {
    Focus-Window $script:yardHandle
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    if ($scale -le 0) { $scale = 1.0 }
    for ($attempt = 0; $attempt -lt 24; $attempt++) {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $bounds = $script:yardWindow.Current.BoundingRectangle
        $pixels = [Drawing.Rectangle]::FromLTRB([int]$bounds.Left, [int]$bounds.Top, [int]$bounds.Right, [int]$bounds.Bottom)
        $visible = [Drawing.Rectangle]::Intersect([System.Windows.Forms.SystemInformation]::VirtualScreen, $pixels)
        try { $point = Read-ExternalCard $Image $Label }
        catch {
            $wheelX = $visible.X + [Math]::Min([int](65 * $scale), [Math]::Max(8, [int]($visible.Width / 2)))
            $wheelY = $visible.Y + [Math]::Min([int](200 * $scale), [Math]::Max(8, [int]($visible.Height / 2)))
            [void][DesktopInput]::SetCursorPos($wheelX, $wheelY)
            [ExternalOpenDesktop]::ScrollDown()
            Start-Sleep -Milliseconds 180
            continue
        }
        $x, $y = $point -split ' '
        $clickX = $visible.X + [int]$x
        $clickY = $visible.Y + [int]$y
        [void](Assert-PointInWindowAndWorkArea $clickX $clickY $script:yardHandle $Label)
        return @($clickX, $clickY)
    }
    throw "Could not find visible button $Label"
}

function Get-ExternalExplorer($Shell) {
    foreach ($window in $Shell.Windows()) {
        try {
            if ([IO.Path]::GetFileName($window.FullName) -ine 'explorer.exe') { continue }
            $location = $window.Document.Folder.Self.Path
            if (-not $location) { continue }
            $handle = [IntPtr][long]$window.HWND
            $element = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
            [pscustomobject]@{
                Handle = $handle
                Title = $element.Current.Name
                Location = $location
                Selected = @($window.Document.SelectedItems() | ForEach-Object { $_.Path })
            }
        } catch [Runtime.InteropServices.COMException], [System.Windows.Automation.ElementNotAvailableException] {
            # Explorer can replace a tab or close a window during enumeration.
        }
    }
}

function Get-ExternalStarts([string]$Subscription) {
    foreach ($event in @(Get-Event -SourceIdentifier $Subscription -ErrorAction SilentlyContinue)) {
        $event.SourceEventArgs.NewEvent
    }
}

function Get-ExternalHandlerWindow([int]$ProcessId, $Row, [string]$Target) {
    foreach ($handle in [DesktopInput]::TopLevelWindows($ProcessId)) {
        try {
            $window = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
            $title = $window.Current.Name
            if ($Row.kind -eq 'open' -and $title -match '\bsample(?:\.txt)?\b') {
                return $window
            }
            if ($Row.scheme -eq 'https') {
                $edits = @(Find-Elements $window $descendants @{ ControlType = $editType }) |
                    Where-Object { $_.Current.Name -match 'address|search' -and -not $_.Current.IsOffscreen }
                foreach ($edit in $edits) {
                    $value = Get-Pattern $edit ([System.Windows.Automation.ValuePattern]::Pattern)
                    if ($value -and $value.Current.Value -in @($Target, 'example.com', 'example.com/')) {
                        return $window
                    }
                }
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
}

function Get-ExternalHandlerNames {
    @(
        [ExternalOpenDesktop]::Association('https', 2, $true)
        [ExternalOpenDesktop]::Association('mailto', 2, $true)
        [ExternalOpenDesktop]::Association('.txt', 2, $false)
    ) | Where-Object { $_ } | ForEach-Object { [IO.Path]::GetFileName($_) }
}

function Get-ExternalHandlerWindows([string[]]$Names) {
    if (-not $Names.Count) { return }
    $processNames = @($Names | ForEach-Object { [IO.Path]::GetFileNameWithoutExtension($_) })
    foreach ($process in @(Get-Process -Name $processNames -ErrorAction SilentlyContinue)) {
        if ($process.SessionId -ne $session) { continue }
        foreach ($handle in [DesktopInput]::TopLevelWindows($process.Id)) {
            try {
                $window = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
                [pscustomobject]@{ Handle = $handle; Title = $window.Current.Name }
            } catch [System.Windows.Automation.ElementNotAvailableException] {}
        }
    }
}

function Observe-ExternalHandler($Row, [string]$Target, [string]$Handler, [string]$Subscription, [int[]]$Before) {
    $name = [IO.Path]::GetFileNameWithoutExtension($Handler)
    $observation = Wait-Observation "$name receiving $Target" {
        $started = @(Get-ExternalStarts $Subscription | Where-Object {
            $_.ProcessName -ieq "$name.exe"
        })
        foreach ($process in @(Get-Process -Name $name -ErrorAction SilentlyContinue)) {
            if ($process.SessionId -ne $session) { continue }
            $window = Get-ExternalHandlerWindow $process.Id $Row $Target
            $command = Get-CimInstance Win32_Process -Filter "ProcessId=$($process.Id)"
            $newProcess = $process.Id -notin $Before -and $started.ProcessID -contains $process.Id
            $targetInCommand = $newProcess -and $command.CommandLine -and
                ([ExternalOpenDesktop]::Arguments($command.CommandLine) -contains $Target)
            if ($targetInCommand -or ($window -and ($newProcess -or $started.Count))) {
                return [pscustomobject]@{
                    ProcessId = $process.Id
                    Starts = $started
                    Command = $(if ($targetInCommand) { $command.CommandLine })
                    Window = $window
                }
            }
        }
    } 30
    foreach ($start in $observation.Starts) {
        Driver-Log "Windows process start: $($start.ProcessName) PID $($start.ProcessID), parent $($start.ParentProcessID)."
    }
    if ($observation.Command) { Driver-Log "Handler command line: $($observation.Command)" }
    if ($observation.Window) {
        Driver-Log "Handler window: $($observation.Window.Current.Name) (PID $($observation.ProcessId))."
        Focus-Window ([IntPtr]$observation.Window.Current.NativeWindowHandle)
    }
    Capture "$number-handler"
}

function Invoke-ExternalOpenCase([string]$Name) {
    Initialize-ExternalOpen
    $rows = $externalCases.$Name
    $handler = $null
    $first = $rows[0]
    if ($first.kind -eq 'url' -and $first.result -eq 'opened') {
        $association = [ExternalOpenDesktop]::Association($first.scheme, 20, $true) # ASSOCSTR_PROGID
        $handler = [ExternalOpenDesktop]::Association($first.scheme, 2, $true) # ASSOCSTR_EXECUTABLE
        Driver-Log "$($first.scheme) effective association: ProgID '$association', executable '$handler'."
        if ($first.scheme -eq 'mailto' -and -not ($association -or $handler)) {
            throw [DesktopInputUnavailableException]::new('No mailto handler is registered on this runner.')
        }
        if (-not $handler) { throw "Cannot resolve executable for the registered $($first.scheme) handler" }
    } elseif ($Name -eq 'open-file') {
        $handler = [ExternalOpenDesktop]::Association('.txt', 2, $false)
        if (-not $handler) { throw 'Cannot resolve executable for the .txt handler' }
        Driver-Log "Effective .txt handler: $handler"
    }

    $session = (Get-Process -Id $PID).SessionId
    $shell = New-Object -ComObject Shell.Application
    $subscription = "YardExternalOpen-$([guid]::NewGuid())"
    $number = 0
    try {
        Start-Yard $feature.tour '1'
        Trace external-open-tour-init --message 'placed the external open tour card' --level DEBUG
        # Rust uses the Windows temporary directory. Look for the fixture made by this PID.
        $samples = @(Get-ChildItem -LiteralPath ([IO.Path]::GetTempPath()) -Directory -Filter "yard-external-open-tour-$($script:app.Id)-*" |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1)
        if (-not $samples -or -not (Test-Path -LiteralPath (Join-Path $samples[0].FullName 'sample.txt'))) {
            throw 'Could not locate the samples made by YARD'
        }
        $samples = $samples[0].FullName
        $linkCreated = 'true'
        if ($Name -eq 'refused-paths') {
            $linkCreated = Invoke-ExternalCheck link $env:YARD_HOME
            Driver-Log "Tour link_created=$linkCreated."
        }
        Register-WmiEvent -Query "SELECT * FROM Win32_ProcessStartTrace WHERE SessionID = $session" -SourceIdentifier $subscription | Out-Null
        $before = @(Get-Process | Where-Object SessionId -eq $session | ForEach-Object Id)
        $explorerBefore = @(Get-ExternalExplorer $shell | ForEach-Object { "$($_.Handle)|$($_.Location)" })
        $refused = $Name -like 'refused-*'
        if ($refused) {
            $handlerNames = @(Get-ExternalHandlerNames)
        }

        foreach ($row in $rows) {
            $number++
            $expected = $row.result
            if ($row.label -eq 'Open link.txt' -and $linkCreated -eq 'false') { $expected = 'path not found' }
            $x, $y = Find-ExternalButton "$number-button" $row.label
            if ($refused) {
                $locationsBefore = @(Get-ExternalExplorer $shell | ForEach-Object Location)
                $handlesBefore = @(Get-ExternalHandlerWindows $handlerNames | ForEach-Object Handle)
            }
            [DesktopInput]::ClickWithSendInput($x, $y)
            Driver-Log "Mouse input clicked $($row.label) at screen coordinates ($x, $y)."
            Invoke-ExternalCheck trace $env:YARD_HOME $Name $number $linkCreated | ForEach-Object { Driver-Log $_ }

            $osFailure = $null
            try {
                if ($row.kind -eq 'reveal') {
                    $item = Join-Path $samples $row.target
                    $window = Wait-Observation "Explorer for $item" {
                        Get-ExternalExplorer $shell | Where-Object {
                            $_.Title -and "$($_.Handle)|$($_.Location)" -notin $explorerBefore -and
                                $_.Location -in @($samples, $item)
                        } | Select-Object -First 1
                    } 20
                    $selection = if ($window.Selected -contains $item) { "selected $item" } else { 'opened folder without selecting the item' }
                    Driver-Log "Explorer window '$($window.Title)', HWND $($window.Handle): $($window.Location), $selection."
                    Focus-Window $window.Handle
                    Capture "$number-explorer"
                } elseif ($handler) {
                    $target = if ($row.kind -eq 'open') { (Get-Item -LiteralPath (Join-Path $samples $row.target)).FullName } else { $row.target }
                    Observe-ExternalHandler $row $target $handler $subscription $before
                }
            } catch {
                $osFailure = $_
                Driver-Log ($osFailure | Out-String)
                Capture "$number-os-failure"
            }

            Focus-Window $script:yardHandle
            $card = Wait-Observation "$expected under $($row.label)" {
                try { Read-ExternalCard "$number-result" $row.label $expected }
                catch { $null }
            } 10
            Driver-Log $card
            if ($osFailure) { throw $osFailure }
            if ($refused) {
                Start-Sleep -Seconds 2
                $newExplorer = @(Get-ExternalExplorer $shell | Where-Object { $_.Location -notin $locationsBefore })
                $newWindows = @(Get-ExternalHandlerWindows $handlerNames | Where-Object { $_.Handle -notin $handlesBefore })
                if ($newExplorer.Count -or $newWindows.Count) {
                    throw "Observed a possible hand-off after $($row.label). Explorer locations: $($newExplorer.Location -join ', '); new handler windows: $($newWindows.Title -join ', ')."
                }
            }
        }

        if ($refused) {
            # Recheck the full trace after the last click's observation period.
            Invoke-ExternalCheck trace $env:YARD_HOME $Name $number $linkCreated | ForEach-Object { Driver-Log $_ }
            $starts = @(Get-ExternalStarts $subscription)
            foreach ($start in $starts) {
                Driver-Log "Session process start: $($start.ProcessName) PID $($start.ProcessID), parent $($start.ParentProcessID)."
            }
            $unexpected = @($starts | Where-Object {
                $_.ParentProcessID -eq $script:app.Id -and $_.ProcessName -ine 'conhost.exe'
            })
            if ($unexpected.Count) {
                throw "Observed a possible hand-off through a YARD child process: $($unexpected.ProcessName -join ', ')."
            }
            Driver-Log 'No YARD child, excluding its console host, and no new handler window or Explorer location appeared.'
        }
        Capture desktop
    } finally {
        if (Get-EventSubscriber -SourceIdentifier $subscription -ErrorAction SilentlyContinue) {
            Unregister-Event -SourceIdentifier $subscription
            Remove-Event -SourceIdentifier $subscription -ErrorAction SilentlyContinue
        }
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
    }
}

function Run-FeatureCase([string]$Name) {
    if ($Name -ne 'privacy') {
        [void](Run-Case $Name { Invoke-ExternalOpenCase $Name })
    }
}
