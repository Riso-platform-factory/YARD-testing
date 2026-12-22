$httpChecks = Join-Path $PSScriptRoot checks.py
$httpProxy = Join-Path $PSScriptRoot proxy.py

function Invoke-HttpCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $httpChecks @args 2>&1
    if ($LASTEXITCODE -eq 77) {
        throw [DesktopInputUnavailableException]::new(($output -join ' '))
    }
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    $output
}

function Read-HttpScreen([string]$Image, [string]$Expected) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        try {
            Capture $Image $script:yardWindow
            if ($Expected -eq 'fetch') {
                return (Invoke-HttpCheck screen $tesseract (Join-Path $caseDir "$Image.png") $Expected)
            }
            $values = @(
                foreach ($node in (Find-Elements $script:yardWindow $descendants @{ControlType=[System.Windows.Automation.ControlType]::StatusBar})) {
                    if ($node.Current.Name) { $node.Current.Name }
                    else {
                        $text = Get-Pattern $node ([System.Windows.Automation.TextPattern]::Pattern)
                        if ($text) { $text.DocumentRange.GetText(-1) }
                    }
                }
            )
            $native = Join-Path $caseDir "$Image-native.json"
            ConvertTo-Json -InputObject @($values) | Set-Content -LiteralPath $native -Encoding UTF8
            return (Invoke-HttpCheck screen $tesseract (Join-Path $caseDir "$Image.png") $Expected $native)
        } catch {
            $lastError = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 12)
    throw $lastError
}

function Invoke-HttpFetch([string]$Image, [string]$Expected, [string]$Server, [int]$Minimum) {
    Focus-Window $script:yardHandle
    $point = Read-HttpScreen "$Image-button" fetch
    if ($point -notmatch '^(\d+) (\d+)$') { throw 'Fetch button did not have a unique location.' }
    $x = [int]$Matches[1]
    $y = [int]$Matches[2]
    $area = $script:yardWindow.Current.BoundingRectangle
    $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
    $start = ([Drawing.Rectangle]::Intersect([System.Windows.Forms.SystemInformation]::VirtualScreen, $pixels)).Location
    [DesktopInput]::ClickWithSendInput(($start.X + $x), ($start.Y + $y))
    Driver-Log "Clicked Fetch at ($x, $y) relative to the screenshot."
    Trace http-tour-fetch --message 'fetch finished' --minimum $Minimum --timeout 40
    $fields = @('--field', 'caller=http_tour', '--field', 'method=GET', '--field', "host=$Server")
    switch ($Expected) {
        { $_ -in 'public', 'local' } {
            Trace http-request @fields --message 'request finished' --event-field status=200 --minimum $Minimum
        }
        redirect { Trace http-request @fields --message 'HTTPS to HTTP redirect refused' --level INFO }
        invalid { Trace http-request @fields --minimum $Minimum }
    }
    Driver-Log (Read-HttpScreen $Image $Expected)
}

function Set-HttpProxy([string]$HomePath, $Value) {
    # Windows PowerShell's native argument handling can strip embedded JSON quotes.
    $config = Join-Path $HomePath config
    New-Item -ItemType Directory -Path $config -Force | Out-Null
    $json = @{network = @{proxy = $Value}} | ConvertTo-Json -Compress
    [IO.File]::WriteAllText((Join-Path $config settings.json), $json)
}

