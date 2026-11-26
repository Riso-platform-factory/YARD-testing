function File-Trace {
    Trace file-dialog --field extension=file_dialog_tour --field "kind=$dialogKind" @args
}

function Assert-Chosen([string[]]$Paths) {
    $options = @('--message', 'chosen')
    foreach ($path in $Paths) { $options += @('--path', $path) }
    File-Trace @options
    Read-Card card $Paths
}

function File-Case([string]$Name) {
    $dialogKind = 'open'
    $tour = $Name
    $label = switch ($Name) {
        'open' { 'Open file' }
        'open-many' { 'Open files' }
        'folders' { 'Open folders' }
        'mixed' { 'Open files and folders' }
        'cancel' { $tour = 'open'; 'Open file' }
        'save' { $dialogKind = 'save'; 'Choose save path' }
        'overwrite' { $dialogKind = 'save'; $tour = 'save'; 'Choose save path' }
    }
    $fixtures = Join-Path $caseDir fixtures
    New-Item -ItemType Directory -Path $fixtures -Force | Out-Null
    Start-Yard $feature.tour $tour
    Click-Yard $label
    File-Trace --message shown
    $dialog = Wait-Observation "common item dialog for '$label'" { Native-Dialog }
    Focus-Window ([IntPtr]$dialog.Current.NativeWindowHandle)
    Capture chooser
    Write-UiaTree $dialog chooser-uia.csv
    if ($Name -ne 'cancel') {
        $confirmLabel = switch ($Name) {
            { $_ -in 'folders', 'mixed' } { 'Select Folder' }
            { $_ -in 'save', 'overwrite' } { 'Save' }
            default { 'Open' }
        }
        $ok = Dialog-Button $dialog '1' $confirmLabel
        Driver-Log "Native #32770 dialog '$($dialog.Current.Name)', confirm button '$($ok.Current.Name)'"
    }
    switch ($Name) {
        'open' {
            $file = Join-Path $fixtures alpha.txt
            New-Item -ItemType File -Path $file | Out-Null
            Set-EditValue (File-Name $dialog) $file
            Invoke-DialogButton $ok
            Assert-Chosen @($file)
        }
        { $_ -in 'open-many', 'folders', 'mixed' } {
            $names = @('alpha.txt', 'bravo.txt')
            $type = 'File'
            if ($Name -ne 'open-many') {
                $names = @('alpha', 'bravo')
                $type = 'Directory'
                if ($ok.Current.Name -ne 'Select Folder') {
                    throw "Expected folder chooser, found confirm button '$($ok.Current.Name)'"
                }
            }
            if ($Name -eq 'mixed') { File-Trace --level WARN --message 'showing a folder chooser' }
            $paths = @($names | ForEach-Object { Join-Path $fixtures $_ })
            foreach ($path in $paths) { New-Item -ItemType $type -Path $path | Out-Null }
            Choose-Items $dialog $fixtures $names
            Capture selection
            Invoke-DialogButton $ok
            Assert-Chosen $paths
        }
        'cancel' {
            Invoke-DialogButton (Dialog-Button $dialog '2' Cancel)
            File-Trace --level INFO --message cancelled
            Read-Card card @('cancelled')
        }
        { $_ -in 'save', 'overwrite' } {
            $profileDir = $env:USERPROFILE.TrimEnd('\')
            $profileName = Split-Path -Leaf $profileDir
            $value = Get-EditValue (File-Name $dialog)
            $explorer = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced' -ErrorAction SilentlyContinue
            if ($value -cne 'Untitled.txt' -and ($value -cne 'Untitled' -or $explorer.HideFileExt -ne 1)) {
                throw "Expected Untitled.txt, found '$value' (HideFileExt=$($explorer.HideFileExt))"
            }
            # ID 1001 also belongs to the filename Edit. The breadcrumb
            # toolbar shows a folder name, which need not be an editable path.
            $address = Wait-Observation 'native Save As breadcrumb toolbar' {
                $bar = Find-Element $dialog @{
                    AutomationId = '1001'; ClassName = 'ToolbarWindow32'; IsOffscreen = $false
                }
                if ($bar -and $bar.Current.Name -like 'Address: *') { $bar.Current.Name }
            }
            Capture save-address
            if ($address -ne "Address: $profileName") {
                throw "Expected profile breadcrumb 'Address: $profileName', found '$address'"
            }
            Driver-Log "Initial folder '$address', displayed file name '$value' (HideFileExt=$($explorer.HideFileExt))"
            if ($Name -eq 'save') {
                $file = Join-Path $profileDir Untitled.txt
                if (Test-Path -LiteralPath $file) { throw "Unexpected pre-existing file $file" }
                Invoke-DialogButton $ok
                Assert-Chosen @($file)
                if (Test-Path -LiteralPath $file) { throw "Save unexpectedly wrote $file" }
                Driver-Log "No file exists at $file"
            } else {
                $file = Join-Path $profileDir "yard-overwrite-$($env:GITHUB_RUN_ID).txt"
                if (Test-Path -LiteralPath $file) { throw "Unexpected pre-existing fixture $file" }
                try {
                    Set-Content -LiteralPath $file -Value 'fixture contents'
                    $fixtureName = Split-Path -Leaf $file
                    Enter-SaveName $dialog $fixtureName
                    Confirm-SaveOverwrite $dialog $ok $fixtureName
                    Assert-Chosen @($file)
                    if ((Get-Content -LiteralPath $file -Raw).Trim() -cne 'fixture contents') {
                        throw "Existing file contents changed: $file"
                    }
                    Driver-Log 'Confirmed Yes and the fixture contents survived'
                } finally {
                    Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
                }
            }
        }
    }
    $diagnostic = Join-Path $env:YARD_HOME 'logs/yard.log'
    [void](Wait-Observation 'yard.log' { Test-Path -LiteralPath $diagnostic })
    $errors = Select-String -LiteralPath $diagnostic -Pattern 'error.*could not show file dialog:'
    if ($errors) { throw ($errors -join ' ') }
    Driver-Log 'yard.log contains no chooser error'
}


function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { File-Case $Name })
}
