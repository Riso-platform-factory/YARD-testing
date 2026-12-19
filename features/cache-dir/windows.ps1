$cacheChecks = Join-Path $PSScriptRoot checks.py

function Run-CacheCase([string]$Name) {
    $revealFailure = $null
    $root = Join-Path $caseDir 'home/cache'
    $platform = $Name -eq 'cache-localappdata'
    if ($platform) { $root = Join-Path $caseHome Cache }
    $folder = Join-Path $root cache_tour
    $tour = if ($Name -eq 'cache-inactive') { '' } else { '1' }
    if ($Name -eq 'cache-obstructed') {
        New-Item -ItemType Directory -Force $root | Out-Null
        [IO.File]::WriteAllText($folder, "cache obstruction`n")
    }
    Start-Yard $feature.tour $tour -PlatformHome:$platform
    if ($Name -ne 'cache-inactive') { Click-Yard 'Write sample' }
    Trace paths-resolve --message cache --event-field "path=$root"
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    $region = [Drawing.Rectangle]::new(0, 0, 4096, [int](280 * $scale))
    switch ($Name) {
        cache-inactive {
            if (Find-YardButton $script:yardWindow Reveal -AnyControlType) { throw 'The inactive cache card appeared.' }
            Capture no-card $script:yardWindow
        }
        cache-obstructed {
            Trace cache-dir --field extension=cache_tour --level WARN --message 'was not created'
            if (Find-YardButton $script:yardWindow Reveal -AnyControlType) { throw 'The blocked cache displayed Reveal.' }
            Read-Card obstruction @('No cache folder') -Phrase -Region $region
        }
        default {
            Trace cache-dir --field extension=cache_tour --message ready --event-field "path=$folder"
            $null = Wait-Observation 'cache Reveal button' { Find-YardButton $script:yardWindow Reveal -AnyControlType }
            Read-Card cache-card @($folder, 'hello.txt written') -Region $region
            if ($Name -eq 'cache-reveal') {
                Click-Yard Reveal
                Trace external-open --field kind=reveal --message 'handed off'
                try { Wait-ExplorerSelection $folder }
                catch { $revealFailure = $_ }
            }
        }
    }
    Focus-Window $script:yardHandle
    if (-not $script:app.CloseMainWindow() -or -not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw 'The cache tour did not quit cleanly.'
    }
    $auditHome = if ($platform) { $caseHome } else { $env:YARD_HOME }
    $output = & python $cacheChecks $Name $auditHome $folder
    $code = $LASTEXITCODE
    Driver-Log ($output -join ' ')
    if ($code -ne 0) { throw 'The cache fixture or diagnostics audit failed.' }
    if ($revealFailure) { throw $revealFailure }
}

function Run-FeatureCase([string]$Name) {
    $caseHome = $null
    $directory = Join-Path $results $Name
    if ($Name -eq 'cache-platform-macos') {
        New-Item -ItemType Directory -Force $directory | Out-Null
        Write-Result $directory BLOCKED 'The Library/Caches platform location is specific to macOS.'
        return
    }
    if ($Name -eq 'cache-localappdata') {
        $caseHome = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) yard
        $configHome = Join-Path ([Environment]::GetFolderPath('ApplicationData')) yard
        if ((Test-Path -LiteralPath $caseHome) -or (Test-Path -LiteralPath $configHome)) {
            New-Item -ItemType Directory -Force $directory | Out-Null
            Write-Result $directory BLOCKED 'The runner already has a Windows platform profile. The test requires a fresh account profile.'
            return
        }
    }
    [void](Run-Case $Name { Run-CacheCase $Name })
    if ($caseHome -and (Test-Path -LiteralPath (Join-Path $caseHome logs))) {
        $archive = Join-Path $directory home
        New-Item -ItemType Directory -Force $archive | Out-Null
        Copy-Item -LiteralPath (Join-Path $caseHome logs) -Destination $archive -Recurse
        $fixture = Join-Path $caseHome 'Cache/cache_tour/hello.txt'
        if (Test-Path -LiteralPath $fixture) { Copy-Item -LiteralPath $fixture -Destination $directory }
    }
}