function Invoke-HttpCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    $environment = @{}
    $fixtures = @()
    Push-Location -LiteralPath $caseDir
    try {
        foreach ($key in 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY', 'YARD_LIFECYCLE') {
            $environment[$key] = [Environment]::GetEnvironmentVariable($key)
        }
        foreach ($key in 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY') {
            [Environment]::SetEnvironmentVariable($key, $null)
        }
        $env:YARD_LIFECYCLE += ',http_tour=debug'
        $url = Invoke-HttpCheck url $Name
        if ($Name -eq 'redirect-refused') { Driver-Log (Invoke-HttpCheck probe) }
        if ($Name -like 'proxy-*' -or $Name -eq 'https-proxy-env') {
            Invoke-HttpCheck origin
            $fixtures += Start-Process python -ArgumentList '-m http.server 8000 --bind 127.0.0.1 --directory origin' `
                -WorkingDirectory $caseDir -RedirectStandardOutput (Join-Path $caseDir origin-stdout.log) `
                -RedirectStandardError (Join-Path $caseDir origin.log) -PassThru
            $fixtures += Start-Process python -ArgumentList ('"{0}"' -f $httpProxy) `
                -WorkingDirectory $caseDir -RedirectStandardOutput (Join-Path $caseDir proxy-stdout.log) `
                -RedirectStandardError (Join-Path $caseDir proxy-stderr.log) -PassThru
            Invoke-HttpCheck listen
            foreach ($process in $fixtures) {
                $process.Refresh()
                if ($process.HasExited) { throw "HTTP fixture exited with code $($process.ExitCode)." }
            }
        }
        switch ($Name) {
            { $_ -in 'proxy-explicit', 'proxy-live-change' } { Set-HttpProxy $homePath 'http://127.0.0.1:8080' }
            proxy-invalid { Set-HttpProxy $homePath 'not a URL' }
            https-proxy-env { $env:HTTPS_PROXY = 'http://127.0.0.1:8080' }
        }
        Start-Yard $feature.tour $url
        switch ($Name) {
            public-https { Invoke-HttpFetch public public example.com 1 }
            redirect-refused { Invoke-HttpFetch redirect redirect httpbin.org 1 }
            { $_ -in 'proxy-explicit', 'proxy-live-change' } {
                Trace http-configure --field proxy=http://127.0.0.1:8080 --message configured
                Invoke-HttpFetch via-8080 local 127.0.0.1 1
                Invoke-HttpCheck network 8080:GET | ForEach-Object { Driver-Log $_ }
                if ($Name -eq 'proxy-live-change') {
                    Set-HttpProxy $homePath 'http://127.0.0.1:8081'
                    Trace http-configure --field proxy=http://127.0.0.1:8081 --message configured
                    Invoke-HttpFetch via-8081 local 127.0.0.1 2
                    Invoke-HttpCheck network 8080:GET 8081:GET | ForEach-Object { Driver-Log $_ }
                }
            }
            proxy-invalid {
                Trace http-configure --field proxy=invalid --level WARN --message 'invalid network.proxy URL'
                Invoke-HttpFetch invalid-string invalid 127.0.0.1 1
                Invoke-HttpCheck network | ForEach-Object { Driver-Log $_ }
                $warnings = [int](Invoke-HttpCheck invalid-count $homePath)
                Set-HttpProxy $homePath 8080
                Trace http-configure --field proxy=invalid --level WARN --message 'invalid network.proxy URL' --minimum ($warnings + 1)
                Invoke-HttpFetch invalid-number invalid 127.0.0.1 2
                Invoke-HttpCheck network | ForEach-Object { Driver-Log $_ }
            }
            https-proxy-env {
                Trace http-configure --field proxy=automatic --message configured
                Invoke-HttpFetch via-connect public example.com 1
                Invoke-HttpCheck network 8080:CONNECT | ForEach-Object { Driver-Log $_ }
            }
        }
    } finally {
        Pop-Location
        foreach ($key in $environment.Keys) {
            [Environment]::SetEnvironmentVariable($key, $environment[$key])
        }
        $cleanupFailures = @(
            foreach ($process in $fixtures) {
                try { Stop-TestProcess $process }
                catch {
                    $script:leftoverProcesses.Add($process)
                    $_.Exception.Message
                }
            }
        )
        if ($cleanupFailures.Count) { throw ($cleanupFailures -join ' ') }
    }
}

function Run-FeatureCase([string]$Name) {
    # The report checks privacy across the completed cases.
    if ($Name -ne 'privacy') {
        [void](Run-Case $Name { Invoke-HttpCase $Name })
    }
}
