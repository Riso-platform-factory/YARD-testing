$i18nChecks = Join-Path $PSScriptRoot checks.py

function Invoke-I18nCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $i18nChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Read-I18nCard([string]$Image, [string]$Operation, [string[]]$Expected) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Capture $Image $script:yardWindow
        try {
            Invoke-I18nCheck $Operation $tesseract (Join-Path $caseDir "$Image.png") @Expected
            return
        } catch {
            $lastError = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 8)
    throw $lastError
}

function Find-I18nControl([string]$Label) {
    Wait-Observation "localized control '$Label'" {
        Find-YardButton $script:yardWindow $Label -AnyControlType
    }
}

function Click-I18nControl([string]$Label) {
    Click-Element (Find-I18nControl $Label)
    Driver-Log "Clicked UI Automation control '$Label'"
}

function Send-I18nKey([string]$Keys) {
    [System.Windows.Forms.SendKeys]::SendWait($Keys)
    [System.Windows.Forms.Application]::DoEvents()
}

function Trace-I18nLocale([string]$Resolved, [string]$SourceKind = 'setting') {
    Trace locale-apply --field "resolved=$Resolved" --field "source=$SourceKind" --message applied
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
        Click-I18nControl 'Change language'
        Trace locale-apply --field requested=en --field resolved=en --field source=setting --message applied
        Invoke-I18nCheck verify $homePath en
        Read-I18nCard english greeting @($source, 'en')
        return
    }
    if ($Name -eq 'i18n-system') {
        Click-I18nControl 'Đổi ngôn ngữ'
        Trace-I18nLocale en system
        Invoke-I18nCheck verify $homePath system
        Read-Card system @('Language: System (en)')
        Click-I18nControl 'Change language'
        Trace locale-apply --field requested=en --field resolved=en --field source=setting --message applied
        Invoke-I18nCheck verify $homePath en
        Read-Card english @('Language: English (en)')
        return
    }
    if ($Name -eq 'i18n-toast') {
        Click-I18nControl 'Show toast'
        $null = Find-I18nControl Dismiss
        Write-UiaTree $script:yardWindow 'toast-en-uia.csv' -Raw
        Click-I18nControl Dismiss
    }
    Click-I18nControl 'Change language'
    Trace-I18nLocale vi
    Invoke-I18nCheck verify $homePath vi

    switch ($Name) {
        i18n-vietnamese { Read-I18nCard vietnamese greeting @($source, 'vi') }
        i18n-menus-and-palette {
            Trace menus-set --message menu --event-field 'name=Tệp'
            Trace menus-set --message menu --event-field 'name=Xem'
            Send-I18nKey '^+p'
            Read-I18nCard palette screen @('vie', 'Chạy lệnh…')
            Send-I18nKey 'zzzyardnomatchzzz'
            Read-I18nCard no-matches screen @('vie', 'Không có kết quả')
            throw [DesktopInputUnavailableException]::new('The palette and rebuilt Vietnamese menu titles were verified. GPUI stores application menus on Windows and exposes no native application menu to open.')
        }
        i18n-editor {
            Send-I18nKey '^,'
            Trace settings-editor-open --message opened
            Click-I18nControl 'Ngôn ngữ'
            Read-I18nCard settings-vi screen @('vie', 'Cài đặt', 'Ngôn ngữ', 'Mã ngôn ngữ')
            Click-I18nControl 'Mã ngôn ngữ'
            Send-I18nKey '^aen{ENTER}'
            Trace settings-editor-change --field section=language --field field=locale
            Trace-I18nLocale en
            Invoke-I18nCheck verify $homePath en
            Read-Card settings-en @('Settings', 'Language', 'Locale')
            Trace menus-set --message menu --event-field name=File --minimum 2
            Trace menus-set --message menu --event-field name=View --minimum 2
            throw [DesktopInputUnavailableException]::new('The open editor and the rebuilt English menu titles were verified. GPUI exposes no native application menu on Windows.')
        }
        i18n-toast {
            Click-I18nControl 'Hiện thông báo'
            $null = Find-I18nControl 'Bỏ qua'
            Write-UiaTree $script:yardWindow 'toast-vi-uia.csv' -Raw
            Trace toast-show --message 'timer started' --minimum 2
            Read-I18nCard toast screen @('vie', 'Thông báo từ bản thử ngôn ngữ')
        }
    }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-I18nCase $Name })
}
