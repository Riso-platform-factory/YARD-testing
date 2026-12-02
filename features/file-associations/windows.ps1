$filesChecks = Join-Path $PSScriptRoot checks.py

function Run-FileAssociationCase([string]$Name) {
    if ($Name -eq 'files-package') {
        Push-Location $source
        try {
            $ErrorActionPreference = 'Continue'
            $output = & cargo test --locked -p xtask --test bundle_windows document_progids_offer_open_with_without_changing_the_default -- --exact 2>&1
            $code = $LASTEXITCODE
            Driver-Log ($output -join "`n")
            if ($code -ne 0 -or ($output -join ' ') -notmatch 'test result: ok\. 1 passed;') {
                throw 'Inno registry generation test failed or did not run.'
            }
        } finally { Pop-Location }
        return
    }
    $one = Join-Path $caseDir 'route-fixture-one.yardnote'
    $two = Join-Path $caseDir 'route-fixture-two.YARDNOTE'
    $otherFile = Join-Path $caseDir 'route-fixture-other.txt'
    $folder = Join-Path $caseDir 'route-fixture-folder'
    New-Item -ItemType File -Path $one, $two, $otherFile | Out-Null
    New-Item -ItemType Directory -Path $folder | Out-Null
    $arguments = @()
    $count = 1
    switch ($Name) {
        { $_ -in 'files-single', 'files-unclaimed' } { $arguments = @($one) }
        files-flag { $arguments = @('--flag', $one) }
        files-mixed { $arguments = @($one, $two, $otherFile, $folder); $count = 2 }
    }
    $tour = if ($Name -in 'files-inactive', 'files-unclaimed') { '' } else { 'on' }
    Start-Yard $feature.tour $tour $arguments
    if ($Name -eq 'files-forward') {
        $script:other = Start-Process $exe -ArgumentList @('dev', ('"' + $one + '"')) -WorkingDirectory $source -PassThru `
            -RedirectStandardOutput (Join-Path $caseDir second-stdout.log) `
            -RedirectStandardError (Join-Path $caseDir second-stderr.log)
        if (-not $script:other.WaitForExit(15000) -or $script:other.ExitCode -ne 0) { throw 'The second file launch did not exit successfully.' }
        Trace instance-request --message received --event-field paths=1 --event-field urls=0
    }
    if (-not $tour) {
        if ($Name -eq 'files-unclaimed') {
            Trace file-open --level INFO --message refused --event-field 'reason=no handler'
        }
        if (Find-YardButton $script:yardWindow 'Opened 1 file(s)' -AnyControlType) { throw 'The inactive tour displayed a toast.' }
    } else {
        $label = "Opened $count file(s)"
        $null = Wait-Observation $label { Find-YardButton $script:yardWindow $label -AnyControlType }
        Capture delivered $script:yardWindow
        Trace file-handler-register --field extension=file_open_tour
        $ready = if ($Name -eq 'files-mixed') { 4 } else { 1 }
        if ($Name -ne 'files-forward') { Trace files-ready --field "count=$ready" }
        Trace file-open --field extension=yardnote --message routed --minimum $count
        Trace files-deliver --field handler=file_open_tour --field "count=$count" --message delivered
        Trace file-open-tour-batch --field "count=$count"
        if ($Name -eq 'files-mixed') {
            Trace file-open --level INFO --message refused --event-field 'reason=no handler'
            Trace file-open --level INFO --message refused --event-field 'reason=no extension'
        }
    }
    if (-not $script:app.CloseMainWindow() -or -not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw 'The main window did not close with a successful exit.'
    }
    $output = & python $filesChecks $Name $env:YARD_HOME
    if ($LASTEXITCODE -ne 0) { throw 'File association audit failed.' }
    Driver-Log ($output -join ' ')
}

function Run-FeatureCase([string]$Name) {
    if ($Name -eq 'files-installed') {
        $directory = Join-Path $results $Name
        New-Item -ItemType Directory -Force $directory | Out-Null
        Write-Result $directory BLOCKED 'A real HKCU registration and Explorer launch require the installed Inno review bundle. The registry-generator case checks the installer instructions.'
        return
    }
    [void](Run-Case $Name { Run-FileAssociationCase $Name })
}
