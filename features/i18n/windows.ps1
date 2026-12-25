$i18nChecks = Join-Path $PSScriptRoot checks.py

. (Join-Path $PSScriptRoot '../settings-page/common.ps1')

function Invoke-I18nCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $i18nChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Save-I18nGreetingCrop([string]$ImagePath) {
    $original = [Drawing.Bitmap]::new($ImagePath)
    try {
        $scaled = [Drawing.Bitmap]::new([int]([Math]::Round($original.Width * 1.5)), [int]([Math]::Round($original.Height * 1.5)))
        $graphics = [Drawing.Graphics]::FromImage($scaled)
        try {
            $graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $graphics.DrawImage($original, 0, 0, $scaled.Width, $scaled.Height)
            $path = [IO.Path]::Combine([IO.Path]::GetDirectoryName($ImagePath), ([IO.Path]::GetFileNameWithoutExtension($ImagePath) + '-card.png'))
            $scaled.Save($path, [Drawing.Imaging.ImageFormat]::Png)
            return $path
        } finally { $graphics.Dispose(); $scaled.Dispose() }
    } finally { $original.Dispose() }
}

function Get-I18nPaletteRegion {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $command = Find-YardButton $script:yardWindow 'Lệnh' -AnyControlType
    if (-not $command) { return [Drawing.Rectangle]::Empty }
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    if ($scale -le 0) { $scale = 1.0 }
    $pad = [int][Math]::Ceiling(4 * $scale)
    $winBounds = $script:yardWindow.Current.BoundingRectangle
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    try { $cmdBounds = $command.Current.BoundingRectangle }
    catch [System.Windows.Automation.ElementNotAvailableException] { return [Drawing.Rectangle]::Empty }
    $parent = $null
    try { $parent = $walker.GetParent($command) } catch {}
    if ($parent) {
        try {
            $pb = $parent.Current.BoundingRectangle
            if ($parent.Current.NativeWindowHandle -ne $script:yardHandle.ToInt64() -and
                -not $pb.IsEmpty -and $pb.Width -gt 0 -and $pb.Height -gt 0 -and
                $pb.Width -lt ($winBounds.Width * 0.9) -and
                $pb.Height -ge ($cmdBounds.Height + 16 * $scale)) {
                $region = Get-WindowRelativeRegion $parent $pad
                if (-not $region.IsEmpty) { return $region }
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    Get-WindowRelativeRegion $command ([int][Math]::Ceiling(12 * $scale)) ([int][Math]::Ceiling(96 * $scale))
}

function Read-I18nPaletteTree($Element, $Parent, $Rows) {
    $current = $Element.Current
    $id = $Rows.Count
    $role = $current.ControlType.ProgrammaticName -replace '^ControlType\.', ''
    $row = [ordered]@{ id=$id; parent=$Parent; role=$role; name=$current.Name; selected=$false }
    if ($role -eq 'ListItem') {
        $selection = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
        if ($selection) { $row.selected = $selection.Current.IsSelected }
    }
    if ($role -eq 'Edit' -and $current.Name -ceq 'Lệnh') {
        $value = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
        $text = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
        $row['text'] = if ($value) { $value.Current.Value } elseif ($text) { $text.DocumentRange.GetText(-1) } else { '' }
    }
    $Rows.Add($row)
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    for ($child = $walker.GetFirstChild($Element); $child; $child = $walker.GetNextSibling($child)) {
        Read-I18nPaletteTree $child $id $Rows
    }
}

function Test-I18nPaletteSearch([string]$Phase, [string]$Query) {
    $ErrorActionPreference = 'Continue' # A transitional tree may fail the polling check.
    Send-I18nKey '^a'
    Send-I18nKey $Query
    $null = Wait-Observation "native palette search $Phase" {
        try {
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            $rows = [System.Collections.Generic.List[object]]::new()
            Read-I18nPaletteTree $script:yardWindow $null $rows
            $file = Join-Path $caseDir "palette-$Phase.json"
            ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 5 | Set-Content -LiteralPath $file -Encoding UTF8
            $output = & python -X utf8 $i18nChecks palette-search windows $file $Query 2>&1
            if ($LASTEXITCODE -eq 0) { Driver-Log ($output -join ' '); return $true }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            # Retry a provider replaced by the next frame.
        }
        return $false
    } 8
    $dialog = Find-YardButton $script:yardWindow 'Bảng lệnh' -AnyControlType
    if (-not $dialog) { throw 'Native palette dialog disappeared before its crop.' }
    $region = Get-WindowRelativeRegion $dialog 0
    if ($region.IsEmpty) { throw 'Native palette dialog has no crop bounds.' }
    Capture "palette-$Phase" $script:yardWindow $region
}

function Read-I18nCard([string]$Image, [string]$Operation, [string[]]$Expected, [scriptblock]$RegionScript = $null) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $targetPath = Join-Path $caseDir "$Image.png"
        if ($Operation -eq 'greeting') {
            $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
            $region = [Drawing.Rectangle]::new(0, [int](32 * $scale), [int](420 * $scale), [int](340 * $scale))
            Capture $Image $script:yardWindow $region
            $targetPath = Save-I18nGreetingCrop $targetPath
        } elseif ($RegionScript) {
            Capture $Image $script:yardWindow
            $region = & $RegionScript
            if ($region -and -not $region.IsEmpty) {
                $cropName = "$Image-palette"
                Capture $cropName $script:yardWindow $region
                $targetPath = Join-Path $caseDir "$cropName.png"
            }
        } else { Capture $Image $script:yardWindow }
        try {
            Invoke-I18nCheck $Operation $tesseract $targetPath @Expected
            return
        } catch {
            $lastError = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 8)
    throw $lastError
}

function Find-I18nControl([string]$Label, $ControlType = $null, [switch]$IncludeOffscreen) {
    Wait-Observation "localized control '$Label'" {
        Find-SettingsElementOnce $Label $ControlType -IncludeOffscreen:$IncludeOffscreen
    }
}

function Click-I18nControl([string]$Label, $ControlType = $null) {
    if ($Label -eq 'Change language') {
        Focus-Window $script:yardHandle
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $control = Find-YardButton $script:yardWindow $Label -AnyControlType
        if (-not $control) {
            try { Write-UiaTree $script:yardWindow 'change-language-uia.csv' -Raw }
            catch { Driver-Log "Could not capture the raw UIA tree for the language button. $_" }
            Click-YardVisibleLabel $Label 'change-language'
            return
        }
    } else {
        $includeOffscreen = ($ControlType -ne [System.Windows.Automation.ControlType]::CheckBox)
        $control = Find-I18nControl $Label $ControlType -IncludeOffscreen:$includeOffscreen
    }
    if ($Label -eq 'Ngôn ngữ' -or $Label -eq 'Mã ngôn ngữ' -or
        $ControlType -in @([System.Windows.Automation.ControlType]::ListItem,
                           [System.Windows.Automation.ControlType]::ComboBox,
                           [System.Windows.Automation.ControlType]::CheckBox)) {
        Click-SettingsElement $control $Label $ControlType
    } else { Invoke-Element $control }
    Driver-Log "Activated UI Automation control '$Label'"
}

function Send-I18nKey([string]$Keys) {
    [System.Windows.Forms.SendKeys]::SendWait($Keys)
    [System.Windows.Forms.Application]::DoEvents()
}

function Get-I18nTraceMark([string]$HomePath) {
    $log = Join-Path $HomePath 'logs/lifecycle.jsonl'
    if (-not (Test-Path -LiteralPath $log)) { return 0 }
    $stream = [IO.File]::Open($log, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete)
    try {
        $reader = [IO.StreamReader]::new($stream, [Text.Encoding]::UTF8)
        try {
            $count = 0
            while ($null -ne $reader.ReadLine()) { $count++ }
            return $count
        } finally { $reader.Dispose() }
    } finally { $stream.Dispose() }
}

function Wait-I18nVerify([string]$HomePath, [string]$Locale) {
    $state = @{ error = '' }
    try {
        $null = Wait-Observation "settings.json language choice $Locale" {
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $i18nChecks verify $HomePath $Locale 2>&1
            if ($LASTEXITCODE -eq 0) {
                Driver-Log ($output -join ' ')
                return $true
            }
            $state.error = ($output -join ' ')
            return $false
        } 8
    } catch {
        if ($state.error) { throw "$($_.Exception.Message): $($state.error)" }
        throw
    }
}

function Trace-I18nLocale([string]$Resolved, [string]$SourceKind = 'setting', [int]$AfterLine = 0) {
    Trace locale-apply --after-line $AfterLine --field status=matched --field "source=$SourceKind" --message applied
}

function Close-I18nClean {
    if (-not $script:app) { return }
    if (-not $script:app.CloseMainWindow()) { throw 'Could not close YARD window cleanly.' }
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw "YARD did not exit cleanly (HasExited=$($script:app.HasExited))."
    }
    $script:app.Dispose()
    $script:app = $null
    $script:yardWindow = $null
    $script:yardHandle = [IntPtr]::Zero
}

function Run-I18nCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    $initial = switch ($Name) {
        i18n-english { 'en-US' }
        i18n-system { 'vi' }
        default { 'en' }
    }
    if ($Name -notin 'i18n-english', 'i18n-system' -and 'vie' -notin (& $tesseract --list-langs)) {
        throw [DesktopInputUnavailableException]::new('Tesseract Vietnamese language data is unavailable.')
    }
    Invoke-I18nCheck seed $homePath $initial
    Start-Yard $feature.tour 1
    foreach ($locale in 'en', 'vi') {
        Trace catalog-register --field namespace=i18n_tour --field "locale=$locale" --message registered
    }

    if ($Name -eq 'i18n-english') {
        $mark = Get-I18nTraceMark $homePath
        Click-I18nControl 'Change language'
        Trace-I18nLocale en setting $mark
        Wait-I18nVerify $homePath en
        Read-I18nCard english greeting @($source, 'en')
        Close-I18nClean
        return
    }
    if ($Name -eq 'i18n-system') {
        $mark = Get-I18nTraceMark $homePath
        Click-I18nControl 'Đổi ngôn ngữ'
        Trace-I18nLocale en system $mark
        Wait-I18nVerify $homePath system
        Read-Card system @('Language: System (en)')
        $mark = Get-I18nTraceMark $homePath
        Click-I18nControl 'Change language'
        Trace-I18nLocale en setting $mark
        Wait-I18nVerify $homePath en
        Read-Card english @('Language: English (en)')
        Close-I18nClean
        return
    }
    if ($Name -eq 'i18n-toast') {
        Click-I18nControl 'Show toast'
        $null = Find-I18nControl Dismiss
        Write-UiaTree $script:yardWindow 'toast-en-uia.csv' -Raw
        Click-I18nControl Dismiss
        Trace toast-hide --field reason=dismiss-button
        $null = Wait-Observation 'English toast dismiss control to disappear' {
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            -not (Find-YardButton $script:yardWindow Dismiss -AnyControlType)
        }
    }
    $mark = Get-I18nTraceMark $homePath
    Click-I18nControl 'Change language'
    Trace-I18nLocale vi setting $mark
    Wait-I18nVerify $homePath vi

    switch ($Name) {
        i18n-vietnamese { Read-I18nCard vietnamese greeting @($source, 'vi') }
        i18n-menus-and-palette {
            [void](Wait-TourElement 'translated File menu' @{Name='Tệp'; ControlType=[System.Windows.Automation.ControlType]::MenuItem})
            [void](Wait-TourElement 'translated View menu' @{Name='Xem'; ControlType=[System.Windows.Automation.ControlType]::MenuItem})
            Send-I18nKey '^+p'
            $null = Wait-Observation 'localized palette placeholder' {
                $command = Find-YardButton $script:yardWindow 'Lệnh' -AnyControlType
                $command -and $command.Current.HelpText -ceq 'Chạy lệnh…'
            }
            Capture palette $script:yardWindow
            Driver-Log 'UI Automation HelpText verified the Vietnamese palette placeholder.'
            foreach ($phase in @('accents', 'reordered', 'action', 'underscore')) {
                $query = & python -X utf8 $i18nChecks palette-query $phase
                if ($LASTEXITCODE -ne 0) { throw 'Could not read palette query fixture.' }
                Test-I18nPaletteSearch $phase ($query -join '')
            }
            Send-I18nKey '^a'
            Send-I18nKey 'zzzyardnomatchzzz'
            Read-I18nCard no-matches phrase @('vie', 'Không có kết quả') -RegionScript { Get-I18nPaletteRegion }
            Send-I18nKey '{ESC}'
            Close-I18nClean
            throw [DesktopInputUnavailableException]::new('The palette and rebuilt Vietnamese menu titles were verified. GPUI stores application menus on Windows and exposes no native application menu to open.')
        }
        i18n-editor {
            Send-I18nKey '^,'
            Trace settings-editor-open --message opened
            Assert-SettingsPage open 'Tìm cài đặt'
            Click-I18nControl 'Chung' ([System.Windows.Automation.ControlType]::ListItem)
            Read-I18nCard settings-vi phrase @('vie', 'Cài đặt', 'Ngôn ngữ')
            $null = Find-I18nControl 'Mã ngôn ngữ' ([System.Windows.Automation.ControlType]::ComboBox)
            Driver-Log 'UI Automation verified the Vietnamese locale field name.'
            Click-I18nControl 'Mã ngôn ngữ' ([System.Windows.Automation.ControlType]::ComboBox)
            $mark = Get-I18nTraceMark $homePath
            Click-I18nControl English ([System.Windows.Automation.ControlType]::CheckBox)
            Trace settings-editor-change --after-line $mark --field section=language --field field=locale
            Trace-I18nLocale en setting $mark
            Wait-I18nVerify $homePath en
            Read-Card settings-en @('Settings', 'Language') -Phrase
            $null = Find-I18nControl Locale ([System.Windows.Automation.ControlType]::ComboBox)
            Driver-Log 'UI Automation verified the English locale field name.'
            Close-I18nClean
            throw [DesktopInputUnavailableException]::new('The open editor and the rebuilt English menu titles were verified. GPUI exposes no native application menu on Windows.')
        }
        i18n-toast {
            Click-I18nControl 'Hiện thông báo'
            $null = Find-I18nControl 'Bỏ qua'
            Write-UiaTree $script:yardWindow 'toast-vi-uia.csv' -Raw
            Trace toast-show --message 'timer started' --minimum 2
            $toast = Find-I18nControl 'Thông báo từ bản thử ngôn ngữ'
            if ($toast.Current.ControlType -ne [System.Windows.Automation.ControlType]::StatusBar) {
                throw 'UI Automation did not expose the localized informational toast as a status bar.'
            }
            Capture toast $script:yardWindow
            Driver-Log 'UI Automation verified the exact Vietnamese toast title.'
        }
    }
    Close-I18nClean
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-I18nCase $Name })
}
