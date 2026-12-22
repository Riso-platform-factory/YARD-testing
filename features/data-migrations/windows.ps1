$migrationChecks = Join-Path $PSScriptRoot checks.py

function Run-MigrationCase([string]$Name) {
    $revealFailure = $null
    $mode = $Name.Substring('migration-'.Length)
    $warning = 'Some saved files are from a newer version or could not be read. They were left untouched.'
    $action = 'Show folder'
    switch ($mode) {
        inactive { $mode = '' }
        reveal { $mode = 'newer' }
        clean {
            $data = Join-Path $caseDir 'home/data'
            New-Item -ItemType Directory -Path $data -Force | Out-Null
            foreach ($file in 'state.json', 'window.json') {
                Set-Content (Join-Path $data $file) '{"version":99}' -Encoding ASCII
            }
        }
        newer-vi {
            $mode = 'newer'
            $warning = 'Một số tệp đã lưu thuộc phiên bản mới hơn hoặc không đọc được. Chúng được giữ nguyên.'
            $action = 'Mở thư mục'
            $config = Join-Path $caseDir 'home/config'
            New-Item -ItemType Directory -Path $config -Force | Out-Null
            Set-Content (Join-Path $config settings.json) '{"language":{"locale":"vi"}}' -Encoding ASCII
        }
    }
    Start-Yard $feature.tour $mode
    if ($mode) { Trace migrate-tour-init --field "case=$mode" }
    if ($mode -eq 'newer') {
        if ($Name -eq 'migration-newer-vi') {
            $null = Wait-Observation 'localized warning toast and action' {
                (Find-YardButton $script:yardWindow $warning -AnyControlType) -and
                    (Find-YardButton $script:yardWindow $action -AnyControlType)
            }
            Capture warning $script:yardWindow
        } else { Wait-YardToast $warning warning $action }
        Trace toast-show --field kind=warning --message 'timer started'
        if ($Name -eq 'migration-reveal') {
            Click-Yard $action
            Trace external-open --field kind=reveal --message 'handed off'
            try { Wait-ExplorerSelection (Join-Path $env:YARD_HOME data) }
            catch { $revealFailure = $_ }
        }
    } else {
        if (Find-YardButton $script:yardWindow $warning -AnyControlType) { throw 'Unexpected warning toast.' }
        Capture no-warning $script:yardWindow
    }
    Focus-Window $script:yardHandle
    if (-not $script:app.CloseMainWindow() -or -not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw 'YARD did not close cleanly to finish saving its data.'
    }
    $output = & python $migrationChecks $Name $env:YARD_HOME
    $code = $LASTEXITCODE
    Driver-Log ($output -join ' ')
    if ($code -ne 0) { throw 'Migration saved-file or diagnostics audit failed.' }
    if ($revealFailure) {
        $classification = & python $migrationChecks reveal-failure $revealFailure.Exception.Message
        if ($LASTEXITCODE -eq 77) {
            throw [DesktopInputUnavailableException]::new(($classification -join ' '))
        }
        throw $revealFailure
    }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-MigrationCase $Name })
}
