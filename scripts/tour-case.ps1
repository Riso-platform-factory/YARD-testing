function Get-TourSpec([string]$Name, [string]$Operation) {
    $manifest = Join-Path $PSScriptRoot "../features/$($feature.slug)/feature.json"
    $value = & python (Join-Path $PSScriptRoot tour-case.py) $manifest $Name $Operation
    if ($LASTEXITCODE -ne 0) { throw 'Cannot read tour steps' }
    return $value
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        Start-Yard $feature.tour (Get-TourSpec $Name value)
        Trace (Get-TourSpec $Name init)
        Read-Card initial @((Get-TourSpec $Name title))
        $index = 0
        $after = 0
        foreach ($line in @(Get-TourSpec $Name steps)) {
            $kind, $value = $line -split "`t", 2
            if ($kind -in @('click','select','combobox','focus','key','type','pointer','content_click')) {
                $after = @(Get-Content (Join-Path $caseDir home/logs/lifecycle.jsonl)).Count
            }
            switch ($kind) {
                click { Click-Yard $value }
                combobox {
                    $element = Wait-TourElement "visible combobox $value" @{ Name = $value; ControlType = [System.Windows.Automation.ControlType]::ComboBox; IsOffscreen = $false }
                    Click-Element $element
                }
                select {
                    $element = Wait-TourElement "visible named control $value" @{ Name = $value; IsOffscreen = $false }
                    Click-Element $element
                }
                pointer {
                    $element = Wait-TourElement "tree item $value" @{ Name = $value; ControlType = [System.Windows.Automation.ControlType]::TreeItem; IsOffscreen = $false }
                    Click-Element $element
                }
                content_click {
                    $element = Wait-Observation "content button $value below caption" {
                        $buttons = @(Get-RawUiaDescendants $script:yardWindow | Where-Object {
                            $_.Current.Name -ceq $value -and $_.Current.ControlType -eq $buttonType -and -not $_.Current.IsOffscreen
                        } | Sort-Object { $_.Current.BoundingRectangle.Y })
                        if ($buttons.Count -eq 2 -and $buttons[1].Current.BoundingRectangle.Y -gt $buttons[0].Current.BoundingRectangle.Y -and $buttons[1].Current.IsEnabled) { $buttons[1] }
                    }
                    Invoke-Element $element
                }
                focus {
                    $element = Wait-TourElement "named focusable control $value" @{ Name = $value; IsKeyboardFocusable = $true; IsOffscreen = $false }
                    $element.SetFocus()
                    [void](Wait-Observation "focus on $value" {
                        $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
                        $focused -and [System.Windows.Automation.Automation]::Compare($focused, $element)
                    })
                }
                key {
                    $keys = @{ 'ctrl+comma' = '^,'; 'ctrl+a' = '^a'; 'ctrl+c' = '^c'; 'ctrl+w' = '^w'; 'Return' = '{ENTER}'; 'Escape' = '{ESC}'; 'Tab' = '{TAB}'; 'space' = ' '; 'Down' = '{DOWN}'; 'Up' = '{UP}'; 'Right' = '{RIGHT}' }
                    if (-not $keys.ContainsKey($value)) { throw 'Unsupported portable key' }
                    [Windows.Forms.SendKeys]::SendWait($keys[$value])
                }
                type { [Windows.Forms.SendKeys]::SendWait($value) }
                cancel_print_dialog { Cancel-TourPrintDialog $value }
                screen { Read-Card "step-$index" @($value) -Phrase }
                checkpoint { Invoke-TourCheckpoint $value }
                trace {
                    $manifest = Join-Path $PSScriptRoot "../features/$($feature.slug)/feature.json"
                    # Read JSON from the manifest, avoiding PowerShell 5.1 native
                    # argument quote stripping of an inline JSON object.
                    & python (Join-Path $PSScriptRoot tour-case.py) $manifest $Name check --home (Join-Path $caseDir home) --step $index --after $after
                    if ($LASTEXITCODE -ne 0) { throw 'Missing operation trace result' }
                }
                default { throw 'Unknown tour step' }
            }
            $index++
        }
        if (Get-Command Test-TourNativeEvidence -CommandType Function -ErrorAction SilentlyContinue) { Test-TourNativeEvidence }
        Capture final
        $manifest = Join-Path $PSScriptRoot "../features/$($feature.slug)/feature.json"
        & python (Join-Path $PSScriptRoot tour-case.py) $manifest $Name privacy --home (Join-Path $caseDir home)
        if ($LASTEXITCODE -ne 0) { throw 'Feature privacy or ERROR check failed' }
    })
}
